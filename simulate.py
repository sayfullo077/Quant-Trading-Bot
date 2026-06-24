"""Demo simulyatsiya — botni TEZLASHTIRILGAN holda savdo qilayotganini ko'rsatadi.

Tarixiy ma'lumotni sham-basham o'tkazib, aynan real botdagi mantiq bilan
(ochish / yopish / stop-loss / take-profit / balans) savdo qiladi va har bir
amalni ekranda ko'rsatadi. Real vaqtni kutmasdan butun jarayonni ko'rasiz.

Ishga tushirish:
    python simulate.py BTC/USDT 1h
    python simulate.py ETH/USDT 15m
"""
import sys

from config import config
from src.exchange import Market
from src.indicators import rsi
from src.strategy import StrategyParams, compute_signals


def simulate(symbol: str, timeframe: str) -> None:
    p = StrategyParams(
        strategy=config.strategy,
        ema_fast=config.ema_fast, ema_slow=config.ema_slow,
        hma_fast=config.hma_fast, hma_slow=config.hma_slow,
        rsi_period=config.rsi_period, rsi_overbought=config.rsi_overbought,
        rsi_oversold=config.rsi_oversold,
        rsi_threshold=config.rsi_threshold, linreg_length=config.linreg_length,
        adx_min=config.adx_min,
    )
    market = Market(config.exchange)
    print(f"Tarixiy ma'lumot yuklanmoqda: {symbol} {timeframe} ...")
    df = market.fetch_ohlcv(symbol, timeframe, limit=1000).reset_index(drop=True)

    close = df["close"]
    rsi_s = rsi(close, p.rsi_period)
    # Signallar — live savdo bilan AYNAN bir manbadan
    entries, exits = compute_signals(df, p)

    balance = config.paper_start_balance
    size = config.position_size_usd
    fee = config.fee_pct / 100

    position = None  # {"amount", "entry", "cost"}
    trades = []

    print(f"\n{'=' * 64}")
    print(f"  DEMO SAVDO: {symbol} ({timeframe})  —  strategiya: {p.strategy.upper()}")
    print(f"  Boshlang'ich balans: ${balance:,.2f}  |  Har savdo: ${size:.0f}")
    print(f"  Stop-loss: -{config.stop_loss_pct}%  Take-profit: +{config.take_profit_pct}%")
    print(f"{'=' * 64}\n")

    for i in range(1, len(close)):
        price = close.iloc[i]
        ts = df["timestamp"].iloc[i]
        r = rsi_s.iloc[i]

        # Ochiq pozitsiya bo'lsa — chiqishni tekshiramiz
        if position:
            change = (price - position["entry"]) / position["entry"] * 100
            reason = None
            if change <= -config.stop_loss_pct:
                reason = "STOP-LOSS"
            elif change >= config.take_profit_pct:
                reason = "TAKE-PROFIT"
            elif exits.iloc[i]:
                reason = "SELL signal"
            if reason:
                proceeds = position["amount"] * price * (1 - fee)
                pnl = proceeds - position["cost"]
                balance += proceeds
                trades.append(pnl)
                mark = "+" if pnl >= 0 else ""
                print(f"  {ts}  CLOSE {symbol} @ {price:>10,.2f}  "
                      f"[{reason:11}]  P&L: {mark}${pnl:>7.2f} ({mark}{change:.2f}%)  "
                      f"Balans: ${balance:,.2f}")
                position = None
            continue

        # Pozitsiya yo'q — BUY signalida ochamiz
        if entries.iloc[i] and balance >= size:
            amount = size * (1 - fee) / price
            balance -= size
            position = {"amount": amount, "entry": price, "cost": size}
            print(f"  {ts}  OPEN  {symbol} @ {price:>10,.2f}  "
                  f"[BUY, RSI {r:.0f}]   ${size:.0f} ishlatildi          "
                  f"Balans: ${balance:,.2f}")

    # Ochiq qolgan pozitsiyani oxirgi narxda yopamiz (baholash uchun)
    if position:
        price = close.iloc[-1]
        proceeds = position["amount"] * price * (1 - fee)
        pnl = proceeds - position["cost"]
        balance += proceeds
        trades.append(pnl)
        print(f"  (oxirida ochiq pozitsiya yopildi: P&L ${pnl:+.2f})")

    _summary(balance, trades)


def _summary(balance: float, trades: list[float]) -> None:
    start = config.paper_start_balance
    total_pnl = balance - start
    print(f"\n{'=' * 64}")
    print("  YAKUNIY NATIJA")
    print(f"{'=' * 64}")
    if not trades:
        print("  Bu davrda birorta savdo bo'lmadi.")
        print("  Maslahat: boshqa timeframe (15m, 1h) yoki juftlikni sinang.")
        print(f"{'=' * 64}\n")
        return
    wins = [t for t in trades if t > 0]
    print(f"  Savdolar soni     : {len(trades)}")
    print(f"  G'alaba foizi     : {len(wins) / len(trades) * 100:.1f}%  ({len(wins)}/{len(trades)})")
    print(f"  Boshlang'ich      : ${start:,.2f}")
    print(f"  Yakuniy balans    : ${balance:,.2f}")
    print(f"  Sof natija        : ${total_pnl:+,.2f}  ({total_pnl / start * 100:+.2f}%)")
    print(f"{'=' * 64}")
    if total_pnl > 0:
        print("  Demo'da ijobiy. Lekin bu o'tmish — kelajak kafolati emas.")
    else:
        print("  Demo'da zarar. Real pulga o'tishdan oldin strategiyani yaxshilang.")
    print(f"{'=' * 64}\n")


def main() -> None:
    symbol = sys.argv[1] if len(sys.argv) > 1 else "BTC/USDT"
    timeframe = sys.argv[2] if len(sys.argv) > 2 else "1h"
    simulate(symbol, timeframe)


if __name__ == "__main__":
    main()
