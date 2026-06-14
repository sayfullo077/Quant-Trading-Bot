"""Har bir foydalanuvchi uchun shaxsiy DEMO hisob — real narx, soxta pul.

Yangi o'rganuvchilar BUY/SELL ni real bozor ma'lumotida xavfsiz mashq qiladi:
balans haqiqiy narx harakatiga qarab kamayadi/ko'payadi. Hech qanday real pul yo'q.

Trading boti (Trader) bilan bir xil mantiq, lekin har userга alohida hisob.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from .exchange import Market
from .storage import Storage

log = logging.getLogger("paper_account")


@dataclass
class TradeResult:
    ok: bool
    message: str
    pnl_usd: float = 0.0
    pnl_pct: float = 0.0


class PaperAccount:
    def __init__(self, config, storage: Storage, market: Market):
        self.config = config
        self.storage = storage
        self.market = market
        self.fee = config.fee_pct / 100  # realistik komissiya

    async def balance(self, user_id: int) -> dict:
        """Cash + ochiq pozitsiyalarning joriy bozor qiymati."""
        cash = await self.storage.demo_cash(user_id, self.config.demo_start_balance)
        positions = await self.storage.demo_positions(user_id)
        holdings = 0.0
        details = []
        for p in positions:
            price = self.market.last_price(p["symbol"])
            value = p["amount"] * price
            holdings += value
            upnl_pct = (price - p["entry_price"]) / p["entry_price"] * 100
            upnl_usd = value - p["cost_usd"]
            details.append({
                "id": p["id"], "symbol": p["symbol"], "amount": p["amount"],
                "entry": p["entry_price"], "price": price,
                "value": value, "upnl_usd": upnl_usd, "upnl_pct": upnl_pct,
            })
        start = self.config.demo_start_balance
        total = cash + holdings
        return {
            "cash": cash, "holdings": holdings, "total": total,
            "start": start, "total_pnl": total - start,
            "total_pnl_pct": (total - start) / start * 100,
            "positions": details,
        }

    async def buy(self, user_id: int, symbol: str, usd: float) -> TradeResult:
        """Berilgan dollar miqdoriga pozitsiya ochadi (BUY)."""
        cash = await self.storage.demo_cash(user_id, self.config.demo_start_balance)
        if usd <= 0:
            return TradeResult(False, "Summa 0 dan katta bo'lishi kerak.")
        if usd > cash:
            return TradeResult(False, f"Balans yetarli emas (bor: ${cash:,.2f}).")
        price = self.market.last_price(symbol)
        fee_usd = usd * self.fee
        amount = (usd - fee_usd) / price
        await self.storage.demo_set_cash(user_id, cash - usd)
        await self.storage.demo_open(user_id, symbol, amount, price, usd)
        return TradeResult(
            True,
            f"✅ <b>Sotib olindi</b>\n{symbol} @ {price:,.4f}\n"
            f"Summa: ${usd:,.2f}  (komissiya ${fee_usd:.2f})\n"
            f"Miqdor: {amount:.8f}",
        )

    async def sell(self, user_id: int, pos_id: int) -> TradeResult:
        """Pozitsiyani joriy narxда yopadi (SELL) va P&L ni hisoblaydi."""
        pos = await self.storage.demo_position(user_id, pos_id)
        if not pos:
            return TradeResult(False, "Pozitsiya topilmadi.")
        price = self.market.last_price(pos["symbol"])
        gross = pos["amount"] * price
        fee_usd = gross * self.fee
        proceeds = gross - fee_usd
        pnl_usd = proceeds - pos["cost_usd"]
        pnl_pct = pnl_usd / pos["cost_usd"] * 100
        cash = await self.storage.demo_cash(user_id, self.config.demo_start_balance)
        await self.storage.demo_set_cash(user_id, cash + proceeds)
        await self.storage.demo_close(user_id, pos, price, pnl_usd, pnl_pct)
        sign = "+" if pnl_usd >= 0 else ""
        emoji = "🟢" if pnl_usd >= 0 else "🔴"
        return TradeResult(
            True,
            f"{emoji} <b>Sotildi</b>\n{pos['symbol']} @ {price:,.4f}\n"
            f"Natija: <b>{sign}${pnl_usd:,.2f} ({sign}{pnl_pct:.2f}%)</b>",
            pnl_usd, pnl_pct,
        )

    async def reset(self, user_id: int) -> None:
        await self.storage.demo_reset(user_id, self.config.demo_start_balance)
