"""Domain events published by the OMS and consumed by downstream services.

Event payloads are deliberately small and self-describing so that the event
bus can later be swapped for Redis Streams / Kafka without changing producers.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from trading_platform.domain.enums import OrderStatus

#: Canonical order event types.
OrderEventType = Literal[
    "OrderCreated",
    "OrderValidationStarted",
    "OrderValidated",
    "OrderRejected",
    "OrderSent",
    "OrderAcknowledged",
    "OrderPartiallyFilled",
    "OrderFilled",
    "OrderCancelRequested",
    "OrderCancelRejected",
    "OrderCancelled",
    "OrderExpired",
]


class DomainEvent(BaseModel):
    """Base class for all domain events."""

    event_type: str
    event_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    payload: dict[str, Any] = Field(default_factory=dict)


class OrderEvent(DomainEvent):
    """An immutable record of an order state transition."""

    order_id: str
    previous_status: OrderStatus | None
    new_status: OrderStatus | None
    payload: dict[str, Any] = Field(default_factory=dict)


class ExecutionEvent(DomainEvent):
    """A fill reported by an execution gateway."""

    execution_id: str
    order_id: str
    quantity: int
    price: float


class PositionEvent(DomainEvent):
    """A position change produced by the position engine."""

    account_id: str
    instrument_id: str
    quantity: int
    average_cost: float
    realized_pnl: float


class PositionUpdated(DomainEvent):
    """A position change or mark-to-market update, streamed to terminals."""

    event_type: str = "PositionUpdated"
    account_id: str
    instrument_id: str
    symbol: str
    quantity: int
    average_cost: float
    unrealized_pnl: float
    last_price: float | None = None


class QuoteUpdated(DomainEvent):
    """A new best bid/ask quote for an instrument."""

    event_type: str = "QuoteUpdated"
    instrument_id: str
    symbol: str
    bid_price: float | None = None
    bid_quantity: int = 0
    ask_price: float | None = None
    ask_quantity: int = 0


class MarketTradeReceived(DomainEvent):
    """A trade observed on the market."""

    event_type: str = "MarketTradeReceived"
    instrument_id: str
    symbol: str
    price: float
    quantity: int


class MarketSnapshotUpdated(DomainEvent):
    """The latest aggregated market snapshot for an instrument."""

    event_type: str = "MarketSnapshotUpdated"
    instrument_id: str
    symbol: str
    last_price: float | None = None
    bid_price: float | None = None
    ask_price: float | None = None
    volume: int = 0


class OrderBookUpdated(DomainEvent):
    """Level-2 depth-of-market update for an instrument.

    ``bids``/``asks`` carry the best-first price levels as serializable dicts
    with ``price`` (float), ``quantity`` and ``order_count`` keys.
    """

    event_type: str = "OrderBookUpdated"
    instrument_id: str
    symbol: str
    bids: list[dict[str, float | int]] = Field(default_factory=list)
    asks: list[dict[str, float | int]] = Field(default_factory=list)
