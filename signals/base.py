"""Abstract base class for trading signal strategies.

Every strategy must subclass :class:`SignalStrategy` and implement
:meth:`generate_signal` plus :meth:`validate`.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone

from core.models import Market, Signal

logger = logging.getLogger(__name__)


class SignalStrategy(ABC):
    """Base class all signal strategies must inherit from.

    Subclasses implement concrete logic in :meth:`generate_signal` and
    optionally override :meth:`validate` for pre-flight checks.

    Usage::

        class MyStrategy(SignalStrategy):
            name = "my_strategy"

            def generate_signal(self, market: Market) -> Signal | None:
                ...
    """

    name: str = "base"
    description: str = ""
    version: str = "0.1.0"

    def __init__(self) -> None:
        self._logger = logging.getLogger(f"{__name__}.{self.name}")

    # ── Public interface ────────────────────────────────────────────

    @abstractmethod
    def generate_signal(self, market: Market) -> Signal | None:
        """Analyse *market* and return a Signal or None if no edge found.

        Args:
            market: The market to evaluate.

        Returns:
            A :class:`Signal` if the strategy detects an opportunity,
            otherwise ``None``.
        """

    def validate(self, market: Market) -> bool:
        """Pre-flight validation before signal generation.

        Override to add strategy-specific checks (e.g. minimum liquidity).
        Returns ``True`` if the market is valid for this strategy.
        """
        if not market.active:
            self._logger.debug("Skipping inactive market %s", market.condition_id)
            return False
        if market.is_expired:
            self._logger.debug("Skipping expired market %s", market.condition_id)
            return False
        if not market.tokens:
            self._logger.debug("Skipping market %s with no tokens", market.condition_id)
            return False
        return True

    def process(self, market: Market) -> Signal | None:
        """Validate then generate a signal for the given market.

        This is the main entry point strategies should be called through.

        Args:
            market: The market to process.

        Returns:
            A :class:`Signal` or ``None``.
        """
        if not self.validate(market):
            return None

        try:
            signal = self.generate_signal(market)
            if signal is not None:
                self._logger.info(
                    "Signal generated: %s %s confidence=%.2f for market %s",
                    signal.direction.value,
                    signal.strength.value,
                    signal.confidence,
                    market.condition_id,
                )
            return signal
        except Exception as exc:
            self._logger.exception(
                "Error generating signal for market %s: %s",
                market.condition_id, exc,
            )
            return None

    def process_batch(self, markets: list[Market]) -> list[Signal]:
        """Generate signals for a list of markets.

        Args:
            markets: Markets to evaluate.

        Returns:
            List of non-None signals.
        """
        signals: list[Signal] = []
        for market in markets:
            signal = self.process(market)
            if signal is not None:
                signals.append(signal)

        self._logger.info(
            "Batch processed: %d / %d markets produced signals",
            len(signals), len(markets),
        )
        return signals

    # ── Representation ──────────────────────────────────────────────

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} name={self.name!r} v{self.version}>"
