"""Signalni chiroyli matnga aylantirish."""
from .strategy import Signal

_EMOJI = {"BUY": "\U0001F7E2", "SELL": "\U0001F534", "HOLD": "⚪"}


def format_signal(signal: Signal) -> str:
    emoji = _EMOJI.get(signal.action, "")
    return (
        f"{emoji} <b>{signal.action}</b>  —  <code>{signal.symbol}</code>\n"
        f"Narx: <b>{signal.price:,.2f}</b>\n"
        f"RSI: {signal.rsi:.0f}\n"
        f"Sabab: {signal.reason}\n\n"
        f"<i>Bu maslahat, buyruq emas. Qaror — sizniki.</i>"
    )


def format_scan(signals: list[Signal]) -> str:
    lines = ["<b>Bozor holati</b>\n"]
    for s in signals:
        emoji = _EMOJI.get(s.action, "")
        lines.append(f"{emoji} {s.symbol}: {s.action}  ({s.price:,.2f}, RSI {s.rsi:.0f})")
    return "\n".join(lines)
