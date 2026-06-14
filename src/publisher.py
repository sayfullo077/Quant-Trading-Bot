"""Kanal publisher — bozor ma'lumoti va prognozlarni chiroyli ko'rinishda kanalga yuboradi.

Maqsad: oddiy user ko'rolmaydigan/tushunmaydigan datani sodda, chiroyli tarzda
ko'rsatish va prognoz orqali qiziqish uyg'otish. Har postda halol disclaimer bor.
"""
from __future__ import annotations

import logging

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from .exchange import Market
from .forecast import Forecast, generate

log = logging.getLogger("publisher")

_DISCLAIMER = (
    "<i>Bu — tahlil va ta'lim maqsadida, moliyaviy maslahat emas. "
    "Bozor xavfli — faqat yo'qotishga tayyor mablag'ingiz bilan ish ko'ring.</i>"
)

_TREND_EMOJI = {"Ko'tarilish": "\U0001F4C8", "Tushish": "\U0001F4C9", "Yon harakat": "➡️"}


def _bar(value: float, lo: float, hi: float, width: int = 10) -> str:
    """Narxning diapazondagi o'rnini vizual ko'rsatadi."""
    if hi <= lo:
        return "▬" * width
    pos = int((value - lo) / (hi - lo) * width)
    pos = max(0, min(width - 1, pos))
    return "▬" * pos + "\U0001F535" + "▬" * (width - pos - 1)


def format_market_snapshot(forecasts: list[Forecast]) -> str:
    """Bir nechta juftlik bo'yicha qisqa bozor holati."""
    lines = ["\U0001F4CA <b>Bozor holati</b>\n"]
    for f in forecasts:
        emoji = _TREND_EMOJI.get(f.trend, "")
        lines.append(
            f"{emoji} <b>{f.symbol}</b> — {f.price:,.2f}\n"
            f"    Trend: {f.trend}  |  RSI: {f.rsi:.0f}  |  Momentum: {f.momentum}"
        )
    lines.append("\n" + _DISCLAIMER)
    return "\n".join(lines)


def format_forecast(f: Forecast) -> str:
    """Bitta juftlik bo'yicha to'liq prognoz posti — kanalning asosiy mazmuni."""
    emoji = _TREND_EMOJI.get(f.trend, "")
    confidence_bar = "\U0001F7E9" * (f.confidence // 20) + "⬜" * (5 - f.confidence // 20)
    return (
        f"{emoji} <b>PROGNOZ: {f.symbol}</b>\n"
        f"{'─' * 22}\n"
        f"Joriy narx: <b>{f.price:,.2f}</b>\n\n"
        f"\U0001F4CD <b>Trend:</b> {f.trend}\n"
        f"\U0001F3AF <b>Moyillik:</b> {f.bias}\n"
        f"⚡ <b>Momentum:</b> {f.momentum}  (RSI {f.rsi:.0f})\n\n"
        f"\U0001F52E <b>Kutilayotgan diapazon</b> ({f.horizon}):\n"
        f"    {f.range_low:,.2f}  —  {f.range_high:,.2f}\n"
        f"    {_bar(f.price, f.range_low, f.range_high)}\n\n"
        f"\U0001F6E1 <b>Qo'llab-quvvatlash:</b> {f.support:,.2f}\n"
        f"\U0001F6A7 <b>Qarshilik:</b> {f.resistance:,.2f}\n\n"
        f"\U0001F4C8 <b>Ishonch darajasi:</b> {confidence_bar} {f.confidence}%\n"
        f"{'─' * 22}\n"
        f"{_DISCLAIMER}"
    )


class ChannelPublisher:
    """Kanalga avtomatik post yuboradi."""

    def __init__(self, bot, config, market: Market):
        self.bot = bot
        self.config = config
        self.market = market
        self._rotate_idx = 0  # rotatsiya holati
        self.cta_url = ""     # botga havola (run() da get_me bilan o'rnatiladi)

    def _cta(self) -> InlineKeyboardMarkup | None:
        """Kanal posti ostiga «Demo savdoni sinash» tugmasi (yangilarni jalb qiladi)."""
        if not self.cta_url:
            return None
        return InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="📲 Demo savdoni bepul sinash", url=self.cta_url)
        ]])

    async def _forecasts(self) -> list[Forecast]:
        out = []
        for symbol in self.config.symbols:
            try:
                df = self.market.fetch_ohlcv(symbol, self.config.timeframe, limit=200)
                out.append(generate(df, symbol))
            except Exception as exc:
                log.error("%s prognozida xato: %s", symbol, exc)
        return out

    async def publish_snapshot(self) -> None:
        if not self.config.channel_id:
            return
        forecasts = await self._forecasts()
        if forecasts:
            await self.bot.send_message(self.config.channel_id, format_market_snapshot(forecasts))

    async def publish_forecasts(self) -> None:
        """Barcha tangalarni birdaniga post qiladi (rotatsiya o'chiq bo'lsa)."""
        if not self.config.channel_id or not self.config.forecast_enabled:
            return
        for f in await self._forecasts():
            await self.bot.send_message(
                self.config.channel_id, format_forecast(f), reply_markup=self._cta()
            )

    async def publish_next(self) -> None:
        """Rotatsiya: har chaqiruvda BITTA (navbatdagi) tangani post qiladi.

        Har postda boshqa tanga — kanal jonli, lekin spam emas. Forecast har safar
        jonli ma'lumotdan qayta hisoblanadi, shuning uchun har doim dolzarb.
        """
        if not self.config.channel_id or not self.config.forecast_enabled:
            return
        symbols = self.config.symbols
        if not symbols:
            return
        symbol = symbols[self._rotate_idx % len(symbols)]
        self._rotate_idx += 1
        try:
            df = self.market.fetch_ohlcv(symbol, self.config.timeframe, limit=200)
            await self.bot.send_message(
                self.config.channel_id, format_forecast(generate(df, symbol)),
                reply_markup=self._cta(),
            )
        except Exception as exc:
            log.error("%s rotatsiya postida xato: %s", symbol, exc)

    async def publish_signal(self, text: str) -> None:
        """Trader OPEN/CLOSE qilganda kanalга qisqa xabar (ixtiyoriy)."""
        if not self.config.channel_id:
            return
        await self.bot.send_message(self.config.channel_id, text + "\n\n" + _DISCLAIMER)
