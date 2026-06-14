"""Demo savdo Telegram interfeysi — userlar qo'lda BUY/SELL qiladi.

Har bir obunachi /trade bilan o'z demo hisobini ochadi, real narxда savdo mashq
qiladi. Inline tugmalar bilan sodda: tanga tanla → summa → sotib ol → kuzat → sot.
"""
from __future__ import annotations

import logging
from datetime import datetime
from html import escape

from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)

from .paper_account import PaperAccount

log = logging.getLogger("trade_ui")

PRESETS = [100, 500, 1000, 5000]  # tezkor summa tugmalari ($)


class CustomBuy(StatesGroup):
    amount = State()  # state data: symbol


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _now() -> str:
    """Oxirgi yangilangan vaqt (MT5 kabi 'last update')."""
    return datetime.now().strftime("%H:%M:%S")


def _menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_b("💰 Balans", "dt:balance"), _b("📊 Pozitsiyalarim", "dt:positions")],
        [_b("📈 Sotib olish", "dt:buy"), _b("💹 Narxlar", "dt:prices")],
        [_b("📜 Tarix", "dt:history"), _b("🏆 Reyting", "dt:leaderboard")],
        [_b("📖 O'rganish", "dt:edu:0"), _b("🔄 Hisobni tiklash", "dt:reset")],
        [_b("🏠 Bosh menyu", "menu:home")],
    ])


def _back() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_b("⬅️ Menyu", "dt:home")]])


def _refresh_kb(refresh_cb: str) -> InlineKeyboardMarkup:
    """Yangilash (oxirgi holat) + menyuga qaytish."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [_b("🔄 Yangilash", refresh_cb)],
        [_b("⬅️ Menyu", "dt:home")],
    ])


# Professional o'quv sahifalari (BUY/SELL va nima qilsa nima bo'lishi)
EDU_PAGES: list[tuple[str, str]] = [
    ("📚 Trederlik asoslari",
     "Trederlik — narx <b>ko'tarilishi yoki tushishidan</b> foyda olishga urinish.\n\n"
     "Bu demo'da siz <b>BUY</b> (sotib olish) bilan pozitsiya ochasiz va narx "
     "ko'tarilsa foyda olasiz. Keyin <b>SELL</b> (sotish) bilan yopib, natijani "
     "qayd etasiz.\n\n"
     "Hammasi <b>soxta pul</b> bilan — xato qilsangiz ham hech narsa yo'qotmaysiz. "
     "Aynan shu — o'rganishning eng xavfsiz yo'li."),
    ("🟢 BUY — sotib olish (Long)",
     "<b>BUY</b> = aktivni hozirgi narxda sotib olasiz, narx <b>ko'tariladi</b> deb "
     "kutasiz.\n\n"
     "<b>Nima bo'ladi:</b>\n"
     "• Balansingizdan tanlagan summa ushlanadi\n"
     "• Sizga o'sha summaga teng miqdorda coin tushadi\n"
     "• Narx <b>ko'tarilsa</b> → pozitsiyangiz qiymati oshadi (foyda)\n"
     "• Narx <b>tushsa</b> → qiymat kamayadi (zarar)\n\n"
     "Misol: $1000 ga BTC oldingiz. BTC 5% ko'tarildi → pozitsiyangiz ~$1050. "
     "Hali yopmaguningizcha bu — <i>qayd etilmagan</i> foyda."),
    ("🔴 SELL — sotish (yopish)",
     "<b>SELL</b> = ochiq pozitsiyani joriy narxda sotib, natijani <b>qayd etasiz</b>.\n\n"
     "<b>Nima bo'ladi:</b>\n"
     "• Coin sotiladi, puli balansingizga qaytadi\n"
     "• Foyda/zarar endi <b>haqiqiy</b> bo'ladi (qayd etiladi)\n\n"
     "<b>Hisob-kitob:</b>\n"
     "Natija = (sotish narxi − olish narxi) × miqdor − komissiya\n\n"
     "Misol: $1000 ga olib, $1050 ga sotdingiz → ~$50 foyda (komissiya chiqib)."),
    ("📊 Foyda va zarar (PnL)",
     "<b>PnL</b> (Profit and Loss) — foyda/zarar.\n\n"
     "• <b>Qayd etilmagan</b> (unrealized): pozitsiya ochiq turibdi, narx bilan "
     "o'zgarib turadi. «Pozitsiyalarim» da ko'rasiz.\n"
     "• <b>Qayd etilgan</b> (realized): SELL qilganingizdan keyingi yakuniy natija. "
     "«Tarix» da saqlanadi.\n\n"
     "Foiz: +5% degani pozitsiyangiz 5% ga oshgan. «🔄 Yangilash» tugmasi bilan "
     "oxirgi holatni real vaqtда ko'rib turasiz."),
    ("⚠️ Risk va komissiya",
     "<b>Komissiya:</b> har savdoда birja ~0.1% oladi (BUY + SELL = ~0.2%). Shuning "
     "uchun narx <b>ozгina</b> ko'tarilsa ham, komissiyani qoplagandagina foyda bo'ladi.\n\n"
     "<b>Risk qoidalari (professional):</b>\n"
     "• Bir savdoga kapitalingizning <b>5-10%</b> dan ko'pini qo'ymang\n"
     "• Zarar katta bo'lib ketishidan oldin yoping (stop-loss fikri)\n"
     "• His-tuyg'u bilan emas, reja bilan savdo qiling\n\n"
     "Demo aynan shu intizomni xavfsiz mashq qilish uchun."),
    ("✅ Amaliy mashq",
     "Keling, hozir sinab ko'ring:\n\n"
     "1️⃣ «💹 Narxlar» — bozorni ko'ring\n"
     "2️⃣ «📈 Sotib olish» → tanga → summa → BUY\n"
     "3️⃣ «📊 Pozitsiyalarim» → «🔄 Yangilash» bilan PnL ni kuzating\n"
     "4️⃣ Foyda/zararда «❌ Sotish» bilan yoping\n"
     "5️⃣ «📜 Tarix» da natijangizni ko'ring\n\n"
     "Xato qilsangiz — «🔄 Hisobni tiklash» bilan qaytadan boshlaysiz. "
     "Omad! 🚀"),
]


class TradeUI:
    def __init__(self, config, account: PaperAccount):
        self.config = config
        self.account = account
        self.router = Router(name="trade_ui")
        self._register()

    def _register(self) -> None:
        self.router.message(Command("trade"))(self.cmd_trade)
        self.router.callback_query(F.data.startswith("dt:"))(self.on_callback)
        self.router.message(CustomBuy.amount)(self.custom_amount)

    _INTRO = (
        "📚 <b>Demo savdo — xavfsiz mashq</b>\n\n"
        "Sizga <b>${bal:,.0f}</b> soxta pul berilgan. Real narxda BUY/SELL qilib "
        "o'rganing — hech qanday real pul yo'q!\n\nTugmalardan boshlang:"
    )

    async def cmd_trade(self, message: Message) -> None:
        await message.answer(
            self._INTRO.format(bal=self.config.demo_start_balance), reply_markup=_menu()
        )

    async def open(self, cb: CallbackQuery) -> None:
        """Bosh menyudan «Demo savdo» tugmasi bosilganda."""
        await cb.message.edit_text(
            self._INTRO.format(bal=self.config.demo_start_balance), reply_markup=_menu()
        )

    def menu_kb(self) -> InlineKeyboardMarkup:
        """Demo menyu klaviaturasi (tashqaridan ham ishlatiladi)."""
        return _menu()

    async def on_callback(self, cb: CallbackQuery, state: FSMContext) -> None:
        action = cb.data[3:]  # "dt:" dan keyin
        uid = cb.from_user.id

        if action == "home":
            await state.clear()
            await cb.message.edit_text("📚 <b>Demo savdo</b>", reply_markup=_menu())
        elif action == "balance":
            await self._balance(cb, uid)
        elif action == "positions":
            await self._positions(cb, uid)
        elif action == "history":
            await self._history(cb, uid)
        elif action == "prices":
            await self._prices(cb)
        elif action == "leaderboard":
            await self._leaderboard(cb)
        elif action.startswith("edu:"):
            await self._edu(cb, int(action[4:]))
        elif action == "buy":
            await self._buy_symbols(cb)
        elif action.startswith("sym:"):
            await self._buy_amounts(cb, action[4:])
        elif action.startswith("amt:"):
            _, symbol, usd = action.split(":")
            await self._do_buy(cb, uid, symbol, float(usd))
        elif action.startswith("custom:"):
            symbol = action[7:]
            await state.set_state(CustomBuy.amount)
            await state.update_data(symbol=symbol)
            await cb.message.edit_text(
                f"<b>{symbol}</b> uchun summani yozing ($):", reply_markup=_back()
            )
        elif action.startswith("sell:"):
            await self._do_sell(cb, uid, int(action[5:]))
        elif action == "reset":
            kb = InlineKeyboardMarkup(inline_keyboard=[
                [_b("✅ Ha, tiklansin", "dt:reset_yes")],
                [_b("⬅️ Yo'q", "dt:home")],
            ])
            await cb.message.edit_text(
                "🔄 Hisobni tiklasangiz — barcha pozitsiya va tarix o'chadi, "
                f"balans ${self.config.demo_start_balance:,.0f} ga qaytadi.\n\nDavom etamizmi?",
                reply_markup=kb,
            )
        elif action == "reset_yes":
            await self.account.reset(uid)
            await cb.message.edit_text("✅ Hisob tiklandi.", reply_markup=_menu())
        await cb.answer()

    # --- Ko'rsatishlar ---
    async def _balance(self, cb: CallbackQuery, uid: int) -> None:
        b = await self.account.balance(uid)
        sign = "+" if b["total_pnl"] >= 0 else ""
        emoji = "🟢" if b["total_pnl"] >= 0 else "🔴"
        text = (
            "💰 <b>Demo hisobingiz</b>\n\n"
            f"Bo'sh pul: <b>${b['cash']:,.2f}</b>\n"
            f"Pozitsiyalar qiymati: ${b['holdings']:,.2f}\n"
            f"<b>Jami: ${b['total']:,.2f}</b>\n\n"
            f"{emoji} Umumiy natija: <b>{sign}${b['total_pnl']:,.2f} ({sign}{b['total_pnl_pct']:.2f}%)</b>\n"
            f"<i>(boshlang'ich ${b['start']:,.0f})</i>\n\n"
            f"🕐 {_now()}"
        )
        await self._safe_edit(cb, text, _refresh_kb("dt:balance"))

    async def _positions(self, cb: CallbackQuery, uid: int) -> None:
        b = await self.account.balance(uid)
        if not b["positions"]:
            await self._safe_edit(
                cb, "📊 Ochiq pozitsiya yo'q.\n«📈 Sotib olish» bilan boshlang.", _menu()
            )
            return
        lines = ["📊 <b>Ochiq pozitsiyalar</b>\n"]
        kb = []
        for d in b["positions"]:
            sign = "+" if d["upnl_usd"] >= 0 else ""
            emoji = "🟢" if d["upnl_usd"] >= 0 else "🔴"
            lines.append(
                f"{emoji} <b>{d['symbol']}</b>\n"
                f"   kirish {d['entry']:,.4f} → hozir {d['price']:,.4f}\n"
                f"   {sign}${d['upnl_usd']:,.2f} ({sign}{d['upnl_pct']:.2f}%)"
            )
            kb.append([_b(f"❌ {d['symbol']} sotish", f"dt:sell:{d['id']}")])
        lines.append(f"\n🕐 {_now()}")
        kb.append([_b("🔄 Yangilash", "dt:positions")])
        kb.append([_b("⬅️ Menyu", "dt:home")])
        await cb.message.edit_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))

    async def _history(self, cb: CallbackQuery, uid: int) -> None:
        trades = await self.account.storage.demo_history(uid, limit=10)
        st = await self.account.storage.demo_stats(uid)
        if not trades:
            await cb.message.edit_text("📜 Hali yopilgan savdo yo'q.", reply_markup=_menu())
            return
        sign = "+" if st["pnl_usd"] >= 0 else ""
        lines = [
            f"📜 <b>Savdo tarixi</b> ({st['total']} ta, g'alaba {st['win_rate']:.0f}%)\n"
            f"Jami: {sign}${st['pnl_usd']:,.2f}\n"
        ]
        for t in trades:
            s = "+" if t["pnl_usd"] >= 0 else ""
            e = "🟢" if t["pnl_usd"] >= 0 else "🔴"
            lines.append(f"{e} {t['symbol']}: {s}${t['pnl_usd']:,.2f} ({s}{t['pnl_pct']:.1f}%)")
        await cb.message.edit_text("\n".join(lines), reply_markup=_menu())

    # --- Narxlar jadvali (MT5 kabi watchlist) ---
    async def _prices(self, cb: CallbackQuery) -> None:
        lines = ["💹 <b>Bozor narxlari</b>\n"]
        for sym in self.config.symbols:
            try:
                price = self.account.market.last_price(sym)
                lines.append(f"<code>{sym.replace('/USDT',''):<5}</code> {price:>12,.4f}")
            except Exception:
                lines.append(f"<code>{sym.replace('/USDT',''):<5}</code>  —")
        lines.append(f"\n🕐 {_now()}")
        await self._safe_edit(cb, "\n".join(lines), _refresh_kb("dt:prices"))

    # --- Reyting (gamifikatsiya) ---
    async def _leaderboard(self, cb: CallbackQuery) -> None:
        rows = await self.account.storage.demo_leaderboard(10)
        if not rows:
            await self._safe_edit(
                cb,
                "🏆 <b>Reyting hali bo'sh.</b>\nBirinchi savdoni yopgan kishi peshqadam bo'ladi!",
                _menu(),
            )
            return
        medals = ["🥇", "🥈", "🥉"]
        lines = ["🏆 <b>Demo reyting — eng yaxshi treyderlar</b>\n"]
        for i, r in enumerate(rows):
            rank = medals[i] if i < 3 else f"<b>{i + 1}.</b>"
            sign = "+" if r["pnl"] >= 0 else ""
            wr = (r["wins"] / r["trades"] * 100) if r["trades"] else 0
            lines.append(
                f"{rank} {escape(r['display'])} — <b>{sign}${r['pnl']:,.2f}</b> "
                f"({int(r['wins'])}/{int(r['trades'])}, {wr:.0f}%)"
            )
        lines.append(f"\n🕐 {_now()}\n<i>Yopilgan savdolar P&L bo'yicha</i>")
        await self._safe_edit(cb, "\n".join(lines), _refresh_kb("dt:leaderboard"))

    # --- O'quv sahifalari ---
    async def _edu(self, cb: CallbackQuery, page: int) -> None:
        page = max(0, min(page, len(EDU_PAGES) - 1))
        title, body = EDU_PAGES[page]
        nav = []
        if page > 0:
            nav.append(_b("◀️ Oldingi", f"dt:edu:{page - 1}"))
        if page < len(EDU_PAGES) - 1:
            nav.append(_b("Keyingi ▶️", f"dt:edu:{page + 1}"))
        kb = [nav] if nav else []
        kb.append([_b("⬅️ Menyu", "dt:home")])
        text = f"{title}\n\n{body}\n\n<i>Sahifa {page + 1}/{len(EDU_PAGES)}</i>"
        await self._safe_edit(cb, text, InlineKeyboardMarkup(inline_keyboard=kb))

    async def _safe_edit(self, cb: CallbackQuery, text: str, kb: InlineKeyboardMarkup) -> None:
        """edit_text — 'message is not modified' xatosini e'tiborsiz qoldiradi."""
        try:
            await cb.message.edit_text(text, reply_markup=kb)
        except TelegramBadRequest as exc:
            if "not modified" not in str(exc):
                raise

    # --- Sotib olish oqimi ---
    async def _buy_symbols(self, cb: CallbackQuery) -> None:
        kb = []
        row = []
        for sym in self.config.symbols:
            row.append(_b(sym.replace("/USDT", ""), f"dt:sym:{sym}"))
            if len(row) == 3:
                kb.append(row); row = []
        if row:
            kb.append(row)
        kb.append([_b("⬅️ Menyu", "dt:home")])
        await cb.message.edit_text("📈 Qaysi tangani sotib olasiz?", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))

    async def _buy_amounts(self, cb: CallbackQuery, symbol: str) -> None:
        price = self.account.market.last_price(symbol)
        kb = [[_b(f"${a:,}", f"dt:amt:{symbol}:{a}") for a in PRESETS[:2]],
              [_b(f"${a:,}", f"dt:amt:{symbol}:{a}") for a in PRESETS[2:]],
              [_b("✏️ Boshqa summa", f"dt:custom:{symbol}")],
              [_b("⬅️ Orqaga", "dt:buy")]]
        await cb.message.edit_text(
            f"<b>{symbol}</b> — joriy narx <b>{price:,.4f}</b>\nQancha summaga olasiz?",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=kb),
        )

    async def _do_buy(self, cb: CallbackQuery, uid: int, symbol: str, usd: float) -> None:
        res = await self.account.buy(uid, symbol, usd)
        await cb.message.edit_text(res.message, reply_markup=_menu())

    async def _do_sell(self, cb: CallbackQuery, uid: int, pos_id: int) -> None:
        res = await self.account.sell(uid, pos_id)
        await cb.message.edit_text(res.message, reply_markup=_menu())

    async def custom_amount(self, m: Message, state: FSMContext) -> None:
        data = await state.get_data()
        try:
            usd = float(m.text.strip().replace("$", "").replace(",", ""))
        except ValueError:
            await m.answer("Raqam yuboring, masalan: 250")
            return
        await state.clear()
        res = await self.account.buy(m.from_user.id, data["symbol"], usd)
        await m.answer(res.message, reply_markup=_menu())
