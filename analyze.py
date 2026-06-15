"""Savdo jurnalini (logs/trades.jsonl) tahlil qilib qisqa hisobot beradi.

Ishga tushirish:
    python analyze.py                 # logs/trades.jsonl
    python analyze.py boshqa.jsonl
"""
import json
import sys
from collections import Counter, defaultdict


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else "logs/trades.jsonl"
    try:
        with open(path, encoding="utf-8") as f:
            records = [json.loads(line) for line in f if line.strip()]
    except FileNotFoundError:
        print(f"Fayl topilmadi: {path}")
        return

    if not records:
        print("Jurnal bo'sh.")
        return

    types = Counter(r["type"] for r in records)
    closes = [r for r in records if r["type"] == "close"]
    equities = [r for r in records if r["type"] == "equity"]
    signals = [r for r in records if r["type"] == "signal"]

    print(f"\n{'=' * 56}")
    print(f"  SAVDO JURNALI TAHLILI — {path}")
    print(f"{'=' * 56}")
    print(f"  Davr: {records[0]['ts']}  →  {records[-1]['ts']}")
    print(f"  Yozuvlar: {len(records)}  {dict(types)}")

    # Signal taqsimoti
    if signals:
        actions = Counter(s["action"] for s in signals)
        print(f"\n  Signallar: {dict(actions)}")

    # Yopilgan savdolar
    if closes:
        pnls = [c["pnl_usd"] for c in closes]
        wins = [p for p in pnls if p > 0]
        total = sum(pnls)
        print(f"\n  Yopilgan savdolar: {len(closes)}")
        print(f"  G'alaba foizi    : {len(wins) / len(closes) * 100:.1f}%")
        print(f"  Jami P&L         : ${total:+.2f}")
        print(f"  O'rtacha / savdo : ${total / len(closes):+.2f}")
        print(f"  Eng yaxshi       : ${max(pnls):+.2f}")
        print(f"  Eng yomon        : ${min(pnls):+.2f}")
        # Sabab bo'yicha
        reasons = Counter(c.get("reason", "?") for c in closes)
        print(f"  Chiqish sabablari: {dict(reasons)}")
        # Tanga bo'yicha
        by_sym = defaultdict(float)
        for c in closes:
            by_sym[c["symbol"]] += c["pnl_usd"]
        print("  Tanga bo'yicha P&L:")
        for sym, pnl in sorted(by_sym.items(), key=lambda x: x[1], reverse=True):
            print(f"     {sym:12} ${pnl:+.2f}")

    # Equity
    if equities:
        start, end = equities[0]["total"], equities[-1]["total"]
        peak = max(e["total"] for e in equities)
        low = min(e["total"] for e in equities)
        print(f"\n  Equity: ${start:.2f} → ${end:.2f}  ({(end - start):+.2f})")
        print(f"  Peak: ${peak:.2f} | Low: ${low:.2f}")

    print(f"{'=' * 56}\n")


if __name__ == "__main__":
    main()
