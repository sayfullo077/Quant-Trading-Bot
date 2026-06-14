"""Trading yadrosi — bozorni tekshiradi, signal chiqaradi, saqlaydi va xabar beradi.

Bu modul Telegramdan ham, schedulerdan ham, backtestdan ham mustaqil ishlay oladi.
"""
import logging

from .exchange import Market
from .storage import Storage
from .strategy import StrategyParams, Signal, evaluate

log = logging.getLogger("engine")


class Engine:
    def __init__(self, market: Market, storage: Storage, params: StrategyParams):
        self.market = market
        self.storage = storage
        self.params = params

    def check_symbol(self, symbol: str, timeframe: str) -> Signal:
        """Bitta juftlikni tekshiradi va signal qaytaradi (saqlamaydi)."""
        df = self.market.fetch_ohlcv(symbol, timeframe, limit=200)
        return evaluate(df, symbol, self.params)

    async def scan(self, symbols: list[str], timeframe: str) -> list[Signal]:
        """Barcha juftliklarni tekshiradi. Faqat BUY/SELL signallarini saqlaydi."""
        results: list[Signal] = []
        for symbol in symbols:
            try:
                signal = self.check_symbol(symbol, timeframe)
                results.append(signal)
                if signal.is_actionable:
                    await self.storage.save_signal(signal)
                log.info("%s -> %s (%s)", symbol, signal.action, signal.reason)
            except Exception as exc:  # bir juftlik xato bersa, qolganlari to'xtamasin
                log.error("%s tekshirishda xato: %s", symbol, exc)
        return results
