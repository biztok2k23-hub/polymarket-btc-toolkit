"""Order execution engine with position sizing and risk management.

Handles the full lifecycle of translating signals into orders, applying
risk limits, and tracking execution state.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from core.client import PolymarketClient
from core.config import settings
from core.models import Direction, Order, OrderStatus, Position, Signal, Trade
from data.pipeline import DataPipeline

logger = logging.getLogger(__name__)


@dataclass
class RiskLimits:
    """Risk management parameters."""

    max_position_size: float = 100.0
    max_total_exposure: float = 500.0
    max_positions: int = 10
    min_confidence: float = 0.55
    max_slippage: float = 0.05
    cooldown_seconds: int = 60

    @classmethod
    def from_settings(cls) -> RiskLimits:
        return cls(
            max_position_size=settings.max_position_size,
            max_total_exposure=settings.max_total_exposure,
            max_slippage=settings.default_slippage,
        )


class OrderManager:
    """Manages order creation, execution, and risk enforcement.

    Usage::

        manager = OrderManager()
        order = manager.execute_signal(signal)
        if order and order.status == OrderStatus.OPEN:
            print(f"Order placed: {order.order_id}")
    """

    def __init__(
        self,
        client: PolymarketClient | None = None,
        pipeline: DataPipeline | None = None,
        risk_limits: RiskLimits | None = None,
    ) -> None:
        self._client = client or PolymarketClient()
        self._pipeline = pipeline or DataPipeline()
        self._limits = risk_limits or RiskLimits.from_settings()
        self._active_orders: dict[str, Order] = {}
        self._last_order_time: datetime | None = None
        logger.info("OrderManager initialised with limits: %s", self._limits)

    @property
    def active_orders(self) -> dict[str, Order]:
        """Currently active (open/pending) orders."""
        return {k: v for k, v in self._active_orders.items() if v.is_active}

    # ── Signal → Order ──────────────────────────────────────────────

    def execute_signal(self, signal: Signal) -> Order | None:
        """Convert a signal into a live order with risk checks.

        Args:
            signal: The trading signal to execute.

        Returns:
            The resulting :class:`Order`, or ``None`` if risk checks fail.
        """
        # ── Pre-flight risk checks ──────────────────────────────────
        if not signal.is_actionable:
            logger.info("Signal not actionable (confidence=%.2f)", signal.confidence)
            return None

        if signal.confidence < self._limits.min_confidence:
            logger.info(
                "Signal confidence %.2f below minimum %.2f",
                signal.confidence, self._limits.min_confidence,
            )
            return None

        if not self._check_cooldown():
            logger.info("Order cooldown active, skipping")
            return None

        if not self._check_exposure():
            logger.warning("Max total exposure reached, skipping")
            return None

        if len(self.active_orders) >= self._limits.max_positions:
            logger.warning("Max positions (%d) reached", self._limits.max_positions)
            return None

        # ── Position sizing ─────────────────────────────────────────
        size = self._calculate_position_size(signal)
        if size <= 0:
            logger.info("Calculated position size is zero")
            return None

        # ── Determine price ─────────────────────────────────────────
        price = self._determine_price(signal)

        # ── Place order ─────────────────────────────────────────────
        logger.info(
            "Executing signal: %s %s size=%.2f price=%.4f market=%s",
            signal.direction.value, signal.strength.value,
            size, price, signal.market_id,
        )

        order = self._client.place_order(
            token_id=signal.token_id,
            direction=signal.direction,
            size=size,
            price=price,
            slippage=self._limits.max_slippage,
        )
        order.market_id = signal.market_id

        # ── Record ──────────────────────────────────────────────────
        if order.status != OrderStatus.FAILED:
            self._active_orders[order.order_id] = order
            self._last_order_time = datetime.now(timezone.utc)

            # Store signal in pipeline
            self._pipeline.insert_signal(signal)

            logger.info("Order %s placed successfully", order.order_id)
        else:
            logger.error("Order failed: %s", order.error_message)

        return order

    def cancel_order(self, order_id: str) -> bool:
        """Cancel an active order.

        Args:
            order_id: The order to cancel.

        Returns:
            True if cancellation was successful.
        """
        if order_id not in self._active_orders:
            logger.warning("Order %s not found in active orders", order_id)
            return False

        success = self._client.cancel_order(order_id)
        if success:
            self._active_orders[order_id].status = OrderStatus.CANCELLED
            logger.info("Order %s cancelled", order_id)
        return success

    def cancel_all(self) -> int:
        """Cancel all active orders. Returns count of cancelled orders."""
        cancelled = 0
        for order_id in list(self.active_orders.keys()):
            if self.cancel_order(order_id):
                cancelled += 1
        logger.info("Cancelled %d orders", cancelled)
        return cancelled

    # ── Position sizing ─────────────────────────────────────────────

    def _calculate_position_size(self, signal: Signal) -> float:
        """Size a position based on confidence and available balance.

        Uses a confidence-weighted Kelly-inspired formula capped by
        the maximum position size.
        """
        balance = self._client.get_balance()
        if balance <= 0:
            return 0.0

        # Confidence-weighted fraction (more confident → bigger position)
        fraction = signal.confidence * 0.25  # max 25% of balance per trade
        raw_size = balance * fraction

        # Apply caps
        size = min(raw_size, self._limits.max_position_size)

        # Ensure we don't exceed total exposure
        current_exposure = self._get_current_exposure()
        remaining = self._limits.max_total_exposure - current_exposure
        size = min(size, max(remaining, 0.0))

        return round(size, 2)

    def _determine_price(self, signal: Signal) -> float:
        """Determine the limit price for the order."""
        # Use market data from signal metadata if available
        yes_price = signal.metadata.get("yes_price", 0.5)

        if signal.direction == Direction.BUY:
            # Place limit slightly below market for better fill
            return round(max(yes_price - 0.01, 0.01), 4)
        else:
            # Place limit slightly above market
            return round(min(yes_price + 0.01, 0.99), 4)

    # ── Risk checks ─────────────────────────────────────────────────

    def _check_cooldown(self) -> bool:
        """Enforce minimum time between orders."""
        if self._last_order_time is None:
            return True
        elapsed = (datetime.now(timezone.utc) - self._last_order_time).total_seconds()
        return elapsed >= self._limits.cooldown_seconds

    def _check_exposure(self) -> bool:
        """Verify total exposure is within limits."""
        return self._get_current_exposure() < self._limits.max_total_exposure

    def _get_current_exposure(self) -> float:
        """Calculate current total exposure from active orders and positions."""
        order_exposure = sum(
            o.remaining for o in self._active_orders.values() if o.is_active
        )
        position_exposure = sum(
            p.market_value for p in self._client.get_positions()
        )
        return order_exposure + position_exposure

    # ── Status ──────────────────────────────────────────────────────

    def get_status(self) -> dict[str, object]:
        """Return a summary of the order manager state."""
        return {
            "active_orders": len(self.active_orders),
            "total_orders_tracked": len(self._active_orders),
            "current_exposure": self._get_current_exposure(),
            "max_exposure": self._limits.max_total_exposure,
            "last_order_time": (
                self._last_order_time.isoformat() if self._last_order_time else None
            ),
        }
