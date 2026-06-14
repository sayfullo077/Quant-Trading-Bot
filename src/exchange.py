"""Birja bilan ishlash — faqat narx ma'lumotini oladi (public API, kalit shart emas)."""
import pandas as pd
import ccxt


class Market:
    def __init__(self, exchange_name: str = "binance"):
        # Public market data — API kalit kerak emas, pul xavf ostida emas.
        self.exchange = getattr(ccxt, exchange_name)({"enableRateLimit": True})

    def fetch_ohlcv(self, symbol: str, timeframe: str, limit: int = 200) -> pd.DataFrame:
        """OHLCV shamlarini DataFrame ko'rinishida qaytaradi."""
        raw = self.exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
        df = pd.DataFrame(
            raw, columns=["timestamp", "open", "high", "low", "close", "volume"]
        )
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
        return df

    def last_price(self, symbol: str) -> float:
        return float(self.exchange.fetch_ticker(symbol)["last"])
