"""Prognoz generatori — ESKI datadan KELAJAK haqida data-asosli bashorat.

Bu botning asosiy ustunligi: oddiy user ko'rolmaydigan yoki tushunmaydigan
narsalarni — trend yo'nalishi, kutilayotgan diapazon, kalit darajalar — sodda
tilda aytib beradi.

MUHIM — halollik: bu yerda "narx aniq X bo'ladi" degan SOXTA aniqlik YO'Q.
Faqat o'tgan ma'lumotdan kelib chiqadigan EHTIMOLLIK va DIAPAZON beriladi:
  - trend yo'nalishi (EMA qiyaligi)
  - kutilayotgan narx diapazoni (ATR volatilligi asosida)
  - kalit qo'llab-quvvatlash / qarshilik darajalari (yaqin min/max)
  - momentum (RSI, MACD)
  - ishonch darajasi (signallar nechta jihatdan mos kelishiga qarab)
Har bir prognozga disclaimer biriktiriladi.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from . import indicators


@dataclass
class Forecast:
    symbol: str
    price: float
    trend: str            # "Ko'tarilish" | "Tushish" | "Yon harakat"
    bias: str             # "Sotib olish moyilligi" | "Sotish moyilligi" | "Neytral"
    range_low: float      # keyingi davr kutilayotgan past chegara
    range_high: float     # keyingi davr kutilayotgan yuqori chegara
    support: float        # yaqin qo'llab-quvvatlash
    resistance: float     # yaqin qarshilik
    rsi: float
    momentum: str         # "Kuchli" | "O'rtacha" | "Zaif"
    confidence: int       # 0–100 (ehtimollik, kafolat emas)
    horizon: str          # masalan "keyingi 4 sham"


def _slope(series: pd.Series, lookback: int = 5) -> float:
    """Oxirgi `lookback` nuqtadagi o'zgarish foizi — trend qiyaligi."""
    if len(series) < lookback + 1:
        return 0.0
    start, end = series.iloc[-lookback - 1], series.iloc[-1]
    return (end - start) / start * 100 if start else 0.0


def generate(df: pd.DataFrame, symbol: str, horizon_bars: int = 4) -> Forecast:
    """Tarixiy OHLCV asosida prognoz qaytaradi."""
    close = df["close"]
    price = float(close.iloc[-1])

    ema_fast = indicators.ema(close, 9)
    ema_slow = indicators.ema(close, 21)
    rsi_now = float(indicators.rsi(close, 14).iloc[-1])
    macd_df = indicators.macd(close)
    atr_now = float(indicators.atr(df, 14).iloc[-1])

    fast_slope = _slope(ema_fast)
    above = ema_fast.iloc[-1] > ema_slow.iloc[-1]
    macd_hist = float(macd_df["histogram"].iloc[-1])

    # --- Trend ---
    if above and fast_slope > 0.3:
        trend, bias = "Ko'tarilish", "Sotib olish moyilligi"
    elif not above and fast_slope < -0.3:
        trend, bias = "Tushish", "Sotish moyilligi"
    else:
        trend, bias = "Yon harakat", "Neytral"

    # --- Kutilayotgan diapazon (ATR * horizon, soxta aniqliksiz) ---
    expected_move = atr_now * (horizon_bars ** 0.5)  # vaqt bo'yicha kvadrat-ildiz
    range_low = price - expected_move
    range_high = price + expected_move

    # --- Kalit darajalar (yaqin 30 shamning min/max) ---
    window = df.tail(30)
    support = float(window["low"].min())
    resistance = float(window["high"].max())

    # --- Momentum ---
    abs_hist = abs(macd_hist)
    avg_price = price if price else 1
    if abs_hist / avg_price * 100 > 0.15:
        momentum = "Kuchli"
    elif abs_hist / avg_price * 100 > 0.05:
        momentum = "O'rtacha"
    else:
        momentum = "Zaif"

    # --- Ishonch: nechta jihat bir yo'nalishni ko'rsatyapti ---
    signals_aligned = 0
    total = 3
    bullish = bias == "Sotib olish moyilligi"
    bearish = bias == "Sotish moyilligi"
    if bullish:
        signals_aligned += int(above) + int(rsi_now > 50) + int(macd_hist > 0)
    elif bearish:
        signals_aligned += int(not above) + int(rsi_now < 50) + int(macd_hist < 0)
    else:
        signals_aligned = 1  # neytralda past ishonch
    confidence = int(signals_aligned / total * 70) + 15  # 15–85 oralig'i

    return Forecast(
        symbol=symbol,
        price=price,
        trend=trend,
        bias=bias,
        range_low=range_low,
        range_high=range_high,
        support=support,
        resistance=resistance,
        rsi=rsi_now,
        momentum=momentum,
        confidence=confidence,
        horizon=f"keyingi {horizon_bars} sham",
    )
