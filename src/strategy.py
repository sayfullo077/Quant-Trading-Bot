"""Signal generatsiyasi — ikki strategiya, bitta shaffof manba.

Strategiyalar (.env da STRATEGY bilan tanlanadi):

  "ema" — EMA crossover + RSI filtri (oddiy, har timeframe uchun):
      BUY  : tez EMA sekin EMA'ni pastdan kessa VA RSI ortiqcha yuqori emas.
      SELL : tez EMA sekin EMA'ni yuqoridan kessa VA RSI ortiqcha past emas.

  "hma" — CoinQuant Hull MA + RSI + LinReg (4h uchun, kuchliroq):
      BUY  : tez HMA sekin HMA'ni pastdan kessa VA RSI > rsi_threshold
             VA narx LinReg chizig'idan yuqori.
      SELL : tez HMA sekin HMA'ni yuqoridan kessa.

MUHIM: live savdo (evaluate) va backtest (compute_signals) AYNAN bir xil
funksiyadan foydalanadi — shu sabab backtest natijasi real savdoga to'g'ri keladi.
"""
from dataclasses import dataclass

import pandas as pd

from . import indicators


@dataclass
class Signal:
    action: str  # "BUY" | "SELL" | "HOLD"
    symbol: str
    price: float
    rsi: float
    ema_fast: float   # faol strategiyaning tez chizig'i (EMA yoki HMA)
    ema_slow: float   # faol strategiyaning sekin chizig'i
    reason: str

    @property
    def is_actionable(self) -> bool:
        return self.action in ("BUY", "SELL")


@dataclass
class StrategyParams:
    strategy: str = "ema"  # "ema" | "hma"
    ema_fast: int = 9
    ema_slow: int = 21
    hma_fast: int = 16
    hma_slow: int = 65
    rsi_period: int = 14
    rsi_overbought: float = 70
    rsi_oversold: float = 30
    rsi_threshold: float = 52   # faqat hma uchun
    linreg_length: int = 50     # faqat hma uchun
    adx_min: float = 0          # 0 = o'chiq; 20-25 = faqat kuchli trendда savdo (anti-chop)


def _lines(df: pd.DataFrame, params: StrategyParams):
    """Tanlangan strategiya bo'yicha indikator chiziqlarini qaytaradi."""
    close = df["close"]
    rsi = indicators.rsi(close, params.rsi_period)
    if params.strategy == "hma":
        fast = indicators.hma(close, params.hma_fast)
        slow = indicators.hma(close, params.hma_slow)
        lr = indicators.linreg(close, params.linreg_length)
    else:
        fast = indicators.ema(close, params.ema_fast)
        slow = indicators.ema(close, params.ema_slow)
        lr = None
    return fast, slow, rsi, lr


def compute_signals(
    df: pd.DataFrame, params: StrategyParams
) -> tuple[pd.Series, pd.Series]:
    """Butun DataFrame bo'yicha (entries, exits) bool seriyalarini qaytaradi.

    Backtest va simulyatsiya shu funksiyani ishlatadi — live bilan bir xil mantiq.
    """
    fast, slow, rsi, lr = _lines(df, params)
    close = df["close"]
    cross_up = (fast.shift(1) <= slow.shift(1)) & (fast > slow)
    cross_dn = (fast.shift(1) >= slow.shift(1)) & (fast < slow)

    if params.strategy == "hma":
        entries = cross_up & (rsi > params.rsi_threshold) & (close > lr)
        exits = cross_dn
    else:
        entries = cross_up & (rsi < params.rsi_overbought)
        exits = cross_dn & (rsi > params.rsi_oversold)

    # Anti-chop filtri: faqat trend KUCHLI bo'lganda kiramiz (whipsaw kamayadi).
    if params.adx_min > 0:
        adx_series = indicators.adx(df, 14)
        entries = entries & (adx_series > params.adx_min)

    return entries.fillna(False), exits.fillna(False)


def evaluate(df: pd.DataFrame, symbol: str, params: StrategyParams) -> Signal:
    """Eng so'nggi sham bo'yicha signal qaytaradi (live savdo uchun)."""
    entries, exits = compute_signals(df, params)
    fast, slow, rsi, _ = _lines(df, params)
    price = float(df["close"].iloc[-1])
    rsi_now = float(rsi.iloc[-1])
    tag = params.strategy.upper()

    if entries.iloc[-1]:
        action = "BUY"
        reason = f"{tag} kesishishi + RSI {rsi_now:.0f} — kirish sharti bajarildi"
    elif exits.iloc[-1]:
        action = "SELL"
        reason = f"{tag} teskari kesishishi — chiqish signali"
    else:
        action = "HOLD"
        reason = "Aniq signal yo'q"

    return Signal(
        action=action,
        symbol=symbol,
        price=price,
        rsi=rsi_now,
        ema_fast=float(fast.iloc[-1]),
        ema_slow=float(slow.iloc[-1]),
        reason=reason,
    )
