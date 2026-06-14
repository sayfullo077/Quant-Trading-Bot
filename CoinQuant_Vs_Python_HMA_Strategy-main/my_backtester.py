"""
my_backtester.py — Minimal event-driven long-only backtester (no external lib).

Designed for pre-computed entry_long / exit_long signal columns from
utils.prepare_dataset(). Executes at bar close (trade_on_close semantics).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from typing import Optional


_4H_BARS_PER_YEAR = 365.25 * 6  # 2191.5 bars per year on 4-hour data


# ============================================================================
# Core engine
# ============================================================================

def run_backtest(
    df: pd.DataFrame,
    cash: float = 100_000.0,
    commission: float = 0.0002,
    size_pct: float = 0.999,
    fractional_unit: float = 1 / 1e6,
    entry_col: str = "entry_long",
    exit_col: str = "exit_long",
    price_col: str = "Close",
    bars_per_year: float = _4H_BARS_PER_YEAR,
) -> dict:
    """
    Event-driven long-only backtester. Trades execute at bar close.

    Entry: ``entry_col`` is 1 → buy ``size_pct`` of available equity.
    Exit:  ``exit_col``  is 1 → sell the entire position.

    Commission is applied on both sides as a fraction of trade value
    (e.g. 0.0002 = 2 bps per side).

    Position sizing mirrors backtesting.py's fractional broker more closely:
    the requested ``size_pct`` budget must cover both principal and entry
    commission, and the resulting position is quantized to ``fractional_unit``.

    Returns
    -------
    dict with keys:
      'metrics'      pd.Series   — full performance statistics
      'equity_curve' pd.Series   — bar-level equity (mark-to-market)
      'trades'       pd.DataFrame — completed trade log
    """
    closes  = df[price_col].values.astype(float)
    entries = df[entry_col].values.astype(bool)
    exits   = df[exit_col].values.astype(bool)
    idx     = df.index
    n       = len(df)

    equity_arr   = np.empty(n, dtype=float)
    in_trade_arr = np.zeros(n, dtype=bool)
    trade_list   = []

    available   = float(cash)
    units       = 0.0
    entry_price = 0.0
    entry_cost  = 0.0
    entry_time  = None
    in_trade    = False

    for i in range(n):
        close = closes[i]

        # --- Exit first (so a cross-down cannot trigger an entry on the same bar) ---
        if in_trade and exits[i]:
            gross    = units * close
            comm_out = gross * commission
            net      = gross - comm_out
            available += net
            pnl      = net - entry_cost
            ret_pct  = pnl / entry_cost * 100
            trade_list.append({
                "EntryTime":  entry_time,
                "ExitTime":   idx[i],
                "EntryPrice": entry_price,
                "ExitPrice":  close,
                "Size":       units,
                "PnL":        pnl,
                "ReturnPct":  ret_pct,
                "Duration":   idx[i] - entry_time,
            })
            in_trade = False
            units    = 0.0

        # --- Entry ---
        if not in_trade and entries[i] and available > 0:
            gross_budget = available * size_pct
            unit_cost = close * (1 + commission)
            units = np.floor((gross_budget / unit_cost) / fractional_unit) * fractional_unit
            if units <= 0:
                equity_arr[i]   = available
                in_trade_arr[i] = in_trade
                continue

            trade_val  = units * close
            comm_in    = trade_val * commission
            total_out  = trade_val + comm_in
            available  -= total_out                  # principal + entry commission
            entry_cost  = total_out                  # total cash out-the-door
            entry_price = close
            entry_time  = idx[i]
            in_trade    = True

        equity_arr[i]   = available + (units * close if in_trade else 0.0)
        in_trade_arr[i] = in_trade

    eq     = pd.Series(equity_arr, index=idx, name="Equity")
    trades = pd.DataFrame(trade_list)

    metrics = _compute_metrics(
        eq, trades, closes, idx, float(cash), bars_per_year, in_trade_arr
    )
    return {"metrics": metrics, "equity_curve": eq, "trades": trades}


# ============================================================================
# Metrics
# ============================================================================

def _compute_metrics(
    eq: pd.Series,
    trades: pd.DataFrame,
    closes: np.ndarray,
    idx,
    initial_cash: float,
    bars_per_year: float,
    in_trade_arr: np.ndarray,
) -> pd.Series:
    start = idx[0]
    end   = idx[-1]

    try:
        years = max((end - start).days / 365.25, 1e-9)
    except Exception:
        years = 1.0

    final_eq     = float(eq.iloc[-1])
    peak_eq      = float(eq.max())
    total_return = (final_eq / initial_cash - 1) * 100
    bh_return    = (float(closes[-1]) / float(closes[0]) - 1) * 100
    annual_return = ((final_eq / initial_cash) ** (1 / years) - 1) * 100

    # Per-bar returns for volatility / Sharpe / Sortino
    bar_rets = eq.pct_change().dropna()
    vol_ann  = float(bar_rets.std() * np.sqrt(bars_per_year) * 100) if len(bar_rets) > 1 else np.nan
    if len(bar_rets) > 1 and bar_rets.std() > 0:
        sharpe = float(bar_rets.mean() / bar_rets.std() * np.sqrt(bars_per_year))
    else:
        sharpe = np.nan
    neg_rets = bar_rets[bar_rets < 0]
    if len(neg_rets) > 1 and neg_rets.std() > 0:
        sortino = float(bar_rets.mean() / neg_rets.std() * np.sqrt(bars_per_year))
    else:
        sortino = np.nan

    # Drawdown
    rolling_max = eq.cummax()
    dd_series   = (eq - rolling_max) / rolling_max * 100
    max_dd      = float(dd_series.min())
    neg_dd      = dd_series[dd_series < 0]
    avg_dd      = float(neg_dd.mean()) if len(neg_dd) > 0 else 0.0
    calmar      = annual_return / abs(max_dd) if max_dd < 0 else np.nan

    max_dd_dur, avg_dd_dur = _drawdown_durations(eq, idx)
    exposure_pct = float(in_trade_arr.sum() / len(in_trade_arr) * 100)

    n_trades = len(trades)
    if n_trades > 0:
        wins      = trades[trades["PnL"] > 0]
        losses    = trades[trades["PnL"] <= 0]
        win_rate  = len(wins) / n_trades * 100
        best      = float(trades["ReturnPct"].max())
        worst     = float(trades["ReturnPct"].min())
        avg_trade = float(trades["ReturnPct"].mean())
        loss_sum  = abs(losses["PnL"].sum())
        pf        = float(wins["PnL"].sum() / loss_sum) if loss_sum > 0 else np.inf
        expectancy = avg_trade
    else:
        win_rate = best = worst = avg_trade = expectancy = pf = np.nan

    return pd.Series({
        "Start":                 start,
        "End":                   end,
        "Duration":              end - start,
        "Exposure Time [%]":     round(exposure_pct, 6),
        "Equity Final [$]":      round(final_eq, 5),
        "Equity Peak [$]":       round(peak_eq, 6),
        "Return [%]":            round(total_return, 5),
        "Buy & Hold Return [%]": round(bh_return, 6),
        "Return (Ann.) [%]":     round(annual_return, 6),
        "Volatility (Ann.) [%]": round(vol_ann, 6),
        "Sharpe Ratio":          round(sharpe, 6),
        "Sortino Ratio":         round(sortino, 6),
        "Calmar Ratio":          round(calmar, 6),
        "Max. Drawdown [%]":     round(max_dd, 6),
        "Avg. Drawdown [%]":     round(avg_dd, 6),
        "Max. Drawdown Duration": max_dd_dur,
        "Avg. Drawdown Duration": avg_dd_dur,
        "# Trades":              n_trades,
        "Win Rate [%]":          round(win_rate, 6),
        "Best Trade [%]":        round(best, 6),
        "Worst Trade [%]":       round(worst, 6),
        "Avg. Trade [%]":        round(avg_trade, 6),
        "Profit Factor":         round(float(pf), 6),
        "Expectancy [%]":        round(expectancy, 6),
    }, name="value")


def _drawdown_durations(eq: pd.Series, idx) -> tuple:
    """Return (max_drawdown_duration, avg_drawdown_duration) as Timedeltas."""
    rolling_max = eq.cummax()
    in_dd = rolling_max > eq

    durations = []
    dd_start  = None
    for i in range(len(idx)):
        if in_dd.iloc[i] and dd_start is None:
            dd_start = idx[i]
        elif not in_dd.iloc[i] and dd_start is not None:
            durations.append(idx[i] - dd_start)
            dd_start = None
    if dd_start is not None:
        durations.append(idx[-1] - dd_start)

    if not durations:
        zero = pd.Timedelta(0)
        return zero, zero

    max_dur = max(durations)
    avg_dur = sum(durations, pd.Timedelta(0)) / len(durations)
    return max_dur, avg_dur


# ============================================================================
# Metrics display helper
# ============================================================================

def compare_metrics(
    our_result: dict,
    btpy_stats=None,
    our_label: str = "Custom BT",
    btpy_label: str = "backtesting.py",
) -> pd.DataFrame:
    """
    Return a side-by-side DataFrame of our metrics vs backtesting.py stats.
    Pass ``btpy_stats=None`` to show only our metrics.
    """
    our = our_result["metrics"]
    if btpy_stats is not None:
        from utils import headline_stats
        btpy = headline_stats(btpy_stats)
        shared = our.index.intersection(btpy.index)
        return pd.DataFrame({btpy_label: btpy.reindex(shared), our_label: our.reindex(shared)})
    return our.to_frame()


# ============================================================================
# Equity curve plot
# ============================================================================

def plot_equity_curve(
    result: dict,
    df_ohlc: pd.DataFrame,
    initial_cash: float = 100_000.0,
    title: str = "Equity vs Buy & Hold (Custom Backtester)",
) -> go.Figure:
    """
    Plot equity curve from run_backtest() result against a normalized
    Buy & Hold baseline, both starting at ``initial_cash``.
    """
    eq = result["equity_curve"]

    bh_src = df_ohlc["Close"].copy()
    if (
        isinstance(bh_src.index, pd.DatetimeIndex)
        and bh_src.index.tz is not None
        and (not isinstance(eq.index, pd.DatetimeIndex) or eq.index.tz is None)
    ):
        bh_src.index = bh_src.index.tz_localize(None)
    bh = bh_src.reindex(eq.index, method="ffill")
    bh = bh / bh.iloc[0] * initial_cash

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=eq.index, y=eq.values, mode="lines",
        name=f"Strategy ({result['metrics']['# Trades']} trades)",
        line=dict(width=2, color="#16a34a"),
    ))
    fig.add_trace(go.Scatter(
        x=bh.index, y=bh.values, mode="lines",
        name="Buy & Hold", line=dict(width=1.5, color="#eab308", dash="dot"),
    ))
    fig.update_layout(
        title=title,
        xaxis_title="Time",
        yaxis_title="Equity ($)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        margin=dict(l=40, r=20, t=60, b=40),
        height=420,
        hovermode="x unified",
    )
    return fig
