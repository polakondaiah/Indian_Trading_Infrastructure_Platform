"""Redis-backed persistence: client factories and order event journal.

The order-event journal stores the immutable, append-only event trail for each
order as JSON records in a per-order Redis list, and can replay it back into
``OrderEvent`` objects. This is the durable counterpart to the event stream bus
(:mod:`trading_platform.infrastructure.event_bus.redis`): the bus carries live
events, the journal keeps the per-order history needed to rebuild state after a
restart.

Two client factories are provided: :func:`make_redis_client` returns an
``async`` client (used by the event bus reader/publisher) and
:func:`make_sync_redis_client` returns a synchronous client (used by the
repository, which the OMS drives from its synchronous persistence path).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator

import redis
import redis.asyncio as aioredis
from trading_platform.domain.enums import OrderStatus
from trading_platform.domain.events import OrderEvent

#: Consumer callback: receives one event at a time.
OrderEventConsumer = Callable[[OrderEvent], None]

#: Redis key prefix for the per-order event journal.
ORDER_EVENT_PREFIX = "trading:order-events"


def make_redis_client(redis_url: str) -> aioredis.Redis:
    """Create an async redis client from a URL (for the event bus)."""
    return aioredis.from_url(redis_url, decode_responses=True)


def make_sync_redis_client(redis_url: str) -> redis.Redis:
    """Create a synchronous redis client from a URL (for repositories)."""
    return redis.from_url(redis_url, decode_responses=True)


def _order_event_key(order_id: str) -> str:
    return f"{ORDER_EVENT_PREFIX}:{order_id}"


def _serialize_event(event: OrderEvent) -> str:
    return event.model_dump_json()


def _deserialize_event(raw: str | bytes) -> OrderEvent:
    if isinstance(raw, bytes):
        raw = raw.decode()
    data = json.loads(raw)
    return OrderEvent(
        event_type=data["event_type"],
        event_id=data.get("event_id"),
        order_id=data["order_id"],
        previous_status=(
            OrderStatus(data["previous_status"])
            if data.get("previous_status")
            else None
        ),
        new_status=OrderStatus(data["new_status"]) if data.get("new_status") else None,
        payload=data.get("payload", {}),
        occurred_at=data.get("occurred_at"),
    )


class RedisOrderEventRepository:
    """Append-only order event journal backed by a Redis list.

    Satisfies the :class:`~trading_platform.oms.repositories.base.OrderEventRepository`
    protocol so it can be dropped into the OMS wiring. Replay support is
    exposed through :meth:`iter_for_order` / :meth:`replay_all`.
    """

    def __init__(self, client: redis.Redis) -> None:
        self._client = client

    def add(self, event: OrderEvent) -> None:
        self._client.rpush(_order_event_key(event.order_id), _serialize_event(event))

    def list_for_order(self, order_id: str) -> list[OrderEvent]:
        raw_events = self._client.lrange(_order_event_key(order_id), 0, -1)
        return [_deserialize_event(raw) for raw in raw_events]

    def replay(
        self, consumer: OrderEventConsumer, order_id: str, *, start: int = 0, end: int = -1
    ) -> int:
        """Replay journaled events for an order to ``consumer`` in order.

        Returns the number of events replayed. Useful to rebuild an order's
        view after a restart.
        """
        count = 0
        for event in self.iter_for_order(order_id, start=start, end=end):
            consumer(event)
            count += 1
        return count

    def replay_all(
        self, consumer: OrderEventConsumer, *, start: int = 0, end: int = -1
    ) -> int:
        """Replay every journaled event across all orders to ``consumer``.

        Returns the total number of events replayed, in the order they were
        appended (Redis list order). Lets a fresh process rebuild the full
        order/event history after a restart.
        """
        count = 0
        for event in self.iter_all(start=start, end=end):
            consumer(event)
            count += 1
        return count

    def iter_for_order(
        self, order_id: str, *, start: int = 0, end: int = -1
    ) -> Iterator[OrderEvent]:
        """Yield journaled events for ``order_id`` in append order."""
        raw_events = self._client.lrange(_order_event_key(order_id), start, end)
        for raw in raw_events:
            yield _deserialize_event(raw)

    def iter_all(self, *, start: int = 0, end: int = -1) -> Iterator[OrderEvent]:
        """Yield every journaled event across all orders in append order."""
        for key in sorted(self._client.scan_iter(match=f"{ORDER_EVENT_PREFIX}:*")):
            raw_events = self._client.lrange(key, start, end)
            for raw in raw_events:
                yield _deserialize_event(raw)

    def delete(self, order_id: str) -> None:
        self._client.delete(_order_event_key(order_id))
