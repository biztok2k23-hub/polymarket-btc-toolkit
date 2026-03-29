"""Scan Polymarket for BTC-related prediction markets.

The scanner fetches all available markets, filters them by keyword,
liquidity, volume, and expiry, then returns typed :class:`Market` models.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from rich.console import Console
from rich.table import Table

from core.client import PolymarketClient
from core.config import settings
from core.models import Market

logger = logging.getLogger(__name__)
console = Console()


@dataclass
class ScannerFilter:
    """Configurable filter criteria for market scanning."""

    keywords: list[str] = field(default_factory=list)
    min_liquidity: float = 0.0
    min_volume: float = 0.0
    active_only: bool = True
    exclude_expired: bool = True
    min_volume_24h: float = 0.0

    @classmethod
    def from_settings(cls) -> ScannerFilter:
        """Build a filter from the global application settings."""
        return cls(
            keywords=settings.keyword_list,
            min_liquidity=settings.scanner_min_liquidity,
            min_volume=settings.scanner_min_volume,
        )


class MarketScanner:
    """Discover BTC-related markets on Polymarket.

    Usage::

        scanner = MarketScanner()
        markets = scanner.scan()
        scanner.display(markets)
    """

    def __init__(
        self,
        client: PolymarketClient | None = None,
        filters: ScannerFilter | None = None,
    ) -> None:
        self._client = client or PolymarketClient()
        self._filters = filters or ScannerFilter.from_settings()

    @property
    def filters(self) -> ScannerFilter:
        return self._filters

    @filters.setter
    def filters(self, value: ScannerFilter) -> None:
        self._filters = value

    def scan(
        self,
        *,
        max_pages: int = 10,
        page_size: int = 100,
    ) -> list[Market]:
        """Scan for BTC markets applying all configured filters.

        Args:
            max_pages: Maximum number of API pages to fetch.
            page_size: Markets per API page.

        Returns:
            Filtered list of :class:`Market` matching all criteria.
        """
        logger.info(
            "Starting scan — keywords=%s, min_liq=%.0f, min_vol=%.0f",
            self._filters.keywords,
            self._filters.min_liquidity,
            self._filters.min_volume,
        )

        all_markets: list[Market] = []
        cursor = ""

        for page in range(max_pages):
            batch = self._client.get_markets(next_cursor=cursor, limit=page_size)
            if not batch:
                break
            all_markets.extend(batch)
            logger.debug("Page %d: fetched %d markets (total: %d)", page + 1, len(batch), len(all_markets))
            if len(batch) < page_size:
                break

        filtered = self._apply_filters(all_markets)
        logger.info("Scan complete: %d / %d markets matched filters", len(filtered), len(all_markets))
        return filtered

    def _apply_filters(self, markets: list[Market]) -> list[Market]:
        """Apply all filter criteria to a list of markets."""
        results: list[Market] = []

        for market in markets:
            if not self._matches_keywords(market):
                continue
            if self._filters.active_only and not market.active:
                continue
            if self._filters.exclude_expired and market.is_expired:
                continue
            if market.liquidity < self._filters.min_liquidity:
                continue
            if market.volume < self._filters.min_volume:
                continue
            if market.volume_24h < self._filters.min_volume_24h:
                continue
            results.append(market)

        # Sort by liquidity descending
        results.sort(key=lambda m: m.liquidity, reverse=True)
        return results

    def _matches_keywords(self, market: Market) -> bool:
        """Check if market question or description contains any keyword."""
        if not self._filters.keywords:
            return True  # No keyword filter = match all

        searchable = f"{market.question} {market.description}".lower()
        return any(kw.lower() in searchable for kw in self._filters.keywords)

    def display(self, markets: list[Market]) -> None:
        """Pretty-print scanned markets using Rich."""
        if not markets:
            console.print("[yellow]No BTC markets found matching filters.[/yellow]")
            return

        table = Table(
            title="🔍 BTC Markets on Polymarket",
            show_lines=True,
            header_style="bold cyan",
        )
        table.add_column("#", style="dim", width=4)
        table.add_column("Question", max_width=50)
        table.add_column("Liquidity", justify="right", style="green")
        table.add_column("Volume", justify="right", style="blue")
        table.add_column("24h Vol", justify="right", style="magenta")
        table.add_column("Tokens", justify="center")
        table.add_column("Status", justify="center")

        for idx, market in enumerate(markets, 1):
            token_info = " / ".join(
                f"{t.outcome}: {t.price:.2f}" for t in market.tokens
            ) or "—"

            status = "[green]✅ Active" if market.active else "[red]❌ Closed"
            if market.is_expired:
                status = "[yellow]⏳ Expired"

            table.add_row(
                str(idx),
                market.question[:50],
                f"${market.liquidity:,.0f}",
                f"${market.volume:,.0f}",
                f"${market.volume_24h:,.0f}",
                token_info,
                status,
            )

        console.print(table)
        console.print(f"
[bold]Total:[/bold] {len(markets)} markets found")
