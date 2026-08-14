"""Application configuration via environment variables."""

from __future__ import annotations

from decimal import Decimal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TRADING_", env_file=".env", extra="ignore")

    app_name: str = "Trading Platform"
    debug: bool = False

    database_url: str = "sqlite:///./trading.db"
    redis_url: str = "redis://localhost:6379/0"
    use_persistent_storage: bool = False

    # Paper gateway simulation defaults.
    ack_latency_ms: int = 0
    fill_latency_ms: int = 0
    partial_fill_probability: float = 0.3
    rejection_probability: float = 0.0
    market_price: Decimal = Decimal("100")
    sim_seed: int | None = 42


settings = Settings()