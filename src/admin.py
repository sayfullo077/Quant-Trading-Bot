"""Telegram admin paneli — bot ichida inline-menyu orqali boshqaruv.

Faqat config.admin_ids dagi adminlar uchun. Imkoniyatlar:
  - Statistika (userlar, premium, savdolar, P&L)
  - Premium userlar CRUD (ro'yxat, berish, bekor qilish)
  - AI sozlamalari CRUD (model nomi, token/kalit, sarf hisobi)
  - Broadcast (barcha userlarga xabar)
  - Sozlamalar (savdoni yoqish/o'chirish va h.k.)

CRUD kiritishlar uchun aiogram FSM ishlatiladi.
"""
from __future__ import annotations

import logging
from html import escape
from datetime import datetime, timedelta, timezone

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    BufferedInputFile,
)

from .report import build_report

log = logging.getLogger("admin")


# --- FSM holatlari ---
class AddAI(StatesGroup):
    name = State()
    model = State()
    token = State()
    in_price = State()
    out_price = State()


class GrantPremium(StatesGroup):
    user_id = State()
    days = State()


class Broadcast(StatesGroup):
    text = State()


class MessageUser(StatesGroup):
    text = State()  # state data: target_id


class ReportRange(StatesGroup):
    dates = State()  # ixtiyoriy oraliq: YYYY-MM-DD YYYY-MM-DD


USERS_PER_PAGE = 5


class EditAI(StatesGroup):
    value = State()  # state data: config_id, field


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_btn("📊 Statistika", "adm:stats"), _btn("👥 Userlar", "adm:users:0")],
        [_btn("🤖 Bot savdosi", "adm:trading"), _btn("📄 PDF hisobot", "adm:report")],
        [_btn("⭐ Premium", "adm:premium"), _btn("🧠 AI sozlamalari", "adm:ai")],
        [_btn("📢 Broadcast", "adm:broadcast"), _btn("⚙️ Sozlamalar", "adm:settings")],
        [_btn("🏠 Bosh menyu", "menu:home")],
    ])


def _back() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_btn("⬅️ Orqaga", "adm:home")]])


class Admin:
    def __init__(self, config, storage, parent):
        self.config = config
        self.storage = storage
        self.parent = parent  # TradingBot — runtime toggle uchun
        self.router = Router(name="admin")
        self._register()

    def _is_admin(self, user_id: int) -> bool:
        return str(user_id) in self.config.admin_ids

    # ============ Ro'yxatga olish ============
    def _register(self) -> None:
        self.router.message(Command("admin"))(self.cmd_admin)
        self.router.callback_query(F.data.startswith("adm:"))(self.on_callback)
        # FSM kiritishlari
        self.router.message(AddAI.name)(self.ai_name)
        self.router.message(AddAI.model)(self.ai_model)
        self.router.message(AddAI.token)(self.ai_token)
        self.router.message(AddAI.in_price)(self.ai_in_price)
        self.router.message(AddAI.out_price)(self.ai_out_price)
        self.router.message(GrantPremium.user_id)(self.grant_uid)
        self.router.message(GrantPremium.days)(self.grant_days)
        self.router.message(Broadcast.text)(self.broadcast_text)
        self.router.message(EditAI.value)(self.edit_ai_value)
        self.router.message(MessageUser.text)(self.message_user_text)
        self.router.message(ReportRange.dates)(self.report_range_text)

    async def cmd_admin(self, message: Message) -> None:
        if not self._is_admin(message.from_user.id):
            return
        await message.answer("🛠 <b>Admin panel</b>", reply_markup=_main_menu())

    async def render_main(self, cb: CallbackQuery) -> None:
        """Bosh menyudan «Admin panel» tugmasi bosilganda."""
        if not self._is_admin(cb.from_user.id):
            await cb.answer("Ruxsat yo'q", show_alert=True)
            return
        await cb.message.edit_text("🛠 <b>Admin panel</b>", reply_markup=_main_menu())

    # ============ Markaziy callback ============
    async def on_callback(self, cb: CallbackQuery, state: FSMContext) -> None:
        if not self._is_admin(cb.from_user.id):
            await cb.answer("Ruxsat yo'q", show_alert=True)
            return
        action = cb.data[4:]  # "adm:" dan keyin

        if action == "home":
            await state.clear()
            await cb.message.edit_text("🛠 <b>Admin panel</b>", reply_markup=_main_menu())
        elif action == "stats":
            await self._show_stats(cb)
        elif action == "premium":
            await self._show_premium(cb)
        elif action == "prem_add":
            await state.set_state(GrantPremium.user_id)
            await cb.message.edit_text("Premium beriladigan user ID ni yuboring:", reply_markup=_back())
        elif action.startswith("prem_del:"):
            uid = int(action.split(":")[1])
            await self.storage.revoke_premium(uid)
            await cb.answer("Bekor qilindi")
            await self._show_premium(cb)
        elif action == "ai":
            await self._show_ai(cb)
        elif action == "ai_add":
            await state.set_state(AddAI.name)
            await cb.message.edit_text("Yangi AI config — <b>yorliq nomi</b>ni yuboring (masalan: Haiku-prod):", reply_markup=_back())
        elif action.startswith("ai_view:"):
            await self._show_ai_one(cb, int(action.split(":")[1]))
        elif action.startswith("ai_active:"):
            await self.storage.ai_set_active(int(action.split(":")[1]))
            await cb.answer("Faol model o'rnatildi")
            await self._show_ai(cb)
        elif action.startswith("ai_del:"):
            await self.storage.ai_delete(int(action.split(":")[1]))
            await cb.answer("O'chirildi")
            await self._show_ai(cb)
        elif action.startswith("ai_edit:"):
            _, cid, field = action.split(":")
            await state.set_state(EditAI.value)
            await state.update_data(config_id=int(cid), field=field)
            await cb.message.edit_text(f"Yangi qiymatni yuboring (<code>{field}</code>):", reply_markup=_back())
        elif action == "broadcast":
            await state.set_state(Broadcast.text)
            await cb.message.edit_text("Barcha userlarga yuboriladigan xabarni yozing:", reply_markup=_back())
        elif action == "settings":
            await self._show_settings(cb)
        elif action == "toggle_trading":
            self.parent.trading_on = not self.parent.trading_on
            await cb.answer("O'zgartirildi")
            await self._show_settings(cb)
        elif action == "trading":
            await self._show_trading(cb)
        elif action == "report":
            await self._report_menu(cb)
        elif action.startswith("report:"):
            await self._send_period_report(cb, action.split(":")[1])
        elif action == "report_custom":
            await state.set_state(ReportRange.dates)
            await cb.message.edit_text(
                "📄 Oraliqni yuboring:\n<code>YYYY-MM-DD YYYY-MM-DD</code>\n"
                "Masalan: <code>2026-06-01 2026-06-14</code>",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[_btn("⬅️ Bekor", "adm:report")]]),
            )
        elif action.startswith("users:"):
            await self._show_users(cb, int(action.split(":")[1]))
        elif action.startswith("user:"):
            await self._show_user(cb, int(action.split(":")[1]))
        elif action.startswith("ban:"):
            await self.storage.set_blocked(int(action.split(":")[1]), True)
            await cb.answer("Ban qilindi")
            await self._show_user(cb, int(action.split(":")[1]))
        elif action.startswith("unban:"):
            await self.storage.set_blocked(int(action.split(":")[1]), False)
            await cb.answer("Bandan chiqarildi")
            await self._show_user(cb, int(action.split(":")[1]))
        elif action.startswith("msg:"):
            uid = int(action.split(":")[1])
            await state.set_state(MessageUser.text)
            await state.update_data(target_id=uid)
            await cb.message.edit_text(
                "✉️ Foydalanuvchiga yuboriladigan xabarni yozing (bot nomidan):",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[_btn("⬅️ Bekor", f"adm:user:{uid}")]]),
            )
        elif action == "scan":
            await cb.answer("Skanерlanyapti...")
            events = await self.parent.trader.step()
            done = [self.parent._format_event(e) for e in events if e.kind in ("OPEN", "CLOSE")]
            await self._show_trading(cb, note="\n\n".join(done) if done else "Bu siklda yangi savdo bo'lmadi.")
        elif action == "bottrades":
            await self._show_bottrades(cb)
        await cb.answer()

    # ============ Statistika ============
    async def _show_stats(self, cb: CallbackQuery) -> None:
        users = await self.storage.user_count()
        premium = len(await self.storage.list_premium())
        st = await self.storage.stats()
        pv = await self.parent.trader.portfolio_value()
        text = (
            "📊 <b>Statistika</b>\n\n"
            f"👥 Userlar: <b>{users}</b>\n"
            f"⭐ Premium: <b>{premium}</b>\n\n"
            f"💼 Portfel: <b>${pv['total']:,.2f}</b> (cash ${pv['cash']:,.2f})\n"
            f"📈 Yopilgan savdolar: {st['total_trades']}\n"
            f"🎯 G'alaba foizi: {st['win_rate']:.1f}%\n"
            f"💰 Jami P&L: ${st['total_pnl_usd']:,.2f}"
        )
        await cb.message.edit_text(text, reply_markup=_back())

    # ============ Premium ============
    async def _show_premium(self, cb: CallbackQuery) -> None:
        rows = await self.storage.list_premium()
        kb = [[_btn("➕ Premium berish", "adm:prem_add")]]
        lines = ["⭐ <b>Premium userlar</b>\n"]
        if not rows:
            lines.append("Hozircha yo'q.")
        for r in rows:
            lines.append(f"• <code>{r['user_id']}</code> — {r['expires_at'][:10]} ({r['source']})")
            kb.append([_btn(f"🗑 {r['user_id']} bekor", f"adm:prem_del:{r['user_id']}")])
        kb.append([_btn("⬅️ Orqaga", "adm:home")])
        await cb.message.edit_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))

    # ============ AI config ============
    async def _show_ai(self, cb: CallbackQuery) -> None:
        rows = await self.storage.ai_list()
        kb = [[_btn("➕ AI config qo'shish", "adm:ai_add")]]
        lines = ["🤖 <b>AI sozlamalari</b>\n"]
        if not rows:
            lines.append("Hozircha config yo'q. (AI hali ishlatilmaydi — infratuzilma tayyor.)")
        for r in rows:
            mark = "✅" if r["is_active"] else "▫️"
            lines.append(f"{mark} <b>{r['name']}</b> — {r['model_name']}  | sarf: ${r['cost_usd']:.4f}")
            kb.append([_btn(f"⚙️ {r['name']}", f"adm:ai_view:{r['id']}")])
        kb.append([_btn("⬅️ Orqaga", "adm:home")])
        await cb.message.edit_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))

    async def _show_ai_one(self, cb: CallbackQuery, cid: int) -> None:
        r = await self.storage.ai_get(cid)
        if not r:
            await self._show_ai(cb)
            return
        masked = (r["api_token"][:6] + "…") if r["api_token"] else "(yo'q)"
        text = (
            f"🤖 <b>{r['name']}</b>\n\n"
            f"Model: <code>{r['model_name']}</code>\n"
            f"Token: <code>{masked}</code>\n"
            f"Narx: ${r['input_per_mtok']}/{r['output_per_mtok']} (1M kirish/chiqish)\n\n"
            f"📊 Sarf: {r['tokens_input']:,} kirish + {r['tokens_output']:,} chiqish token\n"
            f"💰 Jami xarajat: <b>${r['cost_usd']:.4f}</b>\n"
            f"Holat: {'✅ faol' if r['is_active'] else '▫️ nofaol'}"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [_btn("✏️ Model", f"adm:ai_edit:{cid}:model_name"), _btn("✏️ Token", f"adm:ai_edit:{cid}:api_token")],
            [_btn("✅ Faol qilish", f"adm:ai_active:{cid}"), _btn("🗑 O'chirish", f"adm:ai_del:{cid}")],
            [_btn("⬅️ Orqaga", "adm:ai")],
        ])
        await cb.message.edit_text(text, reply_markup=kb)

    # ============ Sozlamalar ============
    async def _show_settings(self, cb: CallbackQuery) -> None:
        trading = "🟢 yoqilgan" if self.parent.trading_on else "🔴 o'chirilgan"
        premium = "yoqilgan" if self.config.enable_premium else "o'chiq (tayyor)"
        text = (
            "⚙️ <b>Sozlamalar</b>\n\n"
            f"Rejim: <b>{'REAL' if self.config.is_live else 'DEMO'}</b>\n"
            f"Savdo: {trading}\n"
            f"Premium: {premium}\n"
            f"Kanal: {self.config.channel_id or '(yo‘q)'}\n"
            f"Juftliklar: {', '.join(self.config.symbols)}\n"
            f"Timeframe: {self.config.timeframe}"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [_btn("🔄 Savdoni yoqish/o'chirish", "adm:toggle_trading")],
            [_btn("⬅️ Orqaga", "adm:home")],
        ])
        await cb.message.edit_text(text, reply_markup=kb)

    # ============ Bot savdosi (avtonom trader) — natija paneli ============
    async def _show_trading(self, cb: CallbackQuery, note: str = "") -> None:
        cfg = self.parent.config
        pv = await self.parent.trader.portfolio_value()
        st = await self.storage.stats()
        eq = await self.storage.equity_overview()

        start = cfg.paper_start_balance
        total = pv["total"]
        net = total - start                      # umumiy sof natija
        net_pct = (net / start * 100) if start else 0
        realized = st["total_pnl_usd"]           # yopilgan savdolardan
        unrealized = net - realized              # ochiq pozitsiyalardan
        emoji = "🟢" if net >= 0 else "🔴"
        sign = "+" if net >= 0 else ""
        rs = "+" if realized >= 0 else ""
        us = "+" if unrealized >= 0 else ""
        state = "🟢 yoqilgan" if self.parent.trading_on else "🔴 to'xtatilgan"
        mode = "REAL" if cfg.is_live else "DEMO"
        strat = (f"HMA{cfg.hma_fast}/{cfg.hma_slow}" if cfg.strategy == "hma"
                 else f"EMA{cfg.ema_fast}/{cfg.ema_slow}")

        lines = [
            f"🤖 <b>Bot savdosi (avtonom) — {mode}</b>\n",
            f"Holat: {state}  |  {strat}+RSI{cfg.rsi_period}, {cfg.timeframe}\n",
            f"💰 Boshlang'ich: <b>${start:,.2f}</b>",
            f"💼 Joriy qiymat: <b>${total:,.2f}</b>",
            f"{emoji} <b>Sof natija: {sign}${net:,.2f} ({sign}{net_pct:.2f}%)</b>",
            f"   • Realized (yopilgan): {rs}${realized:,.2f}",
            f"   • Unrealized (ochiq): {us}${unrealized:,.2f}\n",
            f"📊 Savdolar: {st['total_trades']} | G'alaba: {st['win_rate']:.0f}%",
        ]
        if st["total_trades"]:
            lines.append(f"   Eng yaxshi: +{st['best_pct']:.1f}% | Eng yomon: {st['worst_pct']:.1f}%")
        if eq:
            lines.append(
                f"📈 Eng yuqori: ${eq['peak']:,.2f} | Eng past: ${eq['low']:,.2f}"
                f"\n🗓 Kuzatuv boshlangani: {eq['since']}"
            )
        if pv["positions"]:
            lines.append("\n<b>Ochiq pozitsiyalar:</b>")
            for d in pv["positions"]:
                m = "+" if d["upnl_pct"] >= 0 else ""
                lines.append(f"• {d['symbol']}: {m}{d['upnl_pct']:.2f}% ({m}${d['upnl_usd']:,.2f})")
        if note:
            lines.append(f"\n{note}")

        toggle = "⏸ To'xtatish" if self.parent.trading_on else "▶️ Yoqish"
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [_btn("🔄 Yangilash", "adm:trading"), _btn("🔍 Hozir skan", "adm:scan")],
            [_btn(toggle, "adm:toggle_trading"), _btn("📜 Savdolar", "adm:bottrades")],
            [_btn("⬅️ Orqaga", "adm:home")],
        ])
        await self._safe_edit(cb, "\n".join(lines), kb)

    async def _safe_edit(self, cb: CallbackQuery, text: str, kb: InlineKeyboardMarkup) -> None:
        from aiogram.exceptions import TelegramBadRequest
        try:
            await cb.message.edit_text(text, reply_markup=kb)
        except TelegramBadRequest as exc:
            if "not modified" not in str(exc):
                raise

    async def _show_bottrades(self, cb: CallbackQuery) -> None:
        rows = await self.storage.recent_trades(limit=10)
        if not rows:
            await cb.message.edit_text(
                "Hali yopilgan savdo yo'q.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[_btn("⬅️ Orqaga", "adm:trading")]]),
            )
            return
        lines = ["📜 <b>Bot savdolari (oxirgi 10):</b>\n"]
        for r in rows:
            mark = "+" if r["pnl_usd"] >= 0 else ""
            lines.append(
                f"{r['closed_at'][5:16]} {r['symbol']}: {mark}${r['pnl_usd']:.2f} ({mark}{r['pnl_pct']:.1f}%)"
            )
        await cb.message.edit_text(
            "\n".join(lines),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[_btn("⬅️ Orqaga", "adm:trading")]]),
        )

    # ============ PDF hisobot ============
    async def _report_menu(self, cb: CallbackQuery) -> None:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [_btn("📅 Kunlik", "adm:report:daily"), _btn("📆 Haftalik", "adm:report:weekly")],
            [_btn("🗓 Oylik", "adm:report:monthly"), _btn("📚 Barchasi", "adm:report:all")],
            [_btn("🔢 Vaqt oralig'i", "adm:report_custom")],
            [_btn("⬅️ Orqaga", "adm:home")],
        ])
        await cb.message.edit_text(
            "📄 <b>PDF hisobot</b>\nQaysi davr uchun hisobot kerak?", reply_markup=kb
        )

    async def _send_period_report(self, cb: CallbackQuery, period: str) -> None:
        now = datetime.now(timezone.utc)
        ranges = {
            "daily": (now - timedelta(days=1), now, "Kunlik (oxirgi 24 soat)"),
            "weekly": (now - timedelta(days=7), now, "Haftalik (oxirgi 7 kun)"),
            "monthly": (now - timedelta(days=30), now, "Oylik (oxirgi 30 kun)"),
            "all": (None, None, "Barcha vaqt"),
        }
        start, end, label = ranges.get(period, ranges["all"])
        await cb.answer("Hisobot tayyorlanmoqda...")
        await self._build_and_send(cb.bot, cb.from_user.id, start, end, label)
        await self._report_menu(cb)

    async def report_range_text(self, m: Message, state: FSMContext) -> None:
        await state.clear()
        try:
            a, b = m.text.split()
            start = datetime.strptime(a, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            end = datetime.strptime(b, "%Y-%m-%d").replace(
                hour=23, minute=59, second=59, tzinfo=timezone.utc
            )
        except (ValueError, IndexError):
            await m.answer(
                "Format noto'g'ri. Misol: <code>2026-06-01 2026-06-14</code>",
                reply_markup=_main_menu(),
            )
            return
        await m.answer("Hisobot tayyorlanmoqda...")
        await self._build_and_send(m.bot, m.from_user.id, start, end, f"{a} — {b}")
        await m.answer("Tayyor.", reply_markup=_main_menu())

    async def _build_and_send(self, bot, target_id: int, start, end, label: str) -> None:
        trades = await self.storage.trades_between(start, end)
        equity = await self.storage.equity_between(start, end)
        start_bal = equity[0]["equity"] if equity else self.parent.config.paper_start_balance
        try:
            pdf = build_report(label, trades, equity, start_bal)
            fname = f"hisobot_{datetime.now():%Y%m%d_%H%M}.pdf"
            await bot.send_document(target_id, BufferedInputFile(pdf, filename=fname))
        except Exception as exc:
            log.error("PDF hisobot xatosi: %s", exc)
            await bot.send_message(target_id, f"❌ Hisobot yaratilmadi: {exc}")

    # ============ Foydalanuvchilar bo'limi ============
    async def _show_users(self, cb: CallbackQuery, page: int) -> None:
        total = await self.storage.user_count()
        pages = max(1, (total + USERS_PER_PAGE - 1) // USERS_PER_PAGE)
        page = max(0, min(page, pages - 1))
        users = await self.storage.list_users(USERS_PER_PAGE, page * USERS_PER_PAGE)

        kb = []
        for u in users:
            label = u["display"]
            if u["is_blocked"]:
                label = "🚫 " + label
            kb.append([_btn(label, f"adm:user:{u['user_id']}")])

        nav = []
        if page > 0:
            nav.append(_btn("◀️", f"adm:users:{page - 1}"))
        nav.append(_btn(f"{page + 1}/{pages}", "adm:noop"))
        if page < pages - 1:
            nav.append(_btn("▶️", f"adm:users:{page + 1}"))
        if nav:
            kb.append(nav)
        kb.append([_btn("⬅️ Orqaga", "adm:home")])

        await cb.message.edit_text(
            f"👥 <b>Foydalanuvchilar</b> (jami {total})\nBirini tanlang:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=kb),
        )

    async def _show_user(self, cb: CallbackQuery, uid: int) -> None:
        u = await self.storage.get_user(uid)
        if not u:
            await self._show_users(cb, 0)
            return
        premium = await self.storage.is_premium(uid)
        dstats = await self.storage.demo_stats(uid)
        name = escape(u["full_name"] or u["username"] or f"ID {uid}")
        uname = f"@{escape(u['username'])}" if u["username"] else "(username yo'q)"
        status = "🚫 Banlangan" if u["is_blocked"] else "✅ Faol"
        text = (
            f"👤 <b>{name}</b>\n\n"
            f"ID: <code>{uid}</code>\n"
            f"Username: {uname}\n"
            f"Ro'yxatdan o'tgan: {u['first_seen']}\n"
            f"Holat: {status}\n"
            f"Premium: {'⭐ ha' if premium else 'yo‘q'}\n\n"
            f"📚 Demo savdolar: {dstats['total']} ta "
            f"(g'alaba {dstats['win_rate']:.0f}%, P&L ${dstats['pnl_usd']:,.2f})"
        )
        profile_url = f"https://t.me/{u['username']}" if u["username"] else f"tg://user?id={uid}"
        ban_btn = (
            _btn("✅ Bandan chiqarish", f"adm:unban:{uid}") if u["is_blocked"]
            else _btn("🚫 Ban qilish", f"adm:ban:{uid}")
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="👤 Profilга o'tish", url=profile_url)],
            [_btn("✉️ Xabar yuborish", f"adm:msg:{uid}")],
            [ban_btn],
            [_btn("⬅️ Ro'yxat", "adm:users:0")],
        ])
        await cb.message.edit_text(text, reply_markup=kb)

    async def message_user_text(self, m: Message, state: FSMContext) -> None:
        data = await state.get_data()
        target = data.get("target_id")
        await state.clear()
        try:
            await m.bot.send_message(target, m.text)
            await m.answer("✅ Xabar yuborildi.", reply_markup=_main_menu())
        except Exception as exc:
            await m.answer(
                f"❌ Yuborilmadi: {exc}\n(Foydalanuvchi botni bloklagan bo'lishi mumkin.)",
                reply_markup=_main_menu(),
            )

    # ============ FSM: AI qo'shish ============
    async def ai_name(self, m: Message, state: FSMContext) -> None:
        await state.update_data(name=m.text.strip())
        await state.set_state(AddAI.model)
        await m.answer("Model nomini yuboring (masalan: <code>claude-haiku-4-5</code>):")

    async def ai_model(self, m: Message, state: FSMContext) -> None:
        await state.update_data(model=m.text.strip())
        await state.set_state(AddAI.token)
        await m.answer("API token (kalit)ni yuboring:")

    async def ai_token(self, m: Message, state: FSMContext) -> None:
        await state.update_data(token=m.text.strip())
        await state.set_state(AddAI.in_price)
        await m.answer("1M kirish token narxini yuboring ($, masalan 1.0):")

    async def ai_in_price(self, m: Message, state: FSMContext) -> None:
        try:
            await state.update_data(in_price=float(m.text.strip()))
        except ValueError:
            await m.answer("Raqam yuboring, masalan 1.0")
            return
        await state.set_state(AddAI.out_price)
        await m.answer("1M chiqish token narxini yuboring ($, masalan 5.0):")

    async def ai_out_price(self, m: Message, state: FSMContext) -> None:
        try:
            out_price = float(m.text.strip())
        except ValueError:
            await m.answer("Raqam yuboring, masalan 5.0")
            return
        d = await state.get_data()
        await self.storage.ai_create(
            d["name"], d["model"], d["token"], d["in_price"], out_price
        )
        await state.clear()
        await m.answer("✅ AI config qo'shildi.", reply_markup=_main_menu())

    # ============ FSM: AI tahrirlash ============
    async def edit_ai_value(self, m: Message, state: FSMContext) -> None:
        d = await state.get_data()
        value = m.text.strip()
        if d["field"] in ("input_per_mtok", "output_per_mtok"):
            try:
                value = float(value)
            except ValueError:
                await m.answer("Raqam yuboring.")
                return
        await self.storage.ai_update_field(d["config_id"], d["field"], value)
        await state.clear()
        await m.answer("✅ Yangilandi.", reply_markup=_main_menu())

    # ============ FSM: Premium berish ============
    async def grant_uid(self, m: Message, state: FSMContext) -> None:
        try:
            await state.update_data(uid=int(m.text.strip()))
        except ValueError:
            await m.answer("To'g'ri user ID (raqam) yuboring.")
            return
        await state.set_state(GrantPremium.days)
        await m.answer("Necha kunga? (masalan 30):")

    async def grant_days(self, m: Message, state: FSMContext) -> None:
        try:
            days = int(m.text.strip())
        except ValueError:
            await m.answer("Kun sonini raqamda yuboring.")
            return
        d = await state.get_data()
        await self.storage.grant_premium(d["uid"], None, days, source="admin")
        await state.clear()
        await m.answer(f"✅ {d['uid']} ga {days} kun premium berildi.", reply_markup=_main_menu())

    # ============ FSM: Broadcast ============
    async def broadcast_text(self, m: Message, state: FSMContext) -> None:
        await state.clear()
        user_ids = await self.storage.all_user_ids()
        sent, failed = 0, 0
        for uid in user_ids:
            try:
                await m.bot.send_message(uid, m.text)
                sent += 1
            except Exception:
                failed += 1
        await m.answer(f"📢 Yuborildi: {sent}, xato: {failed}", reply_markup=_main_menu())
