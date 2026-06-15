"""Ma'lumotlar saqlash — PostgreSQL (asyncpg + connection pool).

Produksiya darajasidagi DB: bir nechta foydalanuvchi, ishonchli, kengaytiriladigan.
Ulanish satri config.database_url (.env dagi DATABASE_URL) orqali beriladi.

Telegram ID'lari int32 dan oshishi mumkin — shuning uchun user_id maydonlari BIGINT.
"""
import asyncpg

from .strategy import Signal

_SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
    id          SERIAL PRIMARY KEY,
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    symbol      TEXT NOT NULL,
    action      TEXT NOT NULL,
    price       DOUBLE PRECISION NOT NULL,
    rsi         DOUBLE PRECISION,
    reason      TEXT
);

CREATE TABLE IF NOT EXISTS positions (
    symbol       TEXT PRIMARY KEY,
    amount       DOUBLE PRECISION NOT NULL,
    entry_price  DOUBLE PRECISION NOT NULL,
    cost_usd     DOUBLE PRECISION NOT NULL,
    opened_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS trades (
    id            SERIAL PRIMARY KEY,
    closed_at     TIMESTAMPTZ DEFAULT NOW(),
    symbol        TEXT NOT NULL,
    entry_price   DOUBLE PRECISION NOT NULL,
    exit_price    DOUBLE PRECISION NOT NULL,
    amount        DOUBLE PRECISION NOT NULL,
    pnl_usd       DOUBLE PRECISION NOT NULL,
    pnl_pct       DOUBLE PRECISION NOT NULL,
    reason        TEXT
);

CREATE TABLE IF NOT EXISTS account (
    id    INTEGER PRIMARY KEY CHECK (id = 1),
    cash  DOUBLE PRECISION NOT NULL
);

-- Bot avtonom hisobining kapital (equity) tarixi — o'sishni kuzatish uchun
CREATE TABLE IF NOT EXISTS equity_snapshots (
    id      SERIAL PRIMARY KEY,
    ts      TIMESTAMPTZ DEFAULT NOW(),
    equity  DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    user_id     BIGINT PRIMARY KEY,
    username    TEXT,
    full_name   TEXT,
    first_seen  TIMESTAMPTZ DEFAULT NOW(),
    is_blocked  INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS premium_users (
    user_id     BIGINT PRIMARY KEY,
    username    TEXT,
    granted_at  TIMESTAMPTZ DEFAULT NOW(),
    expires_at  TIMESTAMPTZ,
    source      TEXT DEFAULT 'admin'
);

CREATE TABLE IF NOT EXISTS ai_config (
    id              SERIAL PRIMARY KEY,
    name            TEXT NOT NULL,
    model_name      TEXT NOT NULL,
    api_token       TEXT,
    input_per_mtok  DOUBLE PRECISION DEFAULT 1.0,
    output_per_mtok DOUBLE PRECISION DEFAULT 5.0,
    tokens_input    BIGINT DEFAULT 0,
    tokens_output   BIGINT DEFAULT 0,
    cost_usd        DOUBLE PRECISION DEFAULT 0,
    is_active       INTEGER DEFAULT 0,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT
);

CREATE TABLE IF NOT EXISTS demo_accounts (
    user_id     BIGINT PRIMARY KEY,
    cash        DOUBLE PRECISION NOT NULL,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS demo_positions (
    id           SERIAL PRIMARY KEY,
    user_id      BIGINT NOT NULL,
    symbol       TEXT NOT NULL,
    amount       DOUBLE PRECISION NOT NULL,
    entry_price  DOUBLE PRECISION NOT NULL,
    cost_usd     DOUBLE PRECISION NOT NULL,
    opened_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS demo_trades (
    id           SERIAL PRIMARY KEY,
    user_id      BIGINT NOT NULL,
    symbol       TEXT NOT NULL,
    entry_price  DOUBLE PRECISION NOT NULL,
    exit_price   DOUBLE PRECISION NOT NULL,
    amount       DOUBLE PRECISION NOT NULL,
    pnl_usd      DOUBLE PRECISION NOT NULL,
    pnl_pct      DOUBLE PRECISION NOT NULL,
    closed_at    TIMESTAMPTZ DEFAULT NOW()
);
"""


class Storage:
    def __init__(self, dsn: str):
        self.dsn = dsn
        self.pool: asyncpg.Pool | None = None

    async def init(self) -> None:
        self.pool = await asyncpg.create_pool(self.dsn, min_size=1, max_size=10)
        async with self.pool.acquire() as con:
            await con.execute(_SCHEMA)
            # Eski bazalar uchun migratsiya (xavfsiz)
            await con.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS full_name TEXT")

    async def close(self) -> None:
        if self.pool:
            await self.pool.close()

    # --- Signallar ---
    async def save_signal(self, signal: Signal) -> None:
        async with self.pool.acquire() as con:
            await con.execute(
                "INSERT INTO signals (symbol, action, price, rsi, reason) "
                "VALUES ($1, $2, $3, $4, $5)",
                signal.symbol, signal.action, signal.price, signal.rsi, signal.reason,
            )

    async def recent_signals(self, limit: int = 5) -> list[dict]:
        async with self.pool.acquire() as con:
            rows = await con.fetch(
                "SELECT to_char(created_at, 'YYYY-MM-DD HH24:MI:SS') AS created_at, "
                "symbol, action, price, rsi FROM signals "
                "WHERE action != 'HOLD' ORDER BY id DESC LIMIT $1",
                limit,
            )
            return [dict(r) for r in rows]

    # --- Hisob (cash) ---
    async def get_cash(self, default: float) -> float:
        async with self.pool.acquire() as con:
            val = await con.fetchval("SELECT cash FROM account WHERE id = 1")
            if val is None:
                await con.execute(
                    "INSERT INTO account (id, cash) VALUES (1, $1) ON CONFLICT DO NOTHING",
                    default,
                )
                return default
            return float(val)

    async def set_cash(self, value: float) -> None:
        async with self.pool.acquire() as con:
            await con.execute(
                "INSERT INTO account (id, cash) VALUES (1, $1) "
                "ON CONFLICT (id) DO UPDATE SET cash = EXCLUDED.cash",
                value,
            )

    # --- Pozitsiyalar (avtonom trader) ---
    async def get_positions(self) -> dict[str, dict]:
        async with self.pool.acquire() as con:
            rows = await con.fetch("SELECT * FROM positions")
            return {r["symbol"]: dict(r) for r in rows}

    async def open_position(
        self, symbol: str, amount: float, entry_price: float, cost_usd: float
    ) -> None:
        async with self.pool.acquire() as con:
            await con.execute(
                "INSERT INTO positions (symbol, amount, entry_price, cost_usd) "
                "VALUES ($1, $2, $3, $4)",
                symbol, amount, entry_price, cost_usd,
            )

    async def close_position(
        self, symbol: str, entry_price: float, exit_price: float,
        amount: float, pnl_usd: float, pnl_pct: float, reason: str,
    ) -> None:
        async with self.pool.acquire() as con:
            async with con.transaction():
                await con.execute("DELETE FROM positions WHERE symbol = $1", symbol)
                await con.execute(
                    "INSERT INTO trades (symbol, entry_price, exit_price, amount, pnl_usd, pnl_pct, reason) "
                    "VALUES ($1, $2, $3, $4, $5, $6, $7)",
                    symbol, entry_price, exit_price, amount, pnl_usd, pnl_pct, reason,
                )

    # --- Savdo tarixi va statistika ---
    async def recent_trades(self, limit: int = 10) -> list[dict]:
        async with self.pool.acquire() as con:
            rows = await con.fetch(
                "SELECT id, to_char(closed_at, 'YYYY-MM-DD HH24:MI:SS') AS closed_at, "
                "symbol, entry_price, exit_price, amount, pnl_usd, pnl_pct, reason "
                "FROM trades ORDER BY id DESC LIMIT $1",
                limit,
            )
            return [dict(r) for r in rows]

    async def stats(self) -> dict:
        async with self.pool.acquire() as con:
            row = await con.fetchrow(
                "SELECT COUNT(*) AS total, COALESCE(SUM(pnl_usd),0) AS pnl, "
                "COALESCE(SUM(CASE WHEN pnl_usd > 0 THEN 1 ELSE 0 END),0) AS wins, "
                "MAX(pnl_pct) AS best, MIN(pnl_pct) AS worst FROM trades"
            )
            total, pnl, wins = int(row["total"]), float(row["pnl"]), int(row["wins"])
            return {
                "total_trades": total,
                "total_pnl_usd": pnl,
                "wins": wins,
                "win_rate": (wins / total * 100) if total else 0.0,
                "best_pct": float(row["best"]) if row["best"] is not None else 0.0,
                "worst_pct": float(row["worst"]) if row["worst"] is not None else 0.0,
            }

    # --- Hisobot uchun davr bo'yicha so'rovlar ---
    async def trades_between(self, start, end) -> list[dict]:
        """Berilgan davrдаги yopilgan savdolar (start/end None bo'lsa — chegarasiz)."""
        async with self.pool.acquire() as con:
            rows = await con.fetch(
                "SELECT to_char(closed_at, 'YYYY-MM-DD HH24:MI') AS closed_at, "
                "symbol, entry_price, exit_price, pnl_usd, pnl_pct, reason "
                "FROM trades WHERE ($1::timestamptz IS NULL OR closed_at >= $1) "
                "AND ($2::timestamptz IS NULL OR closed_at <= $2) ORDER BY id",
                start, end,
            )
            return [dict(r) for r in rows]

    async def equity_between(self, start, end) -> list[dict]:
        async with self.pool.acquire() as con:
            rows = await con.fetch(
                "SELECT to_char(ts, 'YYYY-MM-DD HH24:MI') AS ts, equity "
                "FROM equity_snapshots WHERE ($1::timestamptz IS NULL OR ts >= $1) "
                "AND ($2::timestamptz IS NULL OR ts <= $2) ORDER BY id",
                start, end,
            )
            return [dict(r) for r in rows]

    # --- Bot kapitali (equity) kuzatuvi ---
    async def record_equity(self, equity: float) -> None:
        async with self.pool.acquire() as con:
            await con.execute("INSERT INTO equity_snapshots (equity) VALUES ($1)", equity)

    async def equity_overview(self) -> dict | None:
        async with self.pool.acquire() as con:
            row = await con.fetchrow(
                "SELECT COUNT(*) AS n, "
                "to_char(MIN(ts), 'YYYY-MM-DD') AS since, "
                "MAX(equity) AS peak, MIN(equity) AS low FROM equity_snapshots"
            )
            if not row or not row["n"]:
                return None
            return {
                "count": int(row["n"]),
                "since": row["since"],
                "peak": float(row["peak"]),
                "low": float(row["low"]),
            }

    # --- Foydalanuvchilar ---
    async def track_user(
        self, user_id: int, username: str | None, full_name: str | None = None
    ) -> bool:
        """Foydalanuvchini saqlaydi. YANGI bo'lsa True qaytaradi (xmax=0 hiylasi)."""
        async with self.pool.acquire() as con:
            row = await con.fetchrow(
                "INSERT INTO users (user_id, username, full_name) VALUES ($1, $2, $3) "
                "ON CONFLICT (user_id) DO UPDATE SET "
                "username = EXCLUDED.username, full_name = EXCLUDED.full_name "
                "RETURNING (xmax = 0) AS is_new",
                user_id, username or "", full_name or "",
            )
            return bool(row["is_new"])

    async def all_user_ids(self) -> list[int]:
        async with self.pool.acquire() as con:
            rows = await con.fetch("SELECT user_id FROM users WHERE is_blocked = 0")
            return [int(r["user_id"]) for r in rows]

    async def user_count(self) -> int:
        async with self.pool.acquire() as con:
            return int(await con.fetchval("SELECT COUNT(*) FROM users"))

    async def list_users(self, limit: int, offset: int) -> list[dict]:
        """Sahifalangan foydalanuvchilar — ko'rsatish nomi bilan (yangi avval)."""
        async with self.pool.acquire() as con:
            rows = await con.fetch(
                "SELECT user_id, username, is_blocked, "
                "COALESCE(NULLIF(full_name,''), NULLIF(username,''), 'ID ' || user_id::text) AS display "
                "FROM users ORDER BY first_seen DESC LIMIT $1 OFFSET $2",
                limit, offset,
            )
            return [dict(r) for r in rows]

    async def get_user(self, user_id: int) -> dict | None:
        async with self.pool.acquire() as con:
            row = await con.fetchrow(
                "SELECT user_id, username, full_name, is_blocked, "
                "to_char(first_seen, 'YYYY-MM-DD HH24:MI') AS first_seen "
                "FROM users WHERE user_id = $1",
                user_id,
            )
            return dict(row) if row else None

    async def set_blocked(self, user_id: int, blocked: bool) -> None:
        async with self.pool.acquire() as con:
            await con.execute(
                "UPDATE users SET is_blocked = $2 WHERE user_id = $1",
                user_id, 1 if blocked else 0,
            )

    # --- Premium ---
    async def grant_premium(
        self, user_id: int, username: str | None, days: int, source: str = "admin"
    ) -> None:
        async with self.pool.acquire() as con:
            await con.execute(
                "INSERT INTO premium_users (user_id, username, expires_at, source) "
                "VALUES ($1, $2, NOW() + ($3 * INTERVAL '1 day'), $4) "
                "ON CONFLICT (user_id) DO UPDATE SET "
                "expires_at = NOW() + ($3 * INTERVAL '1 day'), source = EXCLUDED.source",
                user_id, username or "", days, source,
            )

    async def revoke_premium(self, user_id: int) -> None:
        async with self.pool.acquire() as con:
            await con.execute("DELETE FROM premium_users WHERE user_id = $1", user_id)

    async def is_premium(self, user_id: int) -> bool:
        async with self.pool.acquire() as con:
            val = await con.fetchval(
                "SELECT 1 FROM premium_users WHERE user_id = $1 AND expires_at > NOW()",
                user_id,
            )
            return val is not None

    async def list_premium(self) -> list[dict]:
        async with self.pool.acquire() as con:
            rows = await con.fetch(
                "SELECT user_id, username, source, "
                "to_char(expires_at, 'YYYY-MM-DD HH24:MI:SS') AS expires_at "
                "FROM premium_users ORDER BY expires_at DESC"
            )
            return [dict(r) for r in rows]

    # --- AI config (CRUD) ---
    async def ai_create(
        self, name: str, model_name: str, api_token: str,
        input_per_mtok: float, output_per_mtok: float,
    ) -> None:
        async with self.pool.acquire() as con:
            await con.execute(
                "INSERT INTO ai_config (name, model_name, api_token, input_per_mtok, output_per_mtok) "
                "VALUES ($1, $2, $3, $4, $5)",
                name, model_name, api_token, input_per_mtok, output_per_mtok,
            )

    async def ai_list(self) -> list[dict]:
        async with self.pool.acquire() as con:
            rows = await con.fetch("SELECT * FROM ai_config ORDER BY id")
            return [dict(r) for r in rows]

    async def ai_get(self, config_id: int) -> dict | None:
        async with self.pool.acquire() as con:
            row = await con.fetchrow("SELECT * FROM ai_config WHERE id = $1", config_id)
            return dict(row) if row else None

    async def ai_update_field(self, config_id: int, field: str, value) -> None:
        allowed = {"name", "model_name", "api_token", "input_per_mtok", "output_per_mtok"}
        if field not in allowed:
            raise ValueError(f"Ruxsat etilmagan maydon: {field}")
        async with self.pool.acquire() as con:
            await con.execute(
                f"UPDATE ai_config SET {field} = $1 WHERE id = $2", value, config_id
            )

    async def ai_delete(self, config_id: int) -> None:
        async with self.pool.acquire() as con:
            await con.execute("DELETE FROM ai_config WHERE id = $1", config_id)

    async def ai_set_active(self, config_id: int) -> None:
        async with self.pool.acquire() as con:
            async with con.transaction():
                await con.execute("UPDATE ai_config SET is_active = 0")
                await con.execute("UPDATE ai_config SET is_active = 1 WHERE id = $1", config_id)

    async def ai_add_usage(self, config_id: int, tokens_in: int, tokens_out: int) -> None:
        """AI chaqirilganda token sarfini va xarajatni oshiradi."""
        async with self.pool.acquire() as con:
            row = await con.fetchrow(
                "SELECT input_per_mtok, output_per_mtok FROM ai_config WHERE id = $1",
                config_id,
            )
            if not row:
                return
            cost = tokens_in / 1e6 * row["input_per_mtok"] + tokens_out / 1e6 * row["output_per_mtok"]
            await con.execute(
                "UPDATE ai_config SET tokens_input = tokens_input + $1, "
                "tokens_output = tokens_output + $2, cost_usd = cost_usd + $3 WHERE id = $4",
                tokens_in, tokens_out, cost, config_id,
            )

    # --- Settings (kalit-qiymat) ---
    async def get_setting(self, key: str, default: str = "") -> str:
        async with self.pool.acquire() as con:
            val = await con.fetchval("SELECT value FROM settings WHERE key = $1", key)
            return val if val is not None else default

    async def set_setting(self, key: str, value: str) -> None:
        async with self.pool.acquire() as con:
            await con.execute(
                "INSERT INTO settings (key, value) VALUES ($1, $2) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                key, value,
            )

    # --- Demo hisob (har user uchun) ---
    async def demo_cash(self, user_id: int, start_balance: float) -> float:
        async with self.pool.acquire() as con:
            val = await con.fetchval(
                "SELECT cash FROM demo_accounts WHERE user_id = $1", user_id
            )
            if val is None:
                await con.execute(
                    "INSERT INTO demo_accounts (user_id, cash) VALUES ($1, $2) "
                    "ON CONFLICT DO NOTHING",
                    user_id, start_balance,
                )
                return start_balance
            return float(val)

    async def demo_set_cash(self, user_id: int, cash: float) -> None:
        async with self.pool.acquire() as con:
            await con.execute(
                "INSERT INTO demo_accounts (user_id, cash) VALUES ($1, $2) "
                "ON CONFLICT (user_id) DO UPDATE SET cash = EXCLUDED.cash",
                user_id, cash,
            )

    async def demo_open(
        self, user_id: int, symbol: str, amount: float, entry_price: float, cost_usd: float
    ) -> None:
        async with self.pool.acquire() as con:
            await con.execute(
                "INSERT INTO demo_positions (user_id, symbol, amount, entry_price, cost_usd) "
                "VALUES ($1, $2, $3, $4, $5)",
                user_id, symbol, amount, entry_price, cost_usd,
            )

    async def demo_positions(self, user_id: int) -> list[dict]:
        async with self.pool.acquire() as con:
            rows = await con.fetch(
                "SELECT * FROM demo_positions WHERE user_id = $1 ORDER BY id", user_id
            )
            return [dict(r) for r in rows]

    async def demo_position(self, user_id: int, pos_id: int) -> dict | None:
        async with self.pool.acquire() as con:
            row = await con.fetchrow(
                "SELECT * FROM demo_positions WHERE id = $1 AND user_id = $2",
                pos_id, user_id,
            )
            return dict(row) if row else None

    async def demo_close(
        self, user_id: int, pos: dict, exit_price: float, pnl_usd: float, pnl_pct: float
    ) -> None:
        async with self.pool.acquire() as con:
            async with con.transaction():
                await con.execute("DELETE FROM demo_positions WHERE id = $1", pos["id"])
                await con.execute(
                    "INSERT INTO demo_trades (user_id, symbol, entry_price, exit_price, "
                    "amount, pnl_usd, pnl_pct) VALUES ($1, $2, $3, $4, $5, $6, $7)",
                    user_id, pos["symbol"], pos["entry_price"], exit_price,
                    pos["amount"], pnl_usd, pnl_pct,
                )

    async def demo_history(self, user_id: int, limit: int = 10) -> list[dict]:
        async with self.pool.acquire() as con:
            rows = await con.fetch(
                "SELECT id, symbol, entry_price, exit_price, amount, pnl_usd, pnl_pct, "
                "to_char(closed_at, 'YYYY-MM-DD HH24:MI:SS') AS closed_at "
                "FROM demo_trades WHERE user_id = $1 ORDER BY id DESC LIMIT $2",
                user_id, limit,
            )
            return [dict(r) for r in rows]

    async def demo_stats(self, user_id: int) -> dict:
        async with self.pool.acquire() as con:
            row = await con.fetchrow(
                "SELECT COUNT(*) AS total, COALESCE(SUM(pnl_usd),0) AS pnl, "
                "COALESCE(SUM(CASE WHEN pnl_usd > 0 THEN 1 ELSE 0 END),0) AS wins "
                "FROM demo_trades WHERE user_id = $1",
                user_id,
            )
            total, pnl, wins = int(row["total"]), float(row["pnl"]), int(row["wins"])
            return {
                "total": total,
                "pnl_usd": pnl,
                "wins": wins,
                "win_rate": (wins / total * 100) if total else 0.0,
            }

    async def demo_leaderboard(self, limit: int = 10) -> list[dict]:
        """Eng yaxshi demo treyderlar — yopilgan savdolar P&L bo'yicha."""
        async with self.pool.acquire() as con:
            rows = await con.fetch(
                "SELECT dt.user_id, "
                "COALESCE(NULLIF(u.full_name,''), NULLIF(u.username,''), 'ID ' || dt.user_id::text) AS display, "
                "COUNT(*) AS trades, COALESCE(SUM(dt.pnl_usd),0) AS pnl, "
                "SUM(CASE WHEN dt.pnl_usd > 0 THEN 1 ELSE 0 END) AS wins "
                "FROM demo_trades dt LEFT JOIN users u ON u.user_id = dt.user_id "
                "GROUP BY dt.user_id, u.full_name, u.username "
                "ORDER BY pnl DESC LIMIT $1",
                limit,
            )
            return [dict(r) for r in rows]

    async def demo_reset(self, user_id: int, start_balance: float) -> None:
        async with self.pool.acquire() as con:
            async with con.transaction():
                await con.execute("DELETE FROM demo_positions WHERE user_id = $1", user_id)
                await con.execute("DELETE FROM demo_trades WHERE user_id = $1", user_id)
                await con.execute(
                    "INSERT INTO demo_accounts (user_id, cash) VALUES ($1, $2) "
                    "ON CONFLICT (user_id) DO UPDATE SET cash = EXCLUDED.cash",
                    user_id, start_balance,
                )
