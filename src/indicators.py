"""Texnik indikatorlar — sof pandas/numpy bilan (tashqi ta-kutubxona shart emas).

Har bir funksiya oddiy va shaffof — botingiz nimaga asoslanib qaror qilishini
to'liq tushunishingiz uchun.
"""
import math

import numpy as np
import pandas as pd


def ema(series: pd.Series, period: int) -> pd.Series:
    """Eksponensial siljuvchi o'rtacha."""
    return series.ewm(span=period, adjust=False).mean()


def wma(series: pd.Series, period: int) -> pd.Series:
    """Vaznli siljuvchi o'rtacha — yaqin narxlarga ko'proq og'irlik beradi."""
    weights = np.arange(1, period + 1)
    return series.rolling(period).apply(
        lambda x: np.dot(x, weights) / weights.sum(), raw=True
    )


def hma(series: pd.Series, period: int) -> pd.Series:
    """Hull Moving Average — kechikishi kam, tez moslashuvchi o'rtacha.

    HMA(n) = WMA( 2·WMA(n/2) − WMA(n),  √n )
    Oddiy EMA'dan tezroq, lekin shovqinsiz. CoinQuant strategiyasining yadrosi.
    """
    half = int(period / 2)
    sqrt_len = int(math.sqrt(period))
    raw = 2 * wma(series, half) - wma(series, period)
    return wma(raw, sqrt_len)


def linreg(series: pd.Series, period: int = 50) -> pd.Series:
    """Chiziqli regressiya — narxning umumiy trend chizig'i (oxirgi nuqtadagi qiymat).

    Narx undan yuqorida bo'lsa — ko'tariluvchi bozor. Strategiyaning yo'nalish darvozasi.
    """
    x = np.arange(period)

    def _endpoint(y: np.ndarray) -> float:
        slope, intercept = np.polyfit(x, y, 1)
        return intercept + slope * (period - 1)

    return series.rolling(period).apply(_endpoint, raw=True)


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Nisbiy kuch indeksi (0–100). Wilder usuli."""
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, 1e-10)
    return 100 - (100 / (1 + rs))


def macd(
    series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> pd.DataFrame:
    """MACD chizig'i, signal chizig'i va gistogramma."""
    macd_line = ema(series, fast) - ema(series, slow)
    signal_line = ema(macd_line, signal)
    return pd.DataFrame(
        {
            "macd": macd_line,
            "signal": signal_line,
            "histogram": macd_line - signal_line,
        }
    )


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """O'rtacha haqiqiy diapazon (volatillik). Kutilayotgan narx diapazoni uchun."""
    high, low, close = df["high"], df["low"], df["close"]
    prev_close = close.shift(1)
    true_range = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1)
    return true_range.ewm(alpha=1 / period, adjust=False).mean()
