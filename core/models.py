"""Pydantic data models shared across the toolkit."""

from __future__ import annotations

import enum
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field, computed_field


# ── Enums ───────────────────────────────────────────────────────────

class Direction(str, enum.Enum):
    """Trade / signal direction."""
    BUY = "BUY"
    SELL = "SELL"


class OrderStatus(str, enum.Enum):
    """Lifecycle states of an order."""
    PENDING = "PENDING"
    OPEN = "OPEN"
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"


class SignalStrength(str, enum.Enum):
    """Qualitative confidence buckets."""
    WEAK = "WEAK"
    MODERATE = "MODERATE"
    STRONG = "STRONG"


# ── Market ──────────────────────────────────────────────────────────

class TokenInfo(BaseModel):
    """Represents one outcome token inside a market."""
    token_id: str
    outcome: str
    price: float = Field(ge=0.0, le=1.0)
    winner: bool = False


class Market(BaseModel):
    """A Polymarket prediction-market event."""
    condition_id: str = Field(description="Unique market condition identifier.")
    question: str = Field(description="Human-readable market question.")
    description: str = Field(default="")
    market_slug: str = Field(default="")
    tokens: list[TokenInfo] = Field(default_factory=list)
    liquidity: float = Field(default=0.0, ge=0.0)
    volume: float = Field(default=0.0, ge=0.0)
    volume_24h: float = Field(default=0.0, ge=0.0)
    end_date: datetime | None = None
    active: bool = True
    closed: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    extra: dict[str, Any] = Field(default_factory=dict)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_expired(self) -> bool:
        """Check whether the market has passed its end date."""
        if self.end_date is None:
            return False
        return datetime.now(timezone.utc) >= self.end_date

    @computed_field  # type: ignore[prop-decorator]
    @property
    def best_bid(self) -> float:
        """Lowest YES token price (best entry for a buyer)."""
        yes_tokens = [t for t in self.tokens if t.outcome.upper() in {"YES", "Y"}]
        return min((t.price for t in yes_tokens), default=0.0)


# ── Order ───────────────────────────────────────────────────────────

class Order(BaseModel):
    """An order placed on Polymarket."""
    order_id: str = Field(default="")
    market_id: str
    token_id: str
    direction: Direction
    size: float = Field(gt=0.0, description="Amount in USDC.")
    price: float = Field(ge=0.0, le=1.0)
    status: OrderStatus = OrderStatus.PENDING
    filled_size: float = Field(default=0.0, ge=0.0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    slippage: float = Field(default=0.01, ge=0.0, le=0.5)
    error_message: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def remaining(self) -> float:
        """USDC value still unfilled."""
        return max(self.size - self.filled_size, 0.0)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_active(self) -> bool:
        return self.status in {OrderStatus.PENDING, OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED}


# ── Trade ───────────────────────────────────────────────────────────

class Trade(BaseModel):
    """A recorded fill / execution."""
    trade_id: str = Field(default="")
    order_id: str
    market_id: str
    token_id: str
    direction: Direction
    size: float = Field(gt=0.0)
    price: float = Field(ge=0.0, le=1.0)
    fee: float = Field(default=0.0, ge=0.0)
    executed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @computed_field  # type: ignore[prop-decorator]
    @property
    def notional(self) -> float:
        """Trade notional value in USDC."""
        return self.size * self.price


# ── Position ────────────────────────────────────────────────────────

class Position(BaseModel):
    """An open or closed position on a single market outcome."""
    market_id: str
    token_id: str
    direction: Direction
    size: float = Field(default=0.0, ge=0.0, description="Number of outcome tokens held.")
    avg_entry_price: float = Field(default=0.0, ge=0.0, le=1.0)
    current_price: float = Field(default=0.0, ge=0.0, le=1.0)
    realized_pnl: float = Field(default=0.0)
    opened_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    closed_at: datetime | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def unrealized_pnl(self) -> float:
        """Mark-to-market unrealized P&L in USDC."""
        if self.direction == Direction.BUY:
            return self.size * (self.current_price - self.avg_entry_price)
        return self.size * (self.avg_entry_price - self.current_price)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_pnl(self) -> float:
        return self.realized_pnl + self.unrealized_pnl

    @computed_field  # type: ignore[prop-decorator]
    @property
    def market_value(self) -> float:
        """Current USDC value of the position."""
        return self.size * self.current_price

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_open(self) -> bool:
        return self.size > 0.0 and self.closed_at is None


# ── Signal ──────────────────────────────────────────────────────────

class Signal(BaseModel):
    """A trading signal produced by a strategy."""
    strategy_name: str
    market_id: str
    token_id: str = Field(default="")
    direction: Direction
    confidence: float = Field(ge=0.0, le=1.0, description="0 = no confidence, 1 = certain.")
    strength: SignalStrength = SignalStrength.MODERATE
    reason: str = Field(default="", description="Human-readable rationale.")
    metadata: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_actionable(self) -> bool:
        """Signal is actionable when confidence exceeds 0.5."""
        return self.confidence > 0.5


# ── Portfolio snapshot ──────────────────────────────────────────────

class PortfolioSnapshot(BaseModel):
    """Point-in-time portfolio summary."""
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    balance: float = Field(default=0.0, description="Available USDC balance.")
    total_exposure: float = Field(default=0.0)
    open_positions: int = Field(default=0)
    total_realized_pnl: float = Field(default=0.0)
    total_unrealized_pnl: float = Field(default=0.0)
    win_count: int = Field(default=0)
    loss_count: int = Field(default=0)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_pnl(self) -> float:
        return self.total_realized_pnl + self.total_unrealized_pnl

    @computed_field  # type: ignore[prop-decorator]
    @property
    def win_rate(self) -> float:
        total = self.win_count + self.loss_count
        return (self.win_count / total * 100.0) if total > 0 else 0.0

    @computed_field  # type: ignore[prop-decorator]
    @property
    def roi(self) -> float:
        """Return on investment percentage."""
        if self.balance + self.total_exposure == 0:
            return 0.0
        return self.total_pnl / (self.balance + self.total_exposure) * 100.0
