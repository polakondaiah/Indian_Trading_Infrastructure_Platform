"""Domain enums for the trading platform.

These enums are deliberately exchange-neutral: no NSE- or broker-specific
values live here. Adapters (gateways) translate between these and external
encodings (e.g. the NNF protocol).
"""

from enum import StrEnum


class Exchange(StrEnum):
    """Supported exchanges."""

    NSE = "NSE"
    BSE = "BSE"
    UNKNOWN = "UNKNOWN"


class InstrumentType(StrEnum):
    """Type of tradable instrument."""

    EQUITY = "EQUITY"
    FUTURES = "FUTURES"
    OPTIONS = "OPTIONS"
    CURRENCY = "CURRENCY"
    COMMODITY = "COMMODITY"
    INDEX = "INDEX"


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(StrEnum):
    """Market and limit orders are supported by the paper gateway.

    Stop/trigger orders are modelled (trigger_price) but not simulated yet.
    """

    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP_LIMIT = "STOP_LIMIT"
    STOP_MARKET = "STOP_MARKET"


class OrderStatus(StrEnum):
    """Lifecycle states of an order as managed by the OMS."""

    NEW = "NEW"
    VALIDATING = "VALIDATING"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"
    PENDING_SEND = "PENDING_SEND"
    SENT = "SENT"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    PENDING_CANCEL = "PENDING_CANCEL"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class ExecutionState(StrEnum):
    """Lifecycle states of an algorithmic execution."""

    CREATED = "CREATED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class ExecutionAlgorithmType(StrEnum):
    IMMEDIATE = "IMMEDIATE"
    TWAP = "TWAP"
    VWAP = "VWAP"
    POV = "POV"
    ICEBERG = "ICEBERG"