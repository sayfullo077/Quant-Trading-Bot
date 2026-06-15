"""Telegram bot — aiogram 3.x. Demo/real savdoni boshqarish va kuzatish oynangiz."""
import logging
from html import escape

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    Message,
    CallbackQuery,
    BotCommand,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import Config
from .trader import Trader, TradeEvent
from .subscription import SubscriptionMiddleware, is_subscribed
from .publisher import ChannelPublisher, format_forecast
from .forecast import generate
from .admin import Admin
from .premium import Premium
from .paper_account import PaperAccount
from .trade_ui import TradeUI

log = logging.getLogger("bot")

_EMOJI = {"OPEN": "\U0001F7E2", "CLOSE": "\U0001F534", "SKIP": "⚪"}


class TradingBot:
    def __init__(self, config: Config, trader: Trader):
        self.config = config
        self.trader = trader
        self.bot = Bot(
            token=config.telegram_token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        self.dp = Dispatcher()
        self.scheduler = AsyncIOScheduler()
        self.trading_on = True
        self.market = trader.engine.market
        self.publisher = ChannelPublisher(self.bot, config, self.market)
        self.storage = trader.storage
        self.admin = Admin(config, self.storage, self)
        self.premium = Premium(config, self.storage)
        self.account = PaperAccount(config, self.storage, self.market)
        self.trade_ui = TradeUI(config, self.account)
        self._register()
        self._install_subscription_gate()
        # Admin, premium va demo savdo routerlarini ulaymiz
        self.dp.include_router(self.admin.router)
        self.dp.include_router(self.premium.router)
        self.dp.include_router(self.trade_ui.router)

    def _is_admin(self, user_id: int) -> bool:
        return str(user_id) in self.config.admin_ids

    def _register(self) -> None:
        # Zarur komandalar — qolgani tugmalar orqali.
        self.dp.message(Command("start"))(self.cmd_start)
        self.dp.message(Command("menu"))(self.cmd_start)
        # Bosh menyu navigatsiyasi (tugmalar)
        self.dp.callback_query(F.data.startswith("menu:"))(self.on_menu)
        self.dp.callback_query(F.data.startswith("fc:"))(self.on_forecast_pick)
        self.dp.callback_query(F.data == "check_sub")(self.cb_check_sub)

    def _install_subscription_gate(self) -> None:
        """Majburiy obuna middleware — barcha xabar va tugmalarga."""
        mw = SubscriptionMiddleware(self.config)
        self.dp.message.middleware(mw)
        self.dp.callback_query.middleware(mw)

    def _is_owner(self, message: Message) -> bool:
        return str(message.chat.id) == str(self.config.telegram_chat_id)

    def _mode_label(self) -> str:
        return "REAL PUL \U0001F534" if self.config.is_live else "DEMO (soxta pul) \U0001F7E2"

    # ===================== Bosh menyu (tugmalar) =====================
    def _main_kb(self, uid: int) -> InlineKeyboardMarkup:
        rows = [
            [InlineKeyboardButton(text="\U0001F4DA Demo savdo", callback_data="menu:trade")],
            [
                InlineKeyboardButton(text="\U0001F52E Prognoz", callback_data="menu:forecast"),
                InlineKeyboardButton(text="⭐ Premium", callback_data="menu:premium"),
            ],
        ]
        if self._is_admin(uid):
            rows.append([InlineKeyboardButton(text="\U0001F6E0 Admin panel", callback_data="menu:admin")])
        return InlineKeyboardMarkup(inline_keyboard=rows)

    def _main_text(self, uid: int) -> str:
        base = (
            "\U0001F3E0 <b>Bosh menyu</b>\n\n"
            "Bu bot bilan trederlikni <b>xavfsiz</b> o'rganasiz — demo hisobда real "
            "narx bilan mashq qiling, prognozlarni kuzating.\n\n"
            "Quyidagi tugmalardan tanlang:"
        )
        if self._is_admin(uid):
            base += "\n\n<i>(siz adminsiz — «Admin panel» tugmasi mavjud)</i>"
        return base

    async def cmd_start(self, message: Message, command: CommandObject | None = None) -> None:
        is_new = await self.storage.track_user(
            message.from_user.id, message.from_user.username, message.from_user.full_name
        )
        # Yangi a'zo bo'lsa — adminlarga bildirishnoma (o'sish hissi).
        if is_new and not self._is_admin(message.from_user.id):
            await self._notify_new_user(message.from_user)
        # Kanaldan «Demo savdoni sinash» havolasi orqali kelgan bo'lsa — to'g'ri demo'ga.
        if command and command.args == "demo":
            await message.answer(
                self.trade_ui._INTRO.format(bal=self.config.demo_start_balance),
                reply_markup=self.trade_ui.menu_kb(),
            )
            return
        await message.answer(
            self._main_text(message.from_user.id),
            reply_markup=self._main_kb(message.from_user.id),
        )

    async def _notify_new_user(self, user) -> None:
        total = await self.storage.user_count()
        # Foydalanuvchi ismi/username HTML'ni buzmasligi uchun escape qilamiz.
        name = escape(user.full_name or user.username or f"ID {user.id}")
        uname = f"@{escape(user.username)}" if user.username else "—"
        text = (
            "🆕 <b>Yangi foydalanuvchi!</b>\n\n"
            f"{name} ({uname})\n"
            f"ID: <code>{user.id}</code>\n\n"
            f"👥 Jami foydalanuvchilar: <b>{total}</b>"
        )
        for admin_id in self.config.admin_ids:
            try:
                await self.bot.send_message(int(admin_id), text)
            except Exception as exc:
                log.warning("Yangi user bildirishnomasi yuborilmadi (%s): %s", admin_id, exc)

    async def on_menu(self, cb: CallbackQuery) -> None:
        action = cb.data[5:]  # "menu:" dan keyin
        uid = cb.from_user.id
        if action == "home":
            await cb.message.edit_text(self._main_text(uid), reply_markup=self._main_kb(uid))
        elif action == "trade":
            await self.trade_ui.open(cb)
        elif action == "forecast":
            await self._forecast_menu(cb)
        elif action == "premium":
            await self._premium_view(cb)
        elif action == "admin" and self._is_admin(uid):
            await self.admin.render_main(cb)
        await cb.answer()

    # ----- Prognoz (tanga tanlash) -----
    async def _forecast_menu(self, cb: CallbackQuery) -> None:
        kb, row = [], []
        for sym in self.config.symbols:
            row.append(InlineKeyboardButton(text=sym.replace("/USDT", ""), callback_data=f"fc:{sym}"))
            if len(row) == 3:
                kb.append(row); row = []
        if row:
            kb.append(row)
        kb.append([InlineKeyboardButton(text="⬅️ Bosh menyu", callback_data="menu:home")])
        await cb.message.edit_text(
            "\U0001F52E <b>Prognoz</b>\nQaysi tanga bo'yicha tahlil kerak?",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=kb),
        )

    async def on_forecast_pick(self, cb: CallbackQuery) -> None:
        symbol = cb.data[3:]  # "fc:" dan keyin
        try:
            df = self.market.fetch_ohlcv(symbol, self.config.timeframe, limit=200)
            text = format_forecast(generate(df, symbol))
        except Exception as exc:
            log.error("%s prognoz: %s", symbol, exc)
            text = "Prognozni hozir hisoblab bo'lmadi, birozdan keyin urinib ko'ring."
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Boshqa tanga", callback_data="menu:forecast")],
            [InlineKeyboardButton(text="\U0001F3E0 Bosh menyu", callback_data="menu:home")],
        ])
        await cb.message.edit_text(text, reply_markup=kb)
        await cb.answer()

    # ----- Premium ko'rinishi -----
    async def _premium_view(self, cb: CallbackQuery) -> None:
        if self.config.enable_premium:
            text = (
                "⭐ <b>Premium</b>\n\nAI yordamida chuqur bozor tahlili, shaxsiy "
                "signallar va kengaytirilgan prognozlar.\n\n"
                f"Narx: {self.config.premium_price_stars} ⭐ / {self.config.premium_days} kun\n\n"
                "Sotib olish uchun /premium buyrug'ini yuboring."
            )
        else:
            text = (
                "⭐ <b>Premium — tez orada!</b>\n\n"
                "Premium obuna AI yordamida chuqur bozor tahlili imkonini beradi. "
                "Hozircha tayyorlanmoqda — kuzatib boring."
            )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Bosh menyu", callback_data="menu:home")]
        ])
        await cb.message.edit_text(text, reply_markup=kb)

    async def cb_check_sub(self, callback: CallbackQuery) -> None:
        """'Obuna bo'ldim' tugmasi — middleware o'tkazgan bo'lsa, demak obuna bo'lgan."""
        await callback.message.answer(
            "Rahmat, obuna tasdiqlandi! \U0001F389",
            reply_markup=self._main_kb(callback.from_user.id),
        )
        await callback.answer()

    def _format_event(self, e: TradeEvent) -> str:
        emoji = _EMOJI.get(e.kind, "")
        if e.kind == "OPEN":
            return f"{emoji} <b>OCHILDI</b> <code>{e.symbol}</code> @ {e.price:,.2f}\n{e.detail}"
        if e.kind == "CLOSE":
            mark = "+" if e.pnl_usd >= 0 else ""
            return (
                f"{emoji} <b>YOPILDI</b> <code>{e.symbol}</code> @ {e.price:,.2f}\n"
                f"Sabab: {e.detail}\n"
                f"P&L: <b>{mark}${e.pnl_usd:.2f} ({mark}{e.pnl_pct:.2f}%)</b>"
            )
        return f"{emoji} {e.symbol}: {e.detail}"

    async def _scheduled_step(self) -> None:
        if self.trading_on:
            events = await self.trader.step()
            for e in events:
                if e.kind in ("OPEN", "CLOSE"):
                    await self.bot.send_message(self.config.telegram_chat_id, self._format_event(e))
        # Har siklda kapital (equity) holatini yozamiz — o'sishni kuzatish uchun.
        try:
            pv = await self.trader.portfolio_value()
            await self.storage.record_equity(pv["total"])
            if self.trader.journal:
                self.trader.journal.write(
                    type="equity", total=round(pv["total"], 2),
                    cash=round(pv["cash"], 2), open_positions=len(pv["positions"]),
                )
        except Exception as exc:
            log.warning("Equity yozishda xato: %s", exc)

    async def run(self) -> None:
        await self.trader.storage.init()
        await self.trader.sync_cash()
        # Bot username ni aniqlab, kanal postlari uchun demo havolasini tayyorlaymiz.
        me = await self.bot.get_me()
        self.bot_username = me.username
        self.publisher.cta_url = f"https://t.me/{me.username}?start=demo"
        self.scheduler.add_job(
            self._scheduled_step, "interval", minutes=self.config.check_interval_minutes
        )
        # Kanalga avtomatik prognoz postlari
        if self.config.channel_id:
            # Rotatsiya: har postda boshqa tanga (jonli, spam emas).
            job = (
                self.publisher.publish_next
                if self.config.publish_rotate
                else self.publisher.publish_forecasts
            )
            self.scheduler.add_job(
                job, "interval", minutes=self.config.publish_interval_minutes
            )
            mode = "rotatsiya (1 tanga/post)" if self.config.publish_rotate else "barchasi birdaniga"
            log.info(
                "Kanal postlari yoqildi: har %d daqiqada, %s",
                self.config.publish_interval_minutes, mode,
            )
        self.scheduler.start()
        # Faqat zarur komanda ko'rinadi — qolgani tugmalar orqali.
        await self.bot.set_my_commands([
            BotCommand(command="start", description="🏠 Bosh menyu"),
        ])
        await self.bot.send_message(
            self.config.telegram_chat_id,
            f"Bot ishga tushdi \U0001F680  Rejim: {self._mode_label()}",
            reply_markup=self._main_kb(int(self.config.telegram_chat_id)),
        )
        log.info("Bot polling boshlandi (rejim=%s)", self.config.mode)
        await self.dp.start_polling(self.bot)
