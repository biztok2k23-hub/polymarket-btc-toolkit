"""Entry-point script — scan Polymarket for BTC markets.

Run directly::

    python -m scripts.run_scanner
    # or
    btc-scanner           # if installed via pip
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler
from rich.panel import Panel

# Ensure project root is on sys.path when running as script
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from core.config import settings
from data.pipeline import DataPipeline
from scanner.market_scanner import MarketScanner, ScannerFilter
from signals.strategies.example_strategy import MomentumStrategy

console = Console()


def setup_logging() -> None:
    """Configure rich logging."""
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(rich_tracebacks=True, markup=True)],
    )


def main() -> None:
    """Run the BTC market scanner pipeline."""
    setup_logging()
    logger = logging.getLogger(__name__)

    console.print(Panel(
        "[bold cyan]Polymarket BTC Toolkit[/bold cyan]
"
        "[dim]Scanning for BTC prediction markets...[/dim]",
        border_style="bright_blue",
    ))

    # ── 1. Scan markets ─────────────────────────────────────────────
    console.print("
[bold]🔍 Step 1:[/bold] Scanning markets...")
    scanner = MarketScanner()
    markets = scanner.scan(max_pages=5)
    scanner.display(markets)

    if not markets:
        console.print("[yellow]No markets found. Exiting.[/yellow]")
        return

    # ── 2. Store markets ────────────────────────────────────────────
    console.print("
[bold]💾 Step 2:[/bold] Storing market data...")
    pipeline = DataPipeline()
    count = pipeline.upsert_markets(markets)
    console.print(f"  [green]✅ Stored {count} markets[/green]")

    # ── 3. Generate signals ─────────────────────────────────────────
    console.print("
[bold]📡 Step 3:[/bold] Running momentum strategy...")
    strategy = MomentumStrategy(min_liquidity=1_000)
    signals = strategy.process_batch(markets)

    if signals:
        console.print(f"  [green]✅ Generated {len(signals)} signals:[/green]")
        for sig in signals:
            emoji = "🟢" if sig.direction.value == "BUY" else "🔴"
            console.print(
                f"    {emoji} {sig.direction.value} "
                f"[cyan]{sig.market_id[:30]}[/cyan] "
                f"confidence={sig.confidence:.1%} "
                f"strength={sig.strength.value}"
            )
            pipeline.insert_signal(sig)
    else:
        console.print("  [yellow]No actionable signals found[/yellow]")

    # ── 4. Summary ──────────────────────────────────────────────────
    stats = pipeline.get_stats()
    console.print("
[bold]📊 Database Stats:[/bold]")
    console.print(f"  Markets stored:    {stats['markets_stored']}")
    console.print(f"  Trades recorded:   {stats['trades_recorded']}")
    console.print(f"  Signals generated: {stats['signals_generated']}")

    console.print("
[bold green]✅ Scan complete![/bold green]")


if __name__ == "__main__":
    main()
