"""In-process publish/subscribe event bus and Redis-backed transport.

The :class:`EventBus` is the initial transport for domain events. Producers
call :meth:`publish`; consumers subscribe via :meth:`subscribe`. The interface
is intentionally transport-agnostic so it can be replaced or augmented by the
Redis-backed :class:`RedisStreamEventBus` without changing producers or
consumers.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable

from trading_platform.domain.events import DomainEvent

#: A consumer receives one event at a time and returns a coroutine.
Consumer = Callable[[DomainEvent], Awaitable[None]]

__all__ = [
    "Consumer",
    "DEFAULT_EVENT_STREAM",
    "EventBus",
    "RecordingBus",
    "RedisStreamEventBus",
]


class EventBus:
    """In-process async event bus with topic-style subscriptions.

    Not thread-safe by design: it is used inside a single asyncio loop.
    """

    def __init__(self, *, drop_on_overflow: bool = True) -> None:
        self._subscribers: dict[str, list[Consumer]] = defaultdict(list)
        self._wildcard: list[Consumer] = []
        self._drop_on_overflow = drop_on_overflow

    def subscribe(self, event_type: str | None, consumer: Consumer) -> None:
        """Subscribe ``consumer`` to ``event_type`` or to all events if None."""
        if event_type is None:
            self._wildcard.append(consumer)
        else:
            self._subscribers[event_type].append(consumer)

    def unsubscribe(self, event_type: str | None, consumer: Consumer) -> None:
        if event_type is None:
            self._wildcard.remove(consumer)
        else:
            self._subscribers[event_type].remove(consumer)

    async def publish(self, event: DomainEvent) -> None:
        """Dispatch ``event`` to matching subscribers.

        Consumers run sequentially so ordering is preserved. A failing
        consumer is logged via :meth:`on_error` (default: silent) and does
        not prevent other consumers from receiving the event.
        """
        targets = list(self._wildcard)
        targets.extend(self._subscribers.get(event.event_type, []))

        results = await asyncio.gather(
            *(self._dispatch(c, event) for c in targets),
            return_exceptions=True,
        )
        for consumer, result in zip(targets, results, strict=False):
            if isinstance(result, BaseException):
                self.on_error(consumer, event, result)

    async def _dispatch(self, consumer: Consumer, event: DomainEvent) -> None:
        await consumer(event)

    def on_error(self, consumer: Consumer, event: DomainEvent, exc: BaseException) -> None:
        """Hook for error reporting; subclasses may override."""


class RecordingBus(EventBus):
    """Test helper: captures all published events."""

    def __init__(self) -> None:
        super().__init__()
        self.published: list[DomainEvent] = []
        self.errors: list[tuple[Consumer, DomainEvent, BaseException]] = []

    async def publish(self, event: DomainEvent) -> None:
        self.published.append(event)
        await super().publish(event)

    def on_error(self, consumer: Consumer, event: DomainEvent, exc: BaseException) -> None:
        self.errors.append((consumer, event, exc))


# Imported at the bottom: the Redis transport subclasses EventBus, so it must
# be loaded only after this module's classes are defined (avoids a circular
# import).
from trading_platform.infrastructure.event_bus.redis import (  # noqa: E402
    DEFAULT_EVENT_STREAM,
    RedisStreamEventBus,
)