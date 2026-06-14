"""Broker abstraksiyasi — savdoni amalga oshiradi.

Ikki implementatsiya, bitta interfeys:
  - PaperBroker : soxta pul, lekin REAL narxlar (demo hisob). Kalit shart emas.
  - LiveBroker  : real pul, real orderlar (ccxt orqali). API kalit kerak.

Trader kodi qaysi broker ishlatilayotganini bilmaydi — shuning uchun demo'da
sinagan narsangiz aynan real'da ishlaydi. Faqat .env dagi MODE o'zgaradi.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass

import ccxt

log = logging.getLogger("broker")


@dataclass
class Position:
    symbol: str
    amount: float       # qancha coin (masalan, 0.0005 BTC)
    entry_price: float
    cost_usd: float     # kirishda sarflangan dollar (komissiya bilan)


@dataclass
class Fill:
    symbol: str
    side: str           # "buy" | "sell"
    amount: float
    price: float
    fee_usd: float


class Broker(ABC):
    @abstractmethod
    def price(self, symbol: str) -> float: ...

    @abstractmethod
    def buy(self, symbol: str, usd_amount: float) -> Fill: ...

    @abstractmethod
    def sell(self, symbol: str, amount: float) -> Fill: ...

    @abstractmethod
    def cash(self) -> float: ...


class PaperBroker(Broker):
    """Soxta hamyon, real narxlar. Balans xotirada (va keyin DB'da) saqlanadi."""

    def __init__(self, market, start_balance: float, fee_pct: float):
        self.market = market
        self._cash = start_balance
        self.fee_pct = fee_pct

    def price(self, symbol: str) -> float:
        return self.market.last_price(symbol)

    def cash(self) -> float:
        return self._cash

    def set_cash(self, value: float) -> None:
        self._cash = value

    def buy(self, symbol: str, usd_amount: float) -> Fill:
        price = self.price(symbol)
        fee = usd_amount * self.fee_pct / 100
        net_usd = usd_amount - fee
        amount = net_usd / price
        self._cash -= usd_amount
        log.info("[PAPER] BUY %s: %.8f @ %.2f (fee $%.4f)", symbol, amount, price, fee)
        return Fill(symbol, "buy", amount, price, fee)

    def sell(self, symbol: str, amount: float) -> Fill:
        price = self.price(symbol)
        gross = amount * price
        fee = gross * self.fee_pct / 100
        self._cash += gross - fee
        log.info("[PAPER] SELL %s: %.8f @ %.2f (fee $%.4f)", symbol, amount, price, fee)
        return Fill(symbol, "sell", amount, price, fee)


class LiveBroker(Broker):
    """REAL pul. ccxt orqali Binance'ga haqiqiy order yuboradi.

    DIQQAT: bu yerda har bir buy/sell — sizning haqiqiy pulingiz.
    config.validate() live rejimda kalit va kapital chegarasini tekshiradi.
    """

    def __init__(self, exchange_name: str, api_key: str, api_secret: str, fee_pct: float):
        self.exchange = getattr(ccxt, exchange_name)(
            {"apiKey": api_key, "secret": api_secret, "enableRateLimit": True}
        )
        self.fee_pct = fee_pct

    def price(self, symbol: str) -> float:
        return float(self.exchange.fetch_ticker(symbol)["last"])

    def cash(self) -> float:
        balance = self.exchange.fetch_balance()
        return float(balance.get("USDT", {}).get("free", 0.0))

    def buy(self, symbol: str, usd_amount: float) -> Fill:
        price = self.price(symbol)
        amount = usd_amount / price
        order = self.exchange.create_market_buy_order(symbol, amount)
        filled = float(order.get("filled", amount))
        avg = float(order.get("average", price))
        fee = filled * avg * self.fee_pct / 100
        log.warning("[LIVE] BUY %s: %.8f @ %.2f", symbol, filled, avg)
        return Fill(symbol, "buy", filled, avg, fee)

    def sell(self, symbol: str, amount: float) -> Fill:
        order = self.exchange.create_market_sell_order(symbol, amount)
        filled = float(order.get("filled", amount))
        avg = float(order.get("average", self.price(symbol)))
        fee = filled * avg * self.fee_pct / 100
        log.warning("[LIVE] SELL %s: %.8f @ %.2f", symbol, filled, avg)
        return Fill(symbol, "sell", filled, avg, fee)


def build_broker(config, market) -> Broker:
    """config.mode ga qarab to'g'ri brokerni qaytaradi."""
    if config.is_live:
        log.warning("LIVE REJIM — REAL PUL ISHLATILMOQDA")
        return LiveBroker(config.exchange, config.api_key, config.api_secret, config.fee_pct)
    return PaperBroker(market, config.paper_start_balance, config.fee_pct)
