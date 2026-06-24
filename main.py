"""Kirish nuqtasi — demo yoki real rejimda botni ishga tushiradi.

Ishga tushirish:
    python main.py

Rejim .env dagi MODE bilan boshqariladi:
    MODE=paper  -> demo (soxta pul, real narx) — xavfsiz, shu yerdan boshlang
    MODE=live   -> real pul (API kalit kerak) — faqat demo'da ishonch hosil qilgach
"""
import asyncio
import logging
import os
from logging.handlers import RotatingFileHandler

from config import config
from src.bot import TradingBot
from src.broker import build_broker
from src.engine import Engine
from src.exchange import Market
from src.storage import Storage
from src.strategy import StrategyParams
from src.trade_journal import TradeJournal
from src.trader import Trader


def _setup_logging() -> None:
    """Konsol + aylanuvchi fayl logi (logs/bot.log)."""
    os.makedirs(config.log_dir, exist_ok=True)
    fmt = logging.Formatter(
        "%(asctime)s  %(name)s  %(levelname)s  %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    file_handler = RotatingFileHandler(
        os.path.join(config.log_dir, "bot.log"),
        maxBytes=5_000_000, backupCount=5, encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    logging.basicConfig(level=logging.INFO, handlers=[console, file_handler])


_setup_logging()


def build_trader() -> Trader:
    market = Market(config.exchange)
    storage = Storage(config.database_url)
    params = StrategyParams(
        strategy=config.strategy,
        ema_fast=config.ema_fast,
        ema_slow=config.ema_slow,
        hma_fast=config.hma_fast,
        hma_slow=config.hma_slow,
        rsi_period=config.rsi_period,
        rsi_overbought=config.rsi_overbought,
        rsi_oversold=config.rsi_oversold,
        rsi_threshold=config.rsi_threshold,
        linreg_length=config.linreg_length,
        adx_min=config.adx_min,
    )
    engine = Engine(market, storage, params)
    broker = build_broker(config, market)
    journal = TradeJournal(
        os.path.join(config.log_dir, "trades.jsonl"), config.journal_enabled
    )
    return Trader(config, engine, broker, storage, journal)


async def main() -> None:
    problems = config.validate()
    if problems:
        print("Sozlamalarda muammo bor (.env faylni to'ldiring):")
        for p in problems:
            print(f"  - {p}")
        print("\nNamuna uchun: cp .env.example .env")
        return

    if config.is_live:
        print("\n" + "!" * 60)
        print("  DIQQAT: LIVE REJIM — REAL PUL ISHLATILADI")
        print(f"  Max kapital: ${config.max_capital_usd:.0f}  |  Har savdo: ${config.position_size_usd:.0f}")
        print("!" * 60 + "\n")

    bot = TradingBot(config, build_trader())
    await bot.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("\nBot to'xtatildi.")
