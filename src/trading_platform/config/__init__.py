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
    use_redis_bus: bool = False

    # Paper gateway simulation defaults.
    ack_latency_ms: int = 0
    fill_latency_ms: int = 0
    partial_fill_probability: float = 0.3
    rejection_probability: float = 0.0
    market_price: Decimal = Decimal("100")
    sim_seed: int | None = 42

    # Execution gateway backend:
    #   "paper" (default)        - paper simulation for all orders
    #   "nnf_loopback"           - loopback NNF adapter for all orders
    #   "nnf_router"             - OrderRouter: NSE futures -> NNF, else paper
    #   "nnf_live"               - live NNF direct interface (box login + TCP)
    gateway_backend: str = "paper"

    # NNF loopback demo credentials/config (local demo only, no live NSE).
    nnf_user_id: int = 10001
    nnf_broker_id: str = "BR001"
    nnf_password: str = "Neat@FO1"
    nnf_auto_fill: bool = True

    # Live NNF direct-interface connection (Ch 11). Requires exchange-issued
    # credentials and reachability to the gateway-router host/port.
    nnf_gr_host: str = "127.0.0.1"
    nnf_gr_port: int = 0
    nnf_box_id: int = 0
    #: Enable the new AES-256-GCM encryption methodology (spec Ch 10/11).
    nnf_new_encryption: bool = True
    #: Optional override of the gateway host/port returned by the GR response.
    nnf_gateway_host: str | None = None
    nnf_gateway_port: int | None = None

    # When enabled the NNF adapter is wrapped in a SessionManager that watches
    # its liveness and reconnects automatically on a dropped connection.
    nnf_session_manager: bool = False
    # Seconds between NNF heartbeats; also drives SessionManager liveness.
    nnf_heartbeat_interval_seconds: float = 1.0

    # Default per-account pre-trade risk limits (applied to every account that
    # has no explicit RiskLimit configured). None disables the corresponding
    # check.
    risk_max_order_quantity: int | None = None
    risk_max_order_notional: Decimal | None = None
    risk_max_open_orders: int | None = None
    risk_max_daily_traded_notional: Decimal | None = None
    risk_max_daily_loss: Decimal | None = None


settings = Settings()