"""Polymarket CLOB API client wrapper.

Provides a high-level, typed interface around the low-level
`py_clob_client` SDK with logging, error handling, and retry logic.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from py_clob_client.client import ClobClient
from py_clob_client.clob_types import OrderArgs, OrderType

from core.config import settings
from core.models import Direction, Market, Order, OrderStatus, Position, TokenInfo

logger = logging.getLogger(__name__)


class PolymarketClientError(Exception):
    """Raised when a Polymarket API call fails."""


class PolymarketClient:
    """High-level wrapper around the Polymarket CLOB API.

    Usage::

        client = PolymarketClient()
        markets = client.get_markets()
    """

    def __init__(
        self,
        api_url: str | None = None,
        private_key: str | None = None,
        chain_id: int | None = None,
        funder: str | None = None,
    ) -> None:
        self._api_url = api_url or settings.polymarket_api_url
        self._private_key = private_key or settings.polymarket_private_key
        self._chain_id = chain_id or settings.polymarket_chain_id
        self._funder = funder or settings.polymarket_funder_address

        self._clob = ClobClient(
            self._api_url,
            key=self._private_key,
            chain_id=self._chain_id,
            funder=self._funder,
        )
        self._http = httpx.Client(
            base_url=self._api_url,
            timeout=30.0,
            headers={"Accept": "application/json"},
        )
        logger.info("PolymarketClient initialised (chain_id=%s)", self._chain_id)

    # ── Market data ─────────────────────────────────────────────────

    def get_markets(
        self,
        *,
        next_cursor: str = "",
        limit: int = 100,
    ) -> list[Market]:
        """Fetch a page of markets from the CLOB API.

        Args:
            next_cursor: Pagination cursor returned by a previous call.
            limit: Maximum number of markets to return.

        Returns:
            List of :class:`Market` models.
        """
        try:
            params: dict[str, Any] = {"limit": limit}
            if next_cursor:
                params["next_cursor"] = next_cursor
            resp = self._http.get("/markets", params=params)
            resp.raise_for_status()
            payload = resp.json()

            markets: list[Market] = []
            raw_list = payload if isinstance(payload, list) else payload.get("data", [])
            for raw in raw_list:
                markets.append(self._parse_market(raw))
            logger.debug("Fetched %d markets", len(markets))
            return markets

        except httpx.HTTPStatusError as exc:
            msg = f"HTTP {exc.response.status_code} fetching markets: {exc.response.text}"
            logger.error(msg)
            raise PolymarketClientError(msg) from exc
        except Exception as exc:
            logger.exception("Unexpected error fetching markets")
            raise PolymarketClientError(str(exc)) from exc

    def get_market(self, condition_id: str) -> Market:
        """Fetch a single market by its condition ID.

        Args:
            condition_id: The unique condition identifier.

        Returns:
            A :class:`Market` model.
        """
        try:
            resp = self._http.get(f"/markets/{condition_id}")
            resp.raise_for_status()
            return self._parse_market(resp.json())
        except httpx.HTTPStatusError as exc:
            msg = f"HTTP {exc.response.status_code} fetching market {condition_id}"
            logger.error(msg)
            raise PolymarketClientError(msg) from exc
        except Exception as exc:
            logger.exception("Unexpected error fetching market %s", condition_id)
            raise PolymarketClientError(str(exc)) from exc

    # ── Orders ──────────────────────────────────────────────────────

    def place_order(
        self,
        token_id: str,
        direction: Direction,
        size: float,
        price: float,
        *,
        slippage: float | None = None,
    ) -> Order:
        """Place a limit order on Polymarket.

        Args:
            token_id: The outcome-token to trade.
            direction: BUY or SELL.
            size: Amount in USDC.
            price: Limit price between 0 and 1.
            slippage: Optional slippage override.

        Returns:
            An :class:`Order` model with the resulting order ID.
        """
        effective_slippage = slippage if slippage is not None else settings.default_slippage
        logger.info(
            "Placing %s order: token=%s size=%.2f price=%.4f slippage=%.4f",
            direction.value, token_id, size, price, effective_slippage,
        )

        try:
            order_args = OrderArgs(
                token_id=token_id,
                price=price,
                size=size,
                side=direction.value,
            )
            resp = self._clob.create_and_post_order(order_args)
            order_id = resp.get("orderID", resp.get("id", ""))

            order = Order(
                order_id=str(order_id),
                market_id="",
                token_id=token_id,
                direction=direction,
                size=size,
                price=price,
                status=OrderStatus.OPEN,
                slippage=effective_slippage,
            )
            logger.info("Order placed: %s", order.order_id)
            return order

        except Exception as exc:
            logger.exception("Failed to place order")
            return Order(
                market_id="",
                token_id=token_id,
                direction=direction,
                size=size,
                price=price,
                status=OrderStatus.FAILED,
                error_message=str(exc),
            )

    def cancel_order(self, order_id: str) -> bool:
        """Cancel an open order.

        Args:
            order_id: The order identifier to cancel.

        Returns:
            True if cancellation succeeded, False otherwise.
        """
        try:
            self._clob.cancel(order_id)
            logger.info("Cancelled order %s", order_id)
            return True
        except Exception as exc:
            logger.error("Failed to cancel order %s: %s", order_id, exc)
            return False

    # ── Positions & balance ─────────────────────────────────────────

    def get_positions(self) -> list[Position]:
        """Retrieve current open positions from the API."""
        try:
            resp = self._http.get(
                "/data/positions",
                params={"user": self._funder},
            )
            resp.raise_for_status()
            raw_positions = resp.json()

            positions: list[Position] = []
            items = raw_positions if isinstance(raw_positions, list) else raw_positions.get("positions", [])
            for raw in items:
                size = float(raw.get("size", 0))
                if size <= 0:
                    continue
                positions.append(
                    Position(
                        market_id=raw.get("market", raw.get("conditionId", "")),
                        token_id=raw.get("tokenId", raw.get("asset", "")),
                        direction=Direction.BUY,
                        size=size,
                        avg_entry_price=float(raw.get("avgPrice", 0)),
                        current_price=float(raw.get("curPrice", raw.get("price", 0))),
                    )
                )
            logger.debug("Fetched %d open positions", len(positions))
            return positions

        except httpx.HTTPStatusError as exc:
            logger.error("HTTP %s fetching positions: %s", exc.response.status_code, exc.response.text)
            return []
        except Exception as exc:
            logger.exception("Unexpected error fetching positions")
            return []

    def get_balance(self) -> float:
        """Retrieve the available USDC balance for the funder address."""
        try:
            resp = self._http.get(
                "/data/balance",
                params={"user": self._funder},
            )
            resp.raise_for_status()
            data = resp.json()
            balance = float(data) if isinstance(data, (int, float, str)) else float(data.get("balance", 0))
            logger.debug("Balance: %.2f USDC", balance)
            return balance
        except Exception as exc:
            logger.warning("Could not fetch balance: %s", exc)
            return 0.0

    # ── Helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _parse_market(raw: dict[str, Any]) -> Market:
        """Convert raw API JSON into a :class:`Market` model."""
        tokens: list[TokenInfo] = []
        for tok in raw.get("tokens", []):
            tokens.append(
                TokenInfo(
                    token_id=tok.get("token_id", ""),
                    outcome=tok.get("outcome", ""),
                    price=float(tok.get("price", 0)),
                    winner=bool(tok.get("winner", False)),
                )
            )

        return Market(
            condition_id=raw.get("condition_id", raw.get("id", "")),
            question=raw.get("question", ""),
            description=raw.get("description", ""),
            market_slug=raw.get("market_slug", raw.get("slug", "")),
            tokens=tokens,
            liquidity=float(raw.get("liquidity", 0)),
            volume=float(raw.get("volume", 0)),
            volume_24h=float(raw.get("volume_24h", raw.get("volume24hr", 0))),
            active=bool(raw.get("active", True)),
            closed=bool(raw.get("closed", False)),
        )

    def close(self) -> None:
        """Close underlying HTTP connections."""
        self._http.close()
        logger.debug("PolymarketClient closed")

    def __enter__(self) -> PolymarketClient:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
