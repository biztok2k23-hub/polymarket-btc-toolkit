<div align="center">

# 🔮 Polymarket BTC Toolkit

**A modular Python toolkit for BTC prediction markets on Polymarket**

[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)](https://github.com/astral-sh/ruff)
[![Pydantic v2](https://img.shields.io/badge/pydantic-v2-e92063.svg)](https://docs.pydantic.dev/latest/)

*Scan markets • Generate signals • Execute trades • Track portfolio • Get Telegram alerts*

---

</div>

## 📋 Overview

Polymarket BTC Toolkit is an end-to-end framework for discovering, analyzing, and trading Bitcoin prediction markets on [Polymarket](https://polymarket.com). It provides a clean, modular architecture with type-safe data models, pluggable signal strategies, risk-managed execution, and real-time Telegram notifications.

### ✨ Key Features

- **🔍 Market Scanner** — Discover BTC markets filtered by keyword, liquidity, volume, and expiry
- **📊 Signal Framework** — Pluggable strategy architecture with abstract base class and example momentum strategy
- **⚡ Order Execution** — Risk-managed order placement with position sizing, exposure limits, and cooldowns
- **💼 Portfolio Tracking** — Real-time P&L, win rate, ROI, and position monitoring
- **🤖 Telegram Bot** — Push alerts for signals/trades + interactive commands (`/status`, `/pnl`, `/positions`)
- **💾 Data Pipeline** — SQLite-backed storage for markets, trades, signals, and portfolio snapshots
- **🐳 Docker Ready** — Full Docker Compose setup for scanner and bot services

## 🏗️ Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                    Polymarket BTC Toolkit                        │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌──────────┐    ┌──────────┐    ┌───────────┐    ┌───────────┐ │
│  │  Scanner  │───▶│ Signals  │───▶│ Execution │───▶│ Telegram  │ │
│  │          │    │          │    │           │    │    Bot     │ │
│  │ • Fetch  │    │ • Base   │    │ • Sizing  │    │ • Alerts  │ │
│  │ • Filter │    │ • Strats │    │ • Risk    │    │ • Commands│ │
│  │ • Sort   │    │ • Batch  │    │ • Orders  │    │ • Status  │ │
│  └────┬─────┘    └────┬─────┘    └─────┬─────┘    └───────────┘ │
│       │               │                │                         │
│       ▼               ▼                ▼                         │
│  ┌─────────────────────────────────────────────────────────────┐ │
│  │                    Data Pipeline (SQLite)                   │ │
│  │  markets │ trades │ signals │ snapshots                     │ │
│  └─────────────────────────────────────────────────────────────┘ │
│       │                                                          │
│       ▼                                                          │
│  ┌─────────────────────────────────────────────────────────────┐ │
│  │                Portfolio Tracker                             │ │
│  │  positions │ P&L │ win rate │ ROI │ exposure                 │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                              │                                   │
│                              ▼                                   │
│  ┌─────────────────────────────────────────────────────────────┐ │
│  │              Core (Client + Config + Models)                 │ │
│  │  Polymarket CLOB API │ Pydantic Settings │ Type-safe Models  │ │
│  └─────────────────────────────────────────────────────────────┘ │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

## 📁 Project Structure

```
polymarket-btc-toolkit/
├── core/                   # Foundation layer
│   ├── config.py           # Pydantic Settings from .env
│   ├── client.py           # Polymarket CLOB API wrapper
│   └── models.py           # Pydantic data models (Market, Order, Signal...)
├── scanner/                # Market discovery
│   └── market_scanner.py   # Fetch & filter BTC markets
├── data/                   # Persistence layer
│   └── pipeline.py         # SQLite CRUD for all entities
├── signals/                # Signal generation framework
│   ├── base.py             # Abstract SignalStrategy base class
│   └── strategies/
│       └── example_strategy.py  # Momentum strategy implementation
├── execution/              # Trade execution
│   └── order_manager.py    # Position sizing + risk management
├── portfolio/              # Portfolio analytics
│   └── tracker.py          # P&L, win rate, ROI tracking
├── telegram_bot/           # Notifications
│   └── bot.py              # Alerts + /commands bot
├── tests/                  # Test suite
│   └── test_client.py      # Unit tests for models & strategies
├── scripts/
│   └── run_scanner.py      # CLI entry point
├── pyproject.toml          # Modern Python packaging
├── Dockerfile              # Container image
├── docker-compose.yml      # Multi-service deployment
└── .env.example            # Environment template
```

## 🚀 Quick Start

### Prerequisites

- Python 3.12+
- A Polymarket account with API credentials
- A Telegram bot token (from [@BotFather](https://t.me/BotFather))

### Installation

```bash
# Clone the repository
git clone https://github.com/biztok2k23-hub/polymarket-btc-toolkit.git
cd polymarket-btc-toolkit

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -e ".[dev]"

# Configure environment
cp .env.example .env
# Edit .env with your credentials
```

### Configuration

Edit `.env` with your credentials:

```env
# Polymarket
POLYMARKET_PRIVATE_KEY=0x_your_private_key
POLYMARKET_FUNDER_ADDRESS=0x_your_address

# Telegram
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id

# Scanner
SCANNER_KEYWORDS=BTC,Bitcoin,btc
SCANNER_MIN_LIQUIDITY=1000.0

# Risk
MAX_POSITION_SIZE=100.0
MAX_TOTAL_EXPOSURE=500.0
```

### Run the Scanner

```bash
# Run the BTC market scanner
python -m scripts.run_scanner

# Or use the CLI entry point (after pip install)
btc-scanner
```

### Run the Telegram Bot

```bash
python -m telegram_bot.bot
```

### Run with Docker

```bash
# Build and start all services
docker compose up -d

# View logs
docker compose logs -f
```

## 📖 Module Guide

### Core (`core/`)

The foundation layer providing API access and type-safe data models.

```python
from core.client import PolymarketClient
from core.models import Market, Signal, Direction

# Initialize client (reads credentials from .env)
client = PolymarketClient()

# Fetch markets
markets = client.get_markets(limit=50)

# Check balance
balance = client.get_balance()
print(f"Balance: ${balance:,.2f} USDC")

# Place an order
order = client.place_order(
    token_id="token_abc",
    direction=Direction.BUY,
    size=25.0,
    price=0.42,
)
```

### Scanner (`scanner/`)

Discover BTC-related prediction markets.

```python
from scanner.market_scanner import MarketScanner, ScannerFilter

scanner = MarketScanner()

# Use default filters from .env
markets = scanner.scan(max_pages=5)
scanner.display(markets)  # Rich table output

# Custom filters
scanner.filters = ScannerFilter(
    keywords=["Bitcoin", "BTC", "halving"],
    min_liquidity=10_000,
    min_volume=5_000,
)
high_liq_markets = scanner.scan()
```

### Signals (`signals/`)

Pluggable strategy framework for generating trade signals.

```python
from signals.strategies.example_strategy import MomentumStrategy

strategy = MomentumStrategy(
    buy_threshold_low=0.20,
    buy_threshold_high=0.45,
    sell_threshold=0.80,
    min_liquidity=5_000,
)

# Process a single market
signal = strategy.process(market)
if signal and signal.is_actionable:
    print(f"{signal.direction.value} with {signal.confidence:.0%} confidence")

# Batch processing
signals = strategy.process_batch(markets)
```

#### Creating Custom Strategies

```python
from signals.base import SignalStrategy
from core.models import Market, Signal, Direction

class MyStrategy(SignalStrategy):
    name = "my_custom_strategy"
    description = "My custom signal logic"

    def generate_signal(self, market: Market) -> Signal | None:
        # Your logic here
        ...
```

### Execution (`execution/`)

Risk-managed order execution.

```python
from execution.order_manager import OrderManager, RiskLimits

manager = OrderManager(
    risk_limits=RiskLimits(
        max_position_size=50.0,
        max_total_exposure=200.0,
        min_confidence=0.60,
    )
)

# Execute a signal (applies risk checks + position sizing)
order = manager.execute_signal(signal)

# Cancel all active orders
manager.cancel_all()
```

### Portfolio (`portfolio/`)

Track positions and performance.

```python
from portfolio.tracker import PortfolioTracker

tracker = PortfolioTracker()

# Get portfolio snapshot
snapshot = tracker.snapshot()
print(f"Total P&L: ${snapshot.total_pnl:+,.2f}")
print(f"Win Rate:  {snapshot.win_rate:.1f}%")
print(f"ROI:       {snapshot.roi:+.2f}%")

# Rich terminal display
tracker.display()

# Telegram-formatted summary
text = tracker.format_summary()
```

### Telegram Bot (`telegram_bot/`)

Real-time notifications and interactive commands.

```python
import asyncio
from telegram_bot.bot import TelegramNotifier

notifier = TelegramNotifier()

# Send alerts
asyncio.run(notifier.send_signal_alert(signal))
asyncio.run(notifier.send_order_alert(order))
asyncio.run(notifier.send_error_alert("Connection timeout"))

# Start interactive bot
notifier.run_bot()  # Registers /status /positions /pnl /balance
```

## 🧪 Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=core --cov=signals --cov=data -v

# Run specific test class
pytest tests/test_client.py::TestMarket -v
```

## 🗺️ Roadmap

- [ ] **Backtesting Engine** — Historical simulation of strategies against past market data
- [ ] **WebSocket Streams** — Real-time price updates via Polymarket WebSocket API
- [ ] **Multi-Strategy Ensemble** — Combine signals from multiple strategies with weighted voting
- [ ] **Web Dashboard** — FastAPI + HTMX real-time portfolio dashboard
- [ ] **Advanced Strategies** — Mean reversion, sentiment analysis, on-chain analytics
- [ ] **Automated Scheduling** — Cron-based scanning and execution loops
- [ ] **Multi-Asset Support** — Extend beyond BTC to ETH, SOL, and other crypto markets
- [ ] **Grafana Monitoring** — Prometheus metrics export for operational monitoring

## ⚠️ Disclaimer

This software is for **educational and research purposes only**. Trading prediction markets involves financial risk. The authors are not responsible for any financial losses incurred through the use of this software. Always do your own research and never trade with money you cannot afford to lose.

## 📄 License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.

---

<div align="center">

**Built with ❤️ for the prediction market community**

[⭐ Star this repo](https://github.com/biztok2k23-hub/polymarket-btc-toolkit) • [🐛 Report Bug](https://github.com/biztok2k23-hub/polymarket-btc-toolkit/issues) • [💡 Request Feature](https://github.com/biztok2k23-hub/polymarket-btc-toolkit/issues)

</div>
