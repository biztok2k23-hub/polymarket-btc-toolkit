"""Application settings loaded from environment variables via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import ClassVar

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration for the polymarket-btc-toolkit.

    Values are loaded automatically from a *.env* file located at the
    project root **or** from real environment variables (envvars take
    precedence).
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Polymarket credentials ──────────────────────────────────────
    polymarket_private_key: str = Field(
        ...,
        description="Hex-encoded private key for signing Polymarket orders.",
    )
    polymarket_funder_address: str = Field(
        ...,
        description="Ethereum address used to fund Polymarket positions.",
    )
    polymarket_api_url: str = Field(
        default="https://clob.polymarket.com",
        description="Base URL for the Polymarket CLOB API.",
    )
    polymarket_chain_id: int = Field(
        default=137,
        description="Chain ID (137 = Polygon mainnet).",
    )

    # ── Telegram ────────────────────────────────────────────────────
    telegram_bot_token: str = Field(
        ...,
        description="Telegram Bot API token from @BotFather.",
    )
    telegram_chat_id: str = Field(
        ...,
        description="Telegram chat / channel ID for notifications.",
    )

    # ── Scanner defaults ────────────────────────────────────────────
    scanner_keywords: str = Field(
        default="BTC,Bitcoin,btc",
        description="Comma-separated keywords for market scanning.",
    )
    scanner_min_liquidity: float = Field(default=1_000.0)
    scanner_min_volume: float = Field(default=500.0)

    # ── Risk management ─────────────────────────────────────────────
    max_position_size: float = Field(
        default=100.0,
        description="Maximum USDC value for a single position.",
    )
    max_total_exposure: float = Field(
        default=500.0,
        description="Maximum total portfolio exposure in USDC.",
    )
    default_slippage: float = Field(
        default=0.01,
        description="Default slippage tolerance (1 %).",
    )

    # ── Data / logging ──────────────────────────────────────────────
    database_path: str = Field(default="data/polymarket.db")
    log_level: str = Field(default="INFO")

    # ── Derived helpers ─────────────────────────────────────────────
    _KEYWORD_CACHE: ClassVar[list[str] | None] = None

    @property
    def keyword_list(self) -> list[str]:
        """Return scanner_keywords split into a deduplicated list."""
        return [kw.strip() for kw in self.scanner_keywords.split(",") if kw.strip()]

    @field_validator("polymarket_private_key")
    @classmethod
    def _validate_private_key(cls, v: str) -> str:
        if not v.startswith("0x") or len(v) != 66:
            raise ValueError("Private key must be a 0x-prefixed 64-char hex string.")
        return v

    @field_validator("polymarket_funder_address")
    @classmethod
    def _validate_address(cls, v: str) -> str:
        if not v.startswith("0x") or len(v) != 42:
            raise ValueError("Funder address must be a valid 0x-prefixed Ethereum address.")
        return v

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in allowed:
            raise ValueError(f"log_level must be one of {allowed}")
        return upper


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached singleton of application settings."""
    return Settings()  # type: ignore[call-arg]


# Module-level convenience alias
settings: Settings = get_settings()
