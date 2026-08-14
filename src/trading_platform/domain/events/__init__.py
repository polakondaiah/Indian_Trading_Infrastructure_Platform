"""Domain events published by the OMS and consumed by downstream services.

Event payloads are deliberately small and self-describing so that the event
bus can later be swapped for Redis Streams / Kafka without changing producers.
"""

from __future__ import annotations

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
    event_id: str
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
