"""Savdo jurnali — botning har bir qarorini JSONL faylga yozadi.

Har bir qator — bitta JSON yozuv (signal, ochish, yopish, o'tkazib yuborish,
equity). Keyin bu faylni tahlilga yuborib, strategiyani yaxshilash mumkin.

Format namunasi:
  {"ts": "...", "type": "signal", "symbol": "BTC/USDT", "action": "HOLD", ...}
  {"ts": "...", "type": "open",   "symbol": "BTC/USDT", "price": 64000, ...}
  {"ts": "...", "type": "close",  "symbol": "BTC/USDT", "pnl_usd": -1.2, ...}
  {"ts": "...", "type": "equity", "total": 998.8, ...}
"""
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("journal")


class TradeJournal:
    def __init__(self, path: str = "logs/trades.jsonl", enabled: bool = True):
        self.enabled = enabled
        self.path = Path(path)
        if enabled:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, **record) -> None:
        """Bitta yozuvni JSONL faylga qo'shadi (UTC vaqt avtomatik qo'shiladi)."""
        if not self.enabled:
            return
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **record,
        }
        try:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception as exc:  # jurnal xatosi botni to'xtatmasin
            log.warning("Jurnal yozilmadi: %s", exc)
