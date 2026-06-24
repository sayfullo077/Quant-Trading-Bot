"""Barcha sozlamalar shu yerda — .env fayldan o'qiladi."""
import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _split(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass
class Config:
    # Telegram
    telegram_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_chat_id: str = os.getenv("TELEGRAM_CHAT_ID", "")

    # --- Kanal va majburiy obuna ---
    # Kanal username (@bilan) yoki ID (-100...). Bot kanalда ADMIN bo'lishi shart.
    channel_id: str = os.getenv("CHANNEL_ID", "")
    channel_url: str = os.getenv("CHANNEL_URL", "")  # https://t.me/...
    require_subscription: bool = os.getenv("REQUIRE_SUBSCRIPTION", "true").lower() == "true"
    # Kanalga avtomatik post oralig'i (daqiqa)
    publish_interval_minutes: int = int(os.getenv("PUBLISH_INTERVAL_MINUTES", "5"))
    forecast_enabled: bool = os.getenv("FORECAST_ENABLED", "true").lower() == "true"
    # Rotatsiya: har postda BOSHQA tanga (kanal jonli, spam emas).
    # False bo'lsa — har siklda barcha tangalar birdaniga post qilinadi.
    publish_rotate: bool = os.getenv("PUBLISH_ROTATE", "true").lower() == "true"

    # --- Premium (TG Stars) — hozircha O'CHIQ, infratuzilma tayyor ---
    enable_premium: bool = os.getenv("ENABLE_PREMIUM", "false").lower() == "true"
    # $50/oy. TG Stars (XTR) miqdori — Telegram narxi bo'yicha sozlanadi.
    premium_price_stars: int = int(os.getenv("PREMIUM_PRICE_STARS", "2500"))
    premium_days: int = int(os.getenv("PREMIUM_DAYS", "30"))

    # Qo'shimcha adminlar (vergul bilan, chat_id). Asosiy admin = telegram_chat_id.
    extra_admins: list[str] = field(
        default_factory=lambda: _split(os.getenv("EXTRA_ADMINS", ""))
    )

    @property
    def admin_ids(self) -> set[str]:
        ids = {self.telegram_chat_id} | set(self.extra_admins)
        return {i for i in ids if i}

    # Bozor
    exchange: str = os.getenv("EXCHANGE", "binance")
    symbols: list[str] = field(
        default_factory=lambda: _split(os.getenv(
            "SYMBOLS",
            "BTC/USDT,ETH/USDT,SOL/USDT,BNB/USDT,XRP/USDT,ADA/USDT,DOGE/USDT,AVAX/USDT",
        ))
    )
    timeframe: str = os.getenv("TIMEFRAME", "15m")
    check_interval_minutes: int = int(os.getenv("CHECK_INTERVAL_MINUTES", "15"))

    # Strategiya: "ema" (oddiy, har TF) yoki "hma" (CoinQuant, 4h uchun kuchli)
    strategy: str = os.getenv("STRATEGY", "ema").lower()
    ema_fast: int = int(os.getenv("EMA_FAST", "9"))
    ema_slow: int = int(os.getenv("EMA_SLOW", "21"))
    hma_fast: int = int(os.getenv("HMA_FAST", "16"))
    hma_slow: int = int(os.getenv("HMA_SLOW", "65"))
    rsi_period: int = int(os.getenv("RSI_PERIOD", "14"))
    rsi_overbought: float = float(os.getenv("RSI_OVERBOUGHT", "70"))
    rsi_oversold: float = float(os.getenv("RSI_OVERSOLD", "30"))
    rsi_threshold: float = float(os.getenv("RSI_THRESHOLD", "52"))  # hma uchun
    linreg_length: int = int(os.getenv("LINREG_LENGTH", "50"))       # hma uchun
    adx_min: float = float(os.getenv("ADX_MIN", "0"))  # 0=o'chiq, 20-25=anti-chop filtri

    # --- Savdo rejimi ---
    # "paper" = soxta pul, real narx (demo).  "live" = real pul (ehtiyot bo'ling!)
    mode: str = os.getenv("MODE", "paper").lower()

    # Demo hisob boshlang'ich balansi (faqat paper rejimda)
    paper_start_balance: float = float(os.getenv("PAPER_START_BALANCE", "1000"))

    # Userlar uchun shaxsiy demo hisob boshlang'ich balansi (o'rganish)
    demo_start_balance: float = float(os.getenv("DEMO_START_BALANCE", "10000"))

    # Risk nazorati (ikkala rejimda ham amal qiladi)
    position_size_usd: float = float(os.getenv("POSITION_SIZE_USD", "50"))
    max_open_positions: int = int(os.getenv("MAX_OPEN_POSITIONS", "2"))
    # Real rejimda jami ochiq pul shu chegaradan oshmaydi — sizning xavfsizlik to'ringiz.
    max_capital_usd: float = float(os.getenv("MAX_CAPITAL_USD", "10"))
    stop_loss_pct: float = float(os.getenv("STOP_LOSS_PCT", "2"))
    take_profit_pct: float = float(os.getenv("TAKE_PROFIT_PCT", "4"))
    fee_pct: float = float(os.getenv("FEE_PCT", "0.1"))

    # Live rejim uchun API kalitlar (paper'da shart emas)
    api_key: str = os.getenv("API_KEY", "")
    api_secret: str = os.getenv("API_SECRET", "")

    # PostgreSQL ulanish satri (produksiya DB)
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql://postgres@localhost:5432/tradingbot"
    )

    # Loglar va savdo jurnali (tahlil uchun)
    log_dir: str = os.getenv("LOG_DIR", "logs")
    journal_enabled: bool = os.getenv("JOURNAL_ENABLED", "true").lower() == "true"

    @property
    def is_live(self) -> bool:
        return self.mode == "live"

    def validate(self) -> list[str]:
        """Yetishmayotgan sozlamalarni qaytaradi (bo'sh bo'lsa — hammasi joyida)."""
        problems = []
        if not self.telegram_token:
            problems.append("TELEGRAM_BOT_TOKEN bo'sh")
        if not self.telegram_chat_id:
            problems.append("TELEGRAM_CHAT_ID bo'sh")
        if self.ema_fast >= self.ema_slow:
            problems.append("EMA_FAST EMA_SLOW dan kichik bo'lishi kerak")
        if self.mode not in ("paper", "live"):
            problems.append("MODE 'paper' yoki 'live' bo'lishi kerak")
        if self.is_live and (not self.api_key or not self.api_secret):
            problems.append("Live rejim uchun API_KEY va API_SECRET kerak")
        if self.is_live and self.position_size_usd > self.max_capital_usd:
            problems.append(
                "POSITION_SIZE_USD MAX_CAPITAL_USD dan oshmasligi kerak (real pul xavfi)"
            )
        return problems


config = Config()
