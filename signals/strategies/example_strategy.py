"""Example momentum strategy.

Demonstrates how to implement :class:`SignalStrategy`. This strategy
looks at YES/NO token price imbalance as a simple momentum indicator.
"""

from __future__ import annotations

from core.models import Direction, Market, Signal, SignalStrength
from signals.base import SignalStrategy


class MomentumStrategy(SignalStrategy):
    """Price-imbalance momentum strategy.

    Generates a **BUY** signal when the YES token price is between
    a configurable range (indicating perceived undervaluation) and
    a **SELL** signal when the YES price suggests overvaluation.

    Parameters:
        buy_threshold_low:  Minimum YES price to consider buying (default 0.20).
        buy_threshold_high: Maximum YES price to consider buying (default 0.45).
        sell_threshold:     Minimum YES price to trigger a sell signal (default 0.80).
        min_liquidity:      Minimum market liquidity in USDC (default 5000).
    """

    name = "momentum"
    description = "Price-imbalance momentum strategy for BTC markets"
    version = "0.1.0"

    def __init__(
        self,
        *,
        buy_threshold_low: float = 0.20,
        buy_threshold_high: float = 0.45,
        sell_threshold: float = 0.80,
        min_liquidity: float = 5_000.0,
    ) -> None:
        super().__init__()
        self.buy_threshold_low = buy_threshold_low
        self.buy_threshold_high = buy_threshold_high
        self.sell_threshold = sell_threshold
        self.min_liquidity = min_liquidity

    def validate(self, market: Market) -> bool:
        """Extend base validation with a liquidity check."""
        if not super().validate(market):
            return False
        if market.liquidity < self.min_liquidity:
            self._logger.debug(
                "Market %s liquidity %.0f below minimum %.0f",
                market.condition_id, market.liquidity, self.min_liquidity,
            )
            return False
        return True

    def generate_signal(self, market: Market) -> Signal | None:
        """Evaluate YES token price for momentum signal."""
        # Find the YES token
        yes_token = next(
            (t for t in market.tokens if t.outcome.upper() in {"YES", "Y"}),
            None,
        )
        if yes_token is None:
            return None

        price = yes_token.price

        # ── BUY zone: undervalued YES token ─────────────────────────
        if self.buy_threshold_low <= price <= self.buy_threshold_high:
            confidence = self._calc_buy_confidence(price)
            strength = self._confidence_to_strength(confidence)

            return Signal(
                strategy_name=self.name,
                market_id=market.condition_id,
                token_id=yes_token.token_id,
                direction=Direction.BUY,
                confidence=confidence,
                strength=strength,
                reason=(
                    f"YES token at {price:.2f} within buy zone "
                    f"[{self.buy_threshold_low:.2f}, {self.buy_threshold_high:.2f}]. "
                    f"Liquidity: ${market.liquidity:,.0f}"
                ),
                metadata={
                    "yes_price": price,
                    "liquidity": market.liquidity,
                    "volume_24h": market.volume_24h,
                    "buy_zone": [self.buy_threshold_low, self.buy_threshold_high],
                },
            )

        # ── SELL zone: overvalued YES token ─────────────────────────
        if price >= self.sell_threshold:
            confidence = min(0.5 + (price - self.sell_threshold) * 2.5, 0.95)
            strength = self._confidence_to_strength(confidence)

            return Signal(
                strategy_name=self.name,
                market_id=market.condition_id,
                token_id=yes_token.token_id,
                direction=Direction.SELL,
                confidence=confidence,
                strength=strength,
                reason=(
                    f"YES token at {price:.2f} above sell threshold "
                    f"{self.sell_threshold:.2f}. Consider taking profit."
                ),
                metadata={
                    "yes_price": price,
                    "liquidity": market.liquidity,
                    "sell_threshold": self.sell_threshold,
                },
            )

        return None

    def _calc_buy_confidence(self, price: float) -> float:
        """Higher confidence closer to the lower end of the buy zone."""
        zone_width = self.buy_threshold_high - self.buy_threshold_low
        if zone_width == 0:
            return 0.5
        # Normalise within zone: lower price → higher confidence
        normalised = 1.0 - (price - self.buy_threshold_low) / zone_width
        return round(0.55 + normalised * 0.35, 3)  # range [0.55, 0.90]

    @staticmethod
    def _confidence_to_strength(confidence: float) -> SignalStrength:
        if confidence >= 0.75:
            return SignalStrength.STRONG
        if confidence >= 0.55:
            return SignalStrength.MODERATE
        return SignalStrength.WEAK
