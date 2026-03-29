"""Data collection and storage pipeline backed by SQLite.

Provides persistent storage for markets, trades, signals, and snapshots
with efficient querying for analytics and backtesting.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator

from core.config import settings
from core.models import (
    Direction,
    Market,
    Order,
    OrderStatus,
    PortfolioSnapshot,
    Signal,
    SignalStrength,
    TokenInfo,
    Trade,
)

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS markets (
    condition_id TEXT PRIMARY KEY,
    question     TEXT NOT NULL,
    description  TEXT DEFAULT '',
    market_slug  TEXT DEFAULT '',
    tokens_json  TEXT DEFAULT '[]',
    liquidity    REAL DEFAULT 0,
    volume       REAL DEFAULT 0,
    volume_24h   REAL DEFAULT 0,
    active       INTEGER DEFAULT 1,
    closed       INTEGER DEFAULT 0,
    end_date     TEXT,
    updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trades (
    trade_id    TEXT PRIMARY KEY,
    order_id    TEXT NOT NULL,
    market_id   TEXT NOT NULL,
    token_id    TEXT NOT NULL,
    direction   TEXT NOT NULL,
    size        REAL NOT NULL,
    price       REAL NOT NULL,
    fee         REAL DEFAULT 0,
    executed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS signals (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_name  TEXT NOT NULL,
    market_id      TEXT NOT NULL,
    token_id       TEXT DEFAULT '',
    direction      TEXT NOT NULL,
    confidence     REAL NOT NULL,
    strength       TEXT DEFAULT 'MODERATE',
    reason         TEXT DEFAULT '',
    metadata_json  TEXT DEFAULT '{}',
    timestamp      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp             TEXT NOT NULL,
    balance               REAL DEFAULT 0,
    total_exposure        REAL DEFAULT 0,
    open_positions        INTEGER DEFAULT 0,
    total_realized_pnl    REAL DEFAULT 0,
    total_unrealized_pnl  REAL DEFAULT 0,
    win_count             INTEGER DEFAULT 0,
    loss_count            INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_trades_market ON trades(market_id);
CREATE INDEX IF NOT EXISTS idx_signals_market ON signals(market_id);
CREATE INDEX IF NOT EXISTS idx_signals_ts ON signals(timestamp);
"""


