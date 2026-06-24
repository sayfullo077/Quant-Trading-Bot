"""Backtest — strategiyani TARIXIY ma'lumotda sinash. Hech qanday pul xavf ostida emas.

Bu eng muhim fayl: real pul qo'yishdan OLDIN strategiyangiz o'tmishda qanday
ishlaganini ko'rsatadi. Yaxshi backtest = kelajakda foyda kafolati EMAS, lekin
yomon backtest = aniq signal: bu strategiyani real puldan uzoq tuting.

Ishga tushirish:
    python backtest.py BTC/USDT 1h
    python backtest.py ETH/USDT 15m
"""
import sys

import pandas as pd

from config import config
from src.exchange import Market
from src.strategy import StrategyParams, compute_signals


def _params() -> StrategyParams:
    return StrategyParams(
        strategy=config.strategy,
        ema_fast=config.ema_fast, ema_slow=config.ema_slow,
        hma_fast=config.hma_fast, hma_slow=config.hma_slow,
        rsi_period=config.rsi_period,
        rsi_overbought=config.rsi_overbought, rsi_oversold=config.rsi_oversold,
        rsi_threshold=config.rsi_threshold, linreg_length=config.linreg_length,
        adx_min=config.adx_min,
    )


def run_backtest(
    df: pd.DataFrame, params: StrategyParams, fee_pct: float = 0.1
) -> dict:
    """Long-only backtest — strategiyaning yagona compute_signals manbasidan.

    fee_pct — har bir savdo uchun komissiya (Binance ~0.1%).
    """
    entries, exits = compute_signals(df, params)
    entries = entries.reset_index(drop=True)
    exits = exits.reset_index(drop=True)
    close = df["close"].reset_index(drop=True)

    in_position = False
    entry_price = 0.0
    trades: list[dict] = []

    for i in range(1, len(close)):
        price = close.iloc[i]
        if not in_position and entries.iloc[i]:
            in_position = True
            entry_price = price
        elif in_position and exits.iloc[i]:
            gross = (price - entry_price) / entry_price * 100
            net = gross - 2 * fee_pct  # kirish + chiqish komissiyasi
            trades.append({"entry": entry_price, "exit": price, "return_pct": net})
            in_position = False

    if not trades:
        return {"trades": 0, "message": "Bu davrda birorta ham savdo bo'lmadi."}

    returns = [t["return_pct"] for t in trades]
    wins = [r for r in returns if r > 0]
    total_compound = 1.0
    for r in returns:
        total_compound *= 1 + r / 100

    return {
        "trades": len(trades),
        "win_rate": len(wins) / len(trades) * 100,
        "avg_return_pct": sum(returns) / len(returns),
        "best_pct": max(returns),
        "worst_pct": min(returns),
        "total_return_pct": (total_compound - 1) * 100,
        "returns": returns,
    }


def print_report(symbol: str, timeframe: str, result: dict) -> None:
    print(f"\n{'=' * 50}")
    print(f"  BACKTEST: {symbol}  ({timeframe})")
    print(f"{'=' * 50}")
    if result["trades"] == 0:
        print(f"  {result['message']}")
        print("  Maslahat: boshqa timeframe yoki uzunroq davrni sinab ko'ring.")
        return
    print(f"  Savdolar soni      : {result['trades']}")
    print(f"  G'alaba foizi      : {result['win_rate']:.1f}%")
    print(f"  O'rtacha daromad   : {result['avg_return_pct']:+.2f}% / savdo")
    print(f"  Eng yaxshi savdo   : {result['best_pct']:+.2f}%")
    print(f"  Eng yomon savdo    : {result['worst_pct']:+.2f}%")
    print(f"  Jami (compound)    : {result['total_return_pct']:+.2f}%")
    print(f"{'=' * 50}")
    verdict = result["total_return_pct"]
    if verdict > 5 and result["win_rate"] > 45:
        print("  Xulosa: umidvor. Paper trading bilan davom eting.")
    elif verdict > 0:
        print("  Xulosa: zaif ijobiy. Parametrlarni sozlash kerak.")
    else:
        print("  Xulosa: bu davrda zarar. Real pul QO'YMANG. Strategiyani o'zgartiring.")
    print()


def main() -> None:
    symbol = sys.argv[1] if len(sys.argv) > 1 else "BTC/USDT"
    timeframe = sys.argv[2] if len(sys.argv) > 2 else "1h"

    params = _params()
    print(f"Strategiya: {params.strategy.upper()}")
    print(f"Tarixiy ma'lumot yuklanmoqda: {symbol} {timeframe} ...")
    market = Market(config.exchange)
    df = market.fetch_ohlcv(symbol, timeframe, limit=1000)
    print(f"{len(df)} ta sham yuklandi "
          f"({df['timestamp'].iloc[0]} → {df['timestamp'].iloc[-1]})")

    result = run_backtest(df, params)
    print_report(symbol, timeframe, result)


if __name__ == "__main__":
    main()
