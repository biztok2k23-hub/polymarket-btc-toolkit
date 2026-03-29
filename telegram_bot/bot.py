"""Telegram bot for trade alerts, portfolio updates, and commands.

Provides both a notification service (push alerts) and an interactive
command bot with /status, /positions, /pnl, and /balance commands.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)

from core.client import PolymarketClient
from core.config import settings
from core.models import Direction, Order, OrderStatus, Signal
from portfolio.tracker import PortfolioTracker

logger = logging.getLogger(__name__)


class TelegramNotifier:
    """Telegram notification service and command bot.

    Usage::

        notifier = TelegramNotifier()

        # Send a one-off alert
        await notifier.send_message("Hello from BTC Toolkit!")

        # Send structured signal alert
        await notifier.send_signal_alert(signal)

        # Start interactive command bot (blocking)
        notifier.run_bot()
    """

    def __init__(
        self,
        bot_token: str | None = None,
        chat_id: str | None = None,
        client: PolymarketClient | None = None,
    ) -> None:
        self._token = bot_token or settings.telegram_bot_token
        self._chat_id = chat_id or settings.telegram_chat_id
        self._client = client or PolymarketClient()
        self._tracker = PortfolioTracker(client=self._client)
        self._app: Application | None = None
        logger.info("TelegramNotifier initialised (chat_id=%s)", self._chat_id)

    # ── Push notifications ──────────────────────────────────────────

    async def send_message(self, text: str, *, parse_mode: str = "Markdown") -> bool:
        """Send a text message to the configured chat.

        Args:
            text: Message content (supports Markdown).
            parse_mode: Telegram parse mode.

        Returns:
            True if the message was sent successfully.
        """
        try:
            app = Application.builder().token(self._token).build()
            async with app:
                await app.bot.send_message(
                    chat_id=self._chat_id,
                    text=text,
                    parse_mode=parse_mode,
                )
            logger.debug("Message sent to chat %s", self._chat_id)
            return True
        except Exception as exc:
            logger.error("Failed to send Telegram message: %s", exc)
            return False

    async def send_signal_alert(self, signal: Signal) -> bool:
        """Send a formatted signal alert."""
        emoji = "🟢" if signal.direction == Direction.BUY else "🔴"
        strength_emoji = {
            "WEAK": "⭐",
            "MODERATE": "⭐⭐",
            "STRONG": "⭐⭐⭐",
        }.get(signal.strength.value, "")

        text = (
            f"{emoji} *New Signal: {signal.direction.value}*
"
            f"
"
            f"🎯 Strategy: `{signal.strategy_name}`
"
            f"📊 Market: `{signal.market_id[:20]}`
"
            f"💪 Confidence: `{signal.confidence:.1%}`
"
            f"🔥 Strength: {strength_emoji} {signal.strength.value}
"
        )
        if signal.reason:
            text += f"
📝 _{signal.reason}_
"

        text += f"
🕒 {signal.timestamp.strftime('%Y-%m-%d %H:%M UTC')}"
        return await self.send_message(text)

    async def send_order_alert(self, order: Order) -> bool:
        """Send a formatted order execution alert."""
        if order.status == OrderStatus.FAILED:
            emoji = "❌"
            status_text = "FAILED"
        elif order.status == OrderStatus.OPEN:
            emoji = "✅"
            status_text = "PLACED"
        elif order.status == OrderStatus.FILLED:
            emoji = "🎉"
            status_text = "FILLED"
        else:
            emoji = "ℹ️"
            status_text = order.status.value

        direction_emoji = "🟢" if order.direction == Direction.BUY else "🔴"

        text = (
            f"{emoji} *Order {status_text}*
"
            f"
"
            f"{direction_emoji} Direction: `{order.direction.value}`
"
            f"💰 Size: `${order.size:,.2f}`
"
            f"📈 Price: `{order.price:.4f}`
"
            f"🆔 Order ID: `{order.order_id[:16]}...`
"
        )
        if order.error_message:
            text += f"
⚠️ Error: _{order.error_message}_
"

        return await self.send_message(text)

    async def send_error_alert(self, error: str, *, context: str = "") -> bool:
        """Send an error notification."""
        text = (
            f"🚨 *Error Alert*
"
            f"
"
            f"`{error}`
"
        )
        if context:
            text += f"
📋 Context: _{context}_"
        text += f"

🕒 {datetime.now(timezone.utc).strftime('%H:%M:%S UTC')}"
        return await self.send_message(text)

    # ── Command handlers ────────────────────────────────────────────

    async def _cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /start command."""
        text = (
            "🚀 *Polymarket BTC Toolkit*
"
            "
"
            "Available commands:
"
            "/status — System status overview
"
            "/positions — Open positions
"
            "/pnl — Profit & loss summary
"
            "/balance — USDC balance
"
            "/help — Show this message
"
        )
        if update.effective_message:
            await update.effective_message.reply_text(text, parse_mode="Markdown")

    async def _cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /status command."""
        try:
            summary = self._tracker.format_summary()
            if update.effective_message:
                await update.effective_message.reply_text(summary, parse_mode="Markdown")
        except Exception as exc:
            logger.error("Error in /status: %s", exc)
            if update.effective_message:
                await update.effective_message.reply_text(
                    f"❌ Error fetching status: `{exc}`",
                    parse_mode="Markdown",
                )

    async def _cmd_positions(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /positions command."""
        try:
            positions = self._tracker.get_positions()
            if not positions:
                text = "💭 No open positions."
            else:
                lines = ["📍 *Open Positions:*
"]
                for p in positions:
                    emoji = "🟢" if p.unrealized_pnl >= 0 else "🔴"
                    lines.append(
                        f"{emoji} `{p.market_id[:18]}`
"
                        f"   {p.direction.value} {p.size:.1f} @ {p.avg_entry_price:.3f}"
                        f" → {p.current_price:.3f}
"
                        f"   P&L: `${p.unrealized_pnl:+,.2f}` | Value: `${p.market_value:,.2f}`
"
                    )
                text = "
".join(lines)

            if update.effective_message:
                await update.effective_message.reply_text(text, parse_mode="Markdown")
        except Exception as exc:
            logger.error("Error in /positions: %s", exc)
            if update.effective_message:
                await update.effective_message.reply_text(
                    f"❌ Error: `{exc}`", parse_mode="Markdown"
                )

    async def _cmd_pnl(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /pnl command."""
        try:
            stats = self._tracker.get_performance_stats()
            pnl_emoji = "📈" if stats["total_pnl"] >= 0 else "📉"

            text = (
                f"{pnl_emoji} *P&L Report*
"
                f"
"
                f"Total P&L: `${stats['total_pnl']:+,.2f}`
"
                f"  Realized: `${stats['realized_pnl']:+,.2f}`
"
                f"  Unrealized: `${stats['unrealized_pnl']:+,.2f}`
"
                f"
"
                f"🎯 Win Rate: `{stats['win_rate']:.1f}%`
"
                f"📊 ROI: `{stats['roi']:+.2f}%`
"
                f"💸 Trades: `{stats['total_trades']}`
"
                f"💰 Volume: `${stats['total_volume']:,.2f}`
"
                f"💳 Fees: `${stats['total_fees']:,.2f}`
"
            )
            if update.effective_message:
                await update.effective_message.reply_text(text, parse_mode="Markdown")
        except Exception as exc:
            logger.error("Error in /pnl: %s", exc)
            if update.effective_message:
                await update.effective_message.reply_text(
                    f"❌ Error: `{exc}`", parse_mode="Markdown"
                )

    async def _cmd_balance(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Handle /balance command."""
        try:
            balance = self._tracker.get_balance()
            text = f"💰 *Available Balance:* `${balance:,.2f} USDC`"
            if update.effective_message:
                await update.effective_message.reply_text(text, parse_mode="Markdown")
        except Exception as exc:
            logger.error("Error in /balance: %s", exc)
            if update.effective_message:
                await update.effective_message.reply_text(
                    f"❌ Error: `{exc}`", parse_mode="Markdown"
                )

    # ── Bot runner ──────────────────────────────────────────────────

    def run_bot(self) -> None:
        """Start the Telegram command bot (blocking).

        Registers all command handlers and enters the polling loop.
        """
        logger.info("Starting Telegram bot...")

        self._app = Application.builder().token(self._token).build()

        # Register commands
        self._app.add_handler(CommandHandler("start", self._cmd_start))
        self._app.add_handler(CommandHandler("help", self._cmd_start))
        self._app.add_handler(CommandHandler("status", self._cmd_status))
        self._app.add_handler(CommandHandler("positions", self._cmd_positions))
        self._app.add_handler(CommandHandler("pnl", self._cmd_pnl))
        self._app.add_handler(CommandHandler("balance", self._cmd_balance))

        logger.info("Bot handlers registered, starting polling...")
        self._app.run_polling(allowed_updates=Update.ALL_TYPES)


# ── Module entry point ──────────────────────────────────────────────

def main() -> None:
    """Run the Telegram bot as a standalone service."""
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(asctime)s | %(name)-25s | %(levelname)-7s | %(message)s",
    )
    bot = TelegramNotifier()
    bot.run_bot()


if __name__ == "__main__":
    main()
