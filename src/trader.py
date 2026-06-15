"""Avtonom trader — signalни orderga aylantiradi va riskni boshqaradi.

Mantiq (long-only, backtest bilan bir xil):
  - BUY signali + pozitsiya yo'q   -> ochish (agar limitlar ruxsat bersa)
  - SELL signali + pozitsiya bor   -> yopish
  - Har skanda stop-loss / take-profit tekshiriladi (signaldan qat'i nazar)

Risk nazorati:
  - position_size_usd        : har bir savdoga ajratiladigan summa
  - max_open_positions       : bir vaqtda nechta ochiq pozitsiya
  - max_capital_usd          : jami ochiq pul chegarasi (live'da xavfsizlik to'ri)
  - stop_loss_pct / take_profit_pct : avtomatik chiqish
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from .broker import Broker
from .engine import Engine
from .storage import Storage

log = logging.getLogger("trader")


@dataclass
class TradeEvent:
    kind: str       # "OPEN" | "CLOSE" | "SKIP"
    symbol: str
    price: float
    detail: str
    pnl_usd: float = 0.0
    pnl_pct: float = 0.0


class Trader:
    def __init__(self, config, engine: Engine, broker: Broker, storage: Storage, journal=None):
        self.config = config
        self.engine = engine
        self.broker = broker
        self.storage = storage
        self.journal = journal  # TradeJournal yoki None

    def _jw(self, **record) -> None:
        if self.journal:
            self.journal.write(**record)

    async def sync_cash(self) -> None:
        """Paper rejimda DB'dagi balansni brokerga yuklaydi (qayta ishga tushganda saqlanadi)."""
        if not self.config.is_live and hasattr(self.broker, "set_cash"):
            cash = await self.storage.get_cash(self.config.paper_start_balance)
            self.broker.set_cash(cash)

    async def _persist_cash(self) -> None:
        if not self.config.is_live:
            await self.storage.set_cash(self.broker.cash())

    async def step(self) -> list[TradeEvent]:
        """Bitta to'liq sikl: barcha juftliklarni tekshirib, kerakli savdolarni qiladi."""
        events: list[TradeEvent] = []
        positions = await self.storage.get_positions()

        for symbol in self.config.symbols:
            try:
                signal = self.engine.check_symbol(symbol, self.config.timeframe)
                await self.storage.save_signal(signal) if signal.is_actionable else None
                # Har qarorni jurnalga yozamiz (tahlil uchun — HOLD ham muhim).
                self._jw(
                    type="signal", symbol=symbol, action=signal.action,
                    price=round(signal.price, 4), rsi=round(signal.rsi, 1),
                    fast=round(signal.ema_fast, 4), slow=round(signal.ema_slow, 4),
                    strategy=self.config.strategy, reason=signal.reason,
                )
                pos = positions.get(symbol)

                # 1) Ochiq pozitsiya bo'lsa — avval SL/TP ni tekshiramiz.
                if pos:
                    ev = await self._check_exit(symbol, pos, signal)
                    if ev:
                        events.append(ev)
                        self._jw(
                            type="close", symbol=symbol, price=round(ev.price, 4),
                            pnl_usd=round(ev.pnl_usd, 2), pnl_pct=round(ev.pnl_pct, 2),
                            reason=ev.detail,
                        )
                    continue

                # 2) Pozitsiya yo'q — BUY signali bo'lsa ochishni ko'rib chiqamiz.
                if signal.action == "BUY":
                    ev = await self._try_open(symbol, signal.price, len(positions))
                    events.append(ev)
                    if ev.kind == "OPEN":
                        positions[symbol] = True  # hisobni yangilab turamiz
                        self._jw(type="open", symbol=symbol, price=round(ev.price, 4), detail=ev.detail)
                    elif ev.kind == "SKIP":
                        self._jw(type="skip", symbol=symbol, reason=ev.detail)
            except Exception as exc:
                log.error("%s savdosida xato: %s", symbol, exc)
                self._jw(type="error", symbol=symbol, error=str(exc))

        await self._persist_cash()
        return events

    async def _try_open(self, symbol: str, price: float, open_count: int) -> TradeEvent:
        # Limit 1: ochiq pozitsiyalar soni
        if open_count >= self.config.max_open_positions:
            return TradeEvent("SKIP", symbol, price, "Ochiq pozitsiyalar limiti to'lgan")

        size = self.config.position_size_usd

        # Limit 2: live'da jami kapital chegarasi (xavfsizlik to'ri)
        if self.config.is_live:
            committed = open_count * self.config.position_size_usd
            if committed + size > self.config.max_capital_usd:
                return TradeEvent("SKIP", symbol, price, "Kapital chegarasiga yetdi ($%.0f)" % self.config.max_capital_usd)

        # Limit 3: yetarli cash bormi
        if self.broker.cash() < size:
            return TradeEvent("SKIP", symbol, price, "Balans yetarli emas")

        fill = self.broker.buy(symbol, size)
        await self.storage.open_position(symbol, fill.amount, fill.price, size)
        return TradeEvent("OPEN", symbol, fill.price, f"${size:.0f} ga ochildi")

    async def _check_exit(self, symbol: str, pos: dict, signal) -> TradeEvent | None:
        price = self.broker.price(symbol)
        entry = pos["entry_price"]
        change_pct = (price - entry) / entry * 100

        reason = None
        if change_pct <= -self.config.stop_loss_pct:
            reason = f"Stop-loss ({change_pct:+.2f}%)"
        elif change_pct >= self.config.take_profit_pct:
            reason = f"Take-profit ({change_pct:+.2f}%)"
        elif signal.action == "SELL":
            reason = "SELL signali"

        if not reason:
            return None

        return await self._close(symbol, pos, reason)

    async def _close(self, symbol: str, pos: dict, reason: str) -> TradeEvent:
        amount = pos["amount"]
        fill = self.broker.sell(symbol, amount)
        proceeds = amount * fill.price - fill.fee_usd
        pnl_usd = proceeds - pos["cost_usd"]
        pnl_pct = pnl_usd / pos["cost_usd"] * 100
        await self.storage.close_position(
            symbol, pos["entry_price"], fill.price, amount, pnl_usd, pnl_pct, reason
        )
        return TradeEvent("CLOSE", symbol, fill.price, reason, pnl_usd, pnl_pct)

    async def portfolio_value(self) -> dict:
        """Joriy holat: cash + ochiq pozitsiyalarning bozor qiymati."""
        positions = await self.storage.get_positions()
        cash = self.broker.cash()
        holdings_value = 0.0
        details = []
        for symbol, pos in positions.items():
            price = self.broker.price(symbol)
            value = pos["amount"] * price
            holdings_value += value
            upnl = (price - pos["entry_price"]) / pos["entry_price"] * 100
            details.append(
                {"symbol": symbol, "value": value, "entry": pos["entry_price"],
                 "upnl_usd": value - pos["cost_usd"],
                 "price": price, "upnl_pct": upnl}
            )
        return {
            "cash": cash,
            "holdings_value": holdings_value,
            "total": cash + holdings_value,
            "positions": details,
        }
