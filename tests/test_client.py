"""Unit tests for core models and client helpers."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from core.models import (
    Direction,
    Market,
    Order,
    OrderStatus,
    PortfolioSnapshot,
    Position,
    Signal,
    SignalStrength,
    TokenInfo,
    Trade,
)


# ── TokenInfo tests ─────────────────────────────────────────────────


class TestTokenInfo:
    def test_create_token(self) -> None:
        token = TokenInfo(token_id="tok_123", outcome="YES", price=0.65)
        assert token.token_id == "tok_123"
        assert token.outcome == "YES"
        assert token.price == 0.65
        assert token.winner is False

    def test_price_bounds(self) -> None:
        token = TokenInfo(token_id="tok", outcome="NO", price=0.0)
        assert token.price == 0.0
        token = TokenInfo(token_id="tok", outcome="NO", price=1.0)
        assert token.price == 1.0

    def test_invalid_price_raises(self) -> None:
        with pytest.raises(ValueError):
            TokenInfo(token_id="tok", outcome="YES", price=1.5)
        with pytest.raises(ValueError):
            TokenInfo(token_id="tok", outcome="YES", price=-0.1)


# ── Market tests ────────────────────────────────────────────────────


class TestMarket:
    def _make_market(self, **kwargs) -> Market:
        defaults = {
            "condition_id": "cond_abc",
            "question": "Will BTC reach $100k?",
            "tokens": [
                TokenInfo(token_id="t1", outcome="YES", price=0.42),
                TokenInfo(token_id="t2", outcome="NO", price=0.58),
            ],
            "liquidity": 50_000.0,
            "volume": 120_000.0,
        }
        defaults.update(kwargs)
        return Market(**defaults)

    def test_market_creation(self) -> None:
        m = self._make_market()
        assert m.condition_id == "cond_abc"
        assert m.question == "Will BTC reach $100k?"
        assert len(m.tokens) == 2
        assert m.active is True

    def test_is_expired_no_end_date(self) -> None:
        m = self._make_market()
        assert m.is_expired is False

    def test_is_expired_future(self) -> None:
        from datetime import timedelta
        future = datetime.now(timezone.utc) + timedelta(days=30)
        m = self._make_market(end_date=future)
        assert m.is_expired is False

    def test_is_expired_past(self) -> None:
        from datetime import timedelta
        past = datetime.now(timezone.utc) - timedelta(days=1)
        m = self._make_market(end_date=past)
        assert m.is_expired is True

    def test_best_bid(self) -> None:
        m = self._make_market()
        assert m.best_bid == 0.42

    def test_best_bid_no_yes_tokens(self) -> None:
        m = self._make_market(tokens=[
            TokenInfo(token_id="t1", outcome="NO", price=0.6),
        ])
        assert m.best_bid == 0.0


# ── Order tests ─────────────────────────────────────────────────────


class TestOrder:
    def test_order_defaults(self) -> None:
        order = Order(
            market_id="m1",
            token_id="t1",
            direction=Direction.BUY,
            size=50.0,
            price=0.45,
        )
        assert order.status == OrderStatus.PENDING
        assert order.filled_size == 0.0
        assert order.remaining == 50.0
        assert order.is_active is True

    def test_order_filled(self) -> None:
        order = Order(
            market_id="m1",
            token_id="t1",
            direction=Direction.BUY,
            size=50.0,
            price=0.45,
            status=OrderStatus.FILLED,
            filled_size=50.0,
        )
        assert order.remaining == 0.0
        assert order.is_active is False

    def test_order_cancelled_not_active(self) -> None:
        order = Order(
            market_id="m1",
            token_id="t1",
            direction=Direction.SELL,
            size=25.0,
            price=0.80,
            status=OrderStatus.CANCELLED,
        )
        assert order.is_active is False


# ── Trade tests ─────────────────────────────────────────────────────


class TestTrade:
    def test_notional(self) -> None:
        trade = Trade(
            trade_id="tr_1",
            order_id="ord_1",
            market_id="m1",
            token_id="t1",
            direction=Direction.BUY,
            size=100.0,
            price=0.40,
        )
        assert trade.notional == pytest.approx(40.0)


# ── Position tests ──────────────────────────────────────────────────


class TestPosition:
    def test_unrealized_pnl_buy(self) -> None:
        pos = Position(
            market_id="m1",
            token_id="t1",
            direction=Direction.BUY,
            size=100.0,
            avg_entry_price=0.40,
            current_price=0.55,
        )
        assert pos.unrealized_pnl == pytest.approx(15.0)

    def test_unrealized_pnl_sell(self) -> None:
        pos = Position(
            market_id="m1",
            token_id="t1",
            direction=Direction.SELL,
            size=100.0,
            avg_entry_price=0.60,
            current_price=0.45,
        )
        assert pos.unrealized_pnl == pytest.approx(15.0)

    def test_market_value(self) -> None:
        pos = Position(
            market_id="m1",
            token_id="t1",
            direction=Direction.BUY,
            size=200.0,
            current_price=0.50,
        )
        assert pos.market_value == pytest.approx(100.0)

    def test_is_open(self) -> None:
        pos = Position(
            market_id="m1",
            token_id="t1",
            direction=Direction.BUY,
            size=10.0,
        )
        assert pos.is_open is True

    def test_is_closed(self) -> None:
        pos = Position(
            market_id="m1",
            token_id="t1",
            direction=Direction.BUY,
            size=0.0,
        )
        assert pos.is_open is False


# ── Signal tests ────────────────────────────────────────────────────


class TestSignal:
    def test_actionable(self) -> None:
        sig = Signal(
            strategy_name="test",
            market_id="m1",
            direction=Direction.BUY,
            confidence=0.75,
        )
        assert sig.is_actionable is True

    def test_not_actionable(self) -> None:
        sig = Signal(
            strategy_name="test",
            market_id="m1",
            direction=Direction.BUY,
            confidence=0.30,
        )
        assert sig.is_actionable is False

    def test_boundary_actionable(self) -> None:
        sig = Signal(
            strategy_name="test",
            market_id="m1",
            direction=Direction.SELL,
            confidence=0.50,
        )
        assert sig.is_actionable is False  # must be > 0.5


# ── PortfolioSnapshot tests ─────────────────────────────────────────


class TestPortfolioSnapshot:
    def test_win_rate(self) -> None:
        snap = PortfolioSnapshot(win_count=7, loss_count=3)
        assert snap.win_rate == pytest.approx(70.0)

    def test_win_rate_no_trades(self) -> None:
        snap = PortfolioSnapshot()
        assert snap.win_rate == 0.0

    def test_total_pnl(self) -> None:
        snap = PortfolioSnapshot(
            total_realized_pnl=50.0,
            total_unrealized_pnl=-20.0,
        )
        assert snap.total_pnl == pytest.approx(30.0)

    def test_roi(self) -> None:
        snap = PortfolioSnapshot(
            balance=900.0,
            total_exposure=100.0,
            total_realized_pnl=80.0,
            total_unrealized_pnl=20.0,
        )
        assert snap.roi == pytest.approx(10.0)  # 100 / 1000 * 100


# ── Strategy tests ──────────────────────────────────────────────────


class TestMomentumStrategy:
    def test_buy_signal(self) -> None:
        from signals.strategies.example_strategy import MomentumStrategy

        strategy = MomentumStrategy(min_liquidity=0)
        market = Market(
            condition_id="m1",
            question="BTC above 100k?",
            tokens=[
                TokenInfo(token_id="t1", outcome="YES", price=0.35),
                TokenInfo(token_id="t2", outcome="NO", price=0.65),
            ],
            liquidity=10_000.0,
            volume=5_000.0,
        )
        signal = strategy.process(market)
        assert signal is not None
        assert signal.direction == Direction.BUY
        assert signal.confidence > 0.5

    def test_sell_signal(self) -> None:
        from signals.strategies.example_strategy import MomentumStrategy

        strategy = MomentumStrategy(min_liquidity=0)
        market = Market(
            condition_id="m2",
            question="BTC above 100k?",
            tokens=[
                TokenInfo(token_id="t1", outcome="YES", price=0.90),
                TokenInfo(token_id="t2", outcome="NO", price=0.10),
            ],
            liquidity=10_000.0,
            volume=5_000.0,
        )
        signal = strategy.process(market)
        assert signal is not None
        assert signal.direction == Direction.SELL

    def test_no_signal_in_dead_zone(self) -> None:
        from signals.strategies.example_strategy import MomentumStrategy

        strategy = MomentumStrategy(min_liquidity=0)
        market = Market(
            condition_id="m3",
            question="BTC above 100k?",
            tokens=[
                TokenInfo(token_id="t1", outcome="YES", price=0.60),
                TokenInfo(token_id="t2", outcome="NO", price=0.40),
            ],
            liquidity=10_000.0,
            volume=5_000.0,
        )
        signal = strategy.process(market)
        assert signal is None

    def test_low_liquidity_skipped(self) -> None:
        from signals.strategies.example_strategy import MomentumStrategy

        strategy = MomentumStrategy(min_liquidity=50_000)
        market = Market(
            condition_id="m4",
            question="BTC above 100k?",
            tokens=[
                TokenInfo(token_id="t1", outcome="YES", price=0.35),
            ],
            liquidity=1_000.0,
            volume=500.0,
        )
        signal = strategy.process(market)
        assert signal is None
