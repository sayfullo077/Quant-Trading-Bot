"""HMA strategiyasini SOF pandas bilan qayta yozib, real datada tekshirish.
pandas_ta shart emas — HMA, WMA, LinReg qo'lda yoziladi."""
import math
import time
import sys

import numpy as np
import pandas as pd
import ccxt


def fetch(symbol="BTC/USDT", timeframe="4h", since="2022-01-01"):
    ex = ccxt.binance({"enableRateLimit": True})
    since_ms = ex.parse8601(f"{since}T00:00:00Z")
    end_ms = ex.milliseconds()
    rows = []
    while since_ms < end_ms:
        batch = ex.fetch_ohlcv(symbol, timeframe, since=since_ms, limit=1000)
        if not batch:
            break
        rows += batch
        if batch[-1][0] <= since_ms:
            break
        since_ms = batch[-1][0] + 1
        time.sleep(ex.rateLimit / 1000)
    df = pd.DataFrame(rows, columns=["ts", "Open", "High", "Low", "Close", "Volume"])
    df["ts"] = pd.to_datetime(df["ts"], unit="ms")
    return df.set_index("ts")


def wma(s, n):
    w = np.arange(1, n + 1)
    return s.rolling(n).apply(lambda x: np.dot(x, w) / w.sum(), raw=True)


def hma(s, n):
    half, sq = int(n / 2), int(math.sqrt(n))
    return wma(2 * wma(s, half) - wma(s, n), sq)


def rsi(s, n=14):
    d = s.diff()
    g = d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    l = (-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    return 100 - 100 / (1 + g / l.replace(0, 1e-10))


def linreg(s, n=50):
    x = np.arange(n)
    def f(y):
        b, a = np.polyfit(x, y, 1)
        return a + b * (n - 1)
    return s.rolling(n).apply(f, raw=True)


def backtest(df, entries, exits, fee=0.0006):
    cash, units, in_pos, entry = 1.0, 0.0, False, 0.0
    eq = []
    trades = []
    closes = df["Close"].values
    for i in range(len(df)):
        c = closes[i]
        if in_pos and exits[i]:
            cash = units * c * (1 - fee)
            trades.append((c - entry) / entry)
            in_pos, units = False, 0.0
        if not in_pos and entries[i]:
            units = cash * (1 - fee) / c
            cash, in_pos, entry = 0.0, True, c
        eq.append(cash + units * c)
    return pd.Series(eq, index=df.index), trades


def run(symbol, since):
    df = fetch(symbol, "4h", since)
    print(f"{symbol}: {len(df)} ta 4h sham ({df.index[0].date()} -> {df.index[-1].date()})")
    c = df["Close"]

    # --- HMA strategiyasi (CoinQuant) ---
    hf, hs = hma(c, 16), hma(c, 65)
    r = rsi(c, 14)
    lr = linreg(c, 50)
    cross_up = (hf.shift(1) <= hs.shift(1)) & (hf > hs)
    cross_dn = (hf.shift(1) >= hs.shift(1)) & (hf < hs)
    hma_entry = (cross_up & (r > 52) & (c > lr)).fillna(False).values
    hma_exit = cross_dn.fillna(False).values

    # --- Bizning EMA strategiyasi (taqqoslash uchun) ---
    ef = c.ewm(span=9, adjust=False).mean()
    es = c.ewm(span=21, adjust=False).mean()
    eu = (ef.shift(1) <= es.shift(1)) & (ef > es)
    ed = (ef.shift(1) >= es.shift(1)) & (ef < es)
    ema_entry = (eu & (r < 70)).fillna(False).values
    ema_exit = ed.fillna(False).values

    bh = c.iloc[-1] / c.iloc[0]
    for label, ent, exi in [("HMA (CoinQuant)", hma_entry, hma_exit),
                             ("EMA (bizniki)", ema_entry, ema_exit)]:
        eq, tr = backtest(df, ent, exi)
        total = (eq.iloc[-1] - 1) * 100
        wins = [t for t in tr if t > 0]
        wr = len(wins) / len(tr) * 100 if tr else 0
        dd = ((eq - eq.cummax()) / eq.cummax()).min() * 100
        pf_w = sum(t for t in tr if t > 0)
        pf_l = abs(sum(t for t in tr if t < 0))
        pf = pf_w / pf_l if pf_l else float("inf")
        print(f"  {label:18}: jami {total:+8.1f}%  | savdolar {len(tr):3} | "
              f"win {wr:4.1f}% | PF {pf:.2f} | maxDD {dd:.1f}%")
    print(f"  {'Buy & Hold':18}: jami {(bh-1)*100:+8.1f}%")
    print()


if __name__ == "__main__":
    since = sys.argv[1] if len(sys.argv) > 1 else "2022-01-01"
    for sym in ["BTC/USDT", "ETH/USDT"]:
        run(sym, since)