class DataPipeline:
    """SQLite-backed data pipeline for market, trade, and signal storage.

    Usage::

        pipeline = DataPipeline()
        pipeline.upsert_markets(markets)
        recent = pipeline.get_recent_signals(limit=20)
    """

    def __init__(self, db_path: str | None = None) -> None:
        self._db_path = db_path or settings.database_path
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        logger.info("DataPipeline initialised (db=%s)", self._db_path)

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        """Context-managed SQLite connection with WAL mode."""
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        """Create tables and indexes if they don't exist."""
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
        logger.debug("Database schema initialised")

    # ── Markets ─────────────────────────────────────────────────────

    def upsert_markets(self, markets: list[Market]) -> int:
        """Insert or update market records. Returns count of upserted rows."""
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            for market in markets:
                tokens_json = json.dumps([t.model_dump() for t in market.tokens])
                conn.execute(
                    """
                    INSERT INTO markets
                        (condition_id, question, description, market_slug,
                         tokens_json, liquidity, volume, volume_24h,
                         active, closed, end_date, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(condition_id) DO UPDATE SET
                        question=excluded.question,
                        tokens_json=excluded.tokens_json,
                        liquidity=excluded.liquidity,
                        volume=excluded.volume,
                        volume_24h=excluded.volume_24h,
                        active=excluded.active,
                        closed=excluded.closed,
                        updated_at=excluded.updated_at
                    """,
                    (
                        market.condition_id, market.question, market.description,
                        market.market_slug, tokens_json, market.liquidity,
                        market.volume, market.volume_24h, int(market.active),
                        int(market.closed),
                        market.end_date.isoformat() if market.end_date else None,
                        now,
                    ),
                )
        logger.info("Upserted %d markets", len(markets))
        return len(markets)

    def get_markets(self, *, active_only: bool = True) -> list[Market]:
        """Retrieve stored markets."""
        with self._connect() as conn:
            query = "SELECT * FROM markets"
            if active_only:
                query += " WHERE active = 1"
            query += " ORDER BY liquidity DESC"
            rows = conn.execute(query).fetchall()

        markets: list[Market] = []
        for row in rows:
            tokens = [
                TokenInfo(**t) for t in json.loads(row["tokens_json"])
            ]
            markets.append(
                Market(
                    condition_id=row["condition_id"],
                    question=row["question"],
                    description=row["description"],
                    market_slug=row["market_slug"],
                    tokens=tokens,
                    liquidity=row["liquidity"],
                    volume=row["volume"],
                    volume_24h=row["volume_24h"],
                    active=bool(row["active"]),
                    closed=bool(row["closed"]),
                )
            )
        return markets

    # ── Trades ──────────────────────────────────────────────────────

    def insert_trade(self, trade: Trade) -> None:
        """Record an executed trade."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO trades
                    (trade_id, order_id, market_id, token_id,
                     direction, size, price, fee, executed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trade.trade_id, trade.order_id, trade.market_id,
                    trade.token_id, trade.direction.value, trade.size,
                    trade.price, trade.fee, trade.executed_at.isoformat(),
                ),
            )
        logger.debug("Recorded trade %s", trade.trade_id)

    def get_trades(self, *, market_id: str | None = None, limit: int = 100) -> list[Trade]:
        """Retrieve trade history."""
        with self._connect() as conn:
            if market_id:
                rows = conn.execute(
                    "SELECT * FROM trades WHERE market_id = ? ORDER BY executed_at DESC LIMIT ?",
                    (market_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM trades ORDER BY executed_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()

        return [
            Trade(
                trade_id=r["trade_id"],
                order_id=r["order_id"],
                market_id=r["market_id"],
                token_id=r["token_id"],
                direction=Direction(r["direction"]),
                size=r["size"],
                price=r["price"],
                fee=r["fee"],
                executed_at=datetime.fromisoformat(r["executed_at"]),
            )
            for r in rows
        ]

    # ── Signals ─────────────────────────────────────────────────────

    def insert_signal(self, signal: Signal) -> None:
        """Store a generated signal."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO signals
                    (strategy_name, market_id, token_id, direction,
                     confidence, strength, reason, metadata_json, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    signal.strategy_name, signal.market_id, signal.token_id,
                    signal.direction.value, signal.confidence,
                    signal.strength.value, signal.reason,
                    json.dumps(signal.metadata),
                    signal.timestamp.isoformat(),
                ),
            )
        logger.debug("Stored signal for market %s", signal.market_id)

    def get_recent_signals(self, *, limit: int = 50) -> list[Signal]:
        """Retrieve the most recent signals."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM signals ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()

        return [
            Signal(
                strategy_name=r["strategy_name"],
                market_id=r["market_id"],
                token_id=r["token_id"],
                direction=Direction(r["direction"]),
                confidence=r["confidence"],
                strength=SignalStrength(r["strength"]),
                reason=r["reason"],
                metadata=json.loads(r["metadata_json"]),
                timestamp=datetime.fromisoformat(r["timestamp"]),
            )
            for r in rows
        ]

    # ── Snapshots ───────────────────────────────────────────────────

    def save_snapshot(self, snapshot: PortfolioSnapshot) -> None:
        """Persist a portfolio snapshot."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO snapshots
                    (timestamp, balance, total_exposure, open_positions,
                     total_realized_pnl, total_unrealized_pnl, win_count, loss_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot.timestamp.isoformat(), snapshot.balance,
                    snapshot.total_exposure, snapshot.open_positions,
                    snapshot.total_realized_pnl, snapshot.total_unrealized_pnl,
                    snapshot.win_count, snapshot.loss_count,
                ),
            )
        logger.debug("Saved portfolio snapshot")

    def get_snapshots(self, *, limit: int = 100) -> list[PortfolioSnapshot]:
        """Retrieve portfolio snapshots for analytics."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM snapshots ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()

        return [
            PortfolioSnapshot(
                timestamp=datetime.fromisoformat(r["timestamp"]),
                balance=r["balance"],
                total_exposure=r["total_exposure"],
                open_positions=r["open_positions"],
                total_realized_pnl=r["total_realized_pnl"],
                total_unrealized_pnl=r["total_unrealized_pnl"],
                win_count=r["win_count"],
                loss_count=r["loss_count"],
            )
            for r in rows
        ]

    # ── Stats ───────────────────────────────────────────────────────

    def get_stats(self) -> dict[str, Any]:
        """Return quick summary stats."""
        with self._connect() as conn:
            market_count = conn.execute("SELECT COUNT(*) FROM markets").fetchone()[0]
            trade_count = conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
            signal_count = conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]

        return {
            "markets_stored": market_count,
            "trades_recorded": trade_count,
            "signals_generated": signal_count,
        }
