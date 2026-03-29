"""Portfolio tracker — positions, P&L, and performance analytics.

Aggregates live positions from Polymarket with historical trade data
to produce comprehensive portfolio metrics.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from core.client import PolymarketClient
from core.config import settings
from core.models import Direction, PortfolioSnapshot, Position, Trade
from data.pipeline import DataPipeline

logger = logging.getLogger(__name__)
console = Console()


class PortfolioTracker:
    """Track positions, calculate P&L, and generate performance reports.

    Usage::

        tracker = PortfolioTracker()
        snapshot = tracker.snapshot()
        tracker.display()
    """

    def __init__(
        self,
        client: PolymarketClient | None = None,
        pipeline: DataPipeline | None = None,
    ) -> None:
        self._client = client or PolymarketClient()
        self._pipeline = pipeline or DataPipeline()
        logger.info("PortfolioTracker initialised")

    # ── Core data ───────────────────────────────────────────────────

    def get_positions(self) -> list[Position]:
        """Fetch current open positions from Polymarket."""
        return self._client.get_positions()

    def get_balance(self) -> float:
        """Fetch available USDC balance."""
        return self._client.get_balance()

    def get_trades(self, *, limit: int = 100) -> list[Trade]:
        """Retrieve historical trades from the data pipeline."""
        return self._pipeline.get_trades(limit=limit)

    # ── Snapshot ────────────────────────────────────────────────────

    def snapshot(self, *, persist: bool = True) -> PortfolioSnapshot:
        """Generate a point-in-time portfolio snapshot.

        Args:
            persist: If True, save the snapshot to the database.

        Returns:
            A :class:`PortfolioSnapshot` with current metrics.
        """
        positions = self.get_positions()
        balance = self.get_balance()
        trades = self.get_trades()

        total_exposure = sum(p.market_value for p in positions)
        total_unrealized = sum(p.unrealized_pnl for p in positions)
        total_realized = sum(p.realized_pnl for p in positions)

        # Win/loss tracking from closed trades
        win_count, loss_count = self._count_wins_losses(trades)

        snap = PortfolioSnapshot(
            timestamp=datetime.now(timezone.utc),
            balance=balance,
            total_exposure=total_exposure,
            open_positions=len([p for p in positions if p.is_open]),
            total_realized_pnl=total_realized,
            total_unrealized_pnl=total_unrealized,
            win_count=win_count,
            loss_count=loss_count,
        )

        if persist:
            self._pipeline.save_snapshot(snap)
            logger.debug("Snapshot persisted")

        return snap

    # ── Analytics ────────────────────────────────────────────────────

    def get_performance_stats(self) -> dict[str, float]:
        """Calculate comprehensive performance metrics."""
        snap = self.snapshot(persist=False)
        trades = self.get_trades()

        total_volume = sum(t.size * t.price for t in trades)
        total_fees = sum(t.fee for t in trades)
        avg_trade_size = (total_volume / len(trades)) if trades else 0.0

        return {
            "balance": snap.balance,
            "total_exposure": snap.total_exposure,
            "open_positions": snap.open_positions,
            "total_pnl": snap.total_pnl,
            "realized_pnl": snap.total_realized_pnl,
            "unrealized_pnl": snap.total_unrealized_pnl,
            "win_rate": snap.win_rate,
            "roi": snap.roi,
            "total_trades": len(trades),
            "total_volume": total_volume,
            "total_fees": total_fees,
            "avg_trade_size": avg_trade_size,
            "wins": snap.win_count,
            "losses": snap.loss_count,
        }

    # ── Display ─────────────────────────────────────────────────────

    def display(self) -> None:
        """Pretty-print portfolio overview to the terminal."""
        snap = self.snapshot(persist=False)
        positions = self.get_positions()

        # ── Summary panel ───────────────────────────────────────────
        pnl_color = "green" if snap.total_pnl >= 0 else "red"
        summary_lines = [
            f"💰 Balance:        ${snap.balance:,.2f} USDC",
            f"📊 Exposure:       ${snap.total_exposure:,.2f} USDC",
            f"📈 Open Positions: {snap.open_positions}",
            f"✅ Wins / ❌ Losses: {snap.win_count} / {snap.loss_count}",
            f"🎯 Win Rate:       {snap.win_rate:.1f}%",
            f"[{pnl_color}]💵 Total P&L:      ${snap.total_pnl:+,.2f}[/{pnl_color}]",
            f"   Realized:     ${snap.total_realized_pnl:+,.2f}",
            f"   Unrealized:   ${snap.total_unrealized_pnl:+,.2f}",
            f"📈 ROI:            {snap.roi:+.2f}%",
        ]
        console.print(Panel(
            "
".join(summary_lines),
            title="💼 Portfolio Overview",
            border_style="cyan",
        ))

        # ── Positions table ─────────────────────────────────────────
        if positions:
            table = Table(
                title="📍 Open Positions",
                show_lines=True,
                header_style="bold cyan",
            )
            table.add_column("Market", max_width=20)
            table.add_column("Direction", justify="center")
            table.add_column("Size", justify="right", style="blue")
            table.add_column("Entry", justify="right")
            table.add_column("Current", justify="right")
            table.add_column("P&L", justify="right")
            table.add_column("Value", justify="right", style="green")

            for pos in positions:
                pnl_style = "green" if pos.unrealized_pnl >= 0 else "red"
                direction_emoji = "🟢" if pos.direction == Direction.BUY else "🔴"

                table.add_row(
                    pos.market_id[:20],
                    f"{direction_emoji} {pos.direction.value}",
                    f"{pos.size:.2f}",
                    f"${pos.avg_entry_price:.4f}",
                    f"${pos.current_price:.4f}",
                    f"[{pnl_style}]${pos.unrealized_pnl:+,.2f}[/{pnl_style}]",
                    f"${pos.market_value:,.2f}",
                )

            console.print(table)
        else:
            console.print("[yellow]No open positions[/yellow]")

    # ── Formatting helpers ──────────────────────────────────────────

    def format_summary(self) -> str:
        """Return a plain-text summary suitable for Telegram messages."""
        snap = self.snapshot(persist=False)
        positions = self.get_positions()

        pnl_emoji = "📈" if snap.total_pnl >= 0 else "📉"

        lines = [
            "💼 *Portfolio Summary*",
            "",
            f"💰 Balance: `${snap.balance:,.2f}`",
            f"📊 Exposure: `${snap.total_exposure:,.2f}`",
            f"📍 Positions: `{snap.open_positions}`",
            "",
            f"{pnl_emoji} *P&L: `${snap.total_pnl:+,.2f}`*",
            f"   Realized: `${snap.total_realized_pnl:+,.2f}`",
            f"   Unrealized: `${snap.total_unrealized_pnl:+,.2f}`",
            "",
            f"✅ Wins: {snap.win_count} | ❌ Losses: {snap.loss_count}",
            f"🎯 Win Rate: `{snap.win_rate:.1f}%`",
            f"📈 ROI: `{snap.roi:+.2f}%`",
        ]

        if positions:
            lines.append("")
            lines.append("📍 *Open Positions:*")
            for p in positions:
                emoji = "🟢" if p.unrealized_pnl >= 0 else "🔴"
                lines.append(
                    f"  {emoji} `{p.market_id[:15]}` "
                    f"{p.direction.value} {p.size:.1f} @ {p.avg_entry_price:.3f} "
                    f"→ {p.current_price:.3f} ({p.unrealized_pnl:+.2f})"
                )

        return "
".join(lines)

    # ── Internal ────────────────────────────────────────────────────

    @staticmethod
    def _count_wins_losses(trades: list[Trade]) -> tuple[int, int]:
        """Estimate wins/losses from trade history.

        Groups BUY → SELL pairs per market. A pair is a win if the
        sell price exceeds the buy price.
        """
        buys: dict[str, list[Trade]] = {}
        wins = 0
        losses = 0

        for trade in sorted(trades, key=lambda t: t.executed_at):
            key = f"{trade.market_id}:{trade.token_id}"
            if trade.direction == Direction.BUY:
                buys.setdefault(key, []).append(trade)
            elif trade.direction == Direction.SELL:
                buy_list = buys.get(key, [])
                if buy_list:
                    entry = buy_list.pop(0)
                    if trade.price > entry.price:
                        wins += 1
                    else:
                        losses += 1

        return wins, losses
