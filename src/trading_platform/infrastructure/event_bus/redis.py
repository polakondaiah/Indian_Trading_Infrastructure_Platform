"""Redis Streams-backed event bus with a durable journal and replay.

The :class:`RedisStreamEventBus` extends the in-process
:class:`~.EventBus`, so it is a drop-in for producers and consumers. Each
published event is serialised and appended to a Redis stream (the durable
journal). A background reader forwards entries produced by *other* processes
to local subscribers, giving cross-process fan-out. ``replay`` re-delivers the
whole journal to a consumer, which is how a restarted process rebuilds state
or a new terminal catches up.

Redis availability is optional: if the server is unreachable ``publish`` still
delivers to local subscribers (in-process behaviour) and the reader retries
silently, so the platform keeps working without Redis.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any, cast, get_args

import redis
import redis.asyncio as aioredis

from trading_platform.domain.events import (
    DomainEvent,
    ExecutionEvent,
    MarketSnapshotUpdated,
    MarketTradeReceived,
    OrderBookUpdated,
    OrderEvent,
    OrderEventType,
    PositionEvent,
    PositionUpdated,
    QuoteUpdated,
)
from trading_platform.infrastructure.event_bus import EventBus

logger = logging.getLogger(__name__)

#: Default Redis stream that backs the durable event journal.
DEFAULT_EVENT_STREAM = "trading:events"

#: Maximum number of recently-published event ids tracked to avoid the reader
#: re-delivering events this process already dispatched locally.
_PUBLISHED_ID_WINDOW = 10_000

#: Map event_type -> DomainEvent subclass used to deserialise journal entries.
def _build_registry() -> dict[str, type[DomainEvent]]:
    registry: dict[str, type[DomainEvent]] = {}
    for order_type in get_args(OrderEventType):
        registry[order_type] = OrderEvent
    for cls in (
        ExecutionEvent,
        PositionEvent,
        PositionUpdated,
        QuoteUpdated,
        MarketTradeReceived,
        MarketSnapshotUpdated,
        OrderBookUpdated,
    ):
        event_type = cls.model_fields["event_type"].default
        if isinstance(event_type, str):
            registry[event_type] = cls
    return registry


_EVENT_REGISTRY = _build_registry()

#: Consumer callback signature; identical to ``EventBus.Consumer``.
Consumer = Callable[[DomainEvent], Awaitable[None]]


def _serialize(event: DomainEvent) -> dict[str, str]:
    return {"event_type": event.event_type, "json": event.model_dump_json()}


def _deserialize(fields: dict[str, Any]) -> DomainEvent | None:
    # Redis may hand back byte keys/values (e.g. decode_responses=False).
    if isinstance(fields, dict):
        fields = {k.decode() if isinstance(k, bytes) else k: v for k, v in fields.items()}
    event_type = fields.get("event_type", "")
    raw_json = fields.get("json", "")
    if isinstance(event_type, bytes):
        event_type = event_type.decode()
    if isinstance(raw_json, bytes):
        raw_json = raw_json.decode()
    model = _EVENT_REGISTRY.get(event_type)
    if model is None:
        logger.warning("no event model registered for type %r", event_type)
        return None
    try:
        return model.model_validate_json(raw_json)
    except (KeyError, ValueError):
        logger.exception("failed to deserialise journal entry")
        return None


class RedisStreamEventBus(EventBus):
    """Redis Streams event bus: durable journal + cross-process fan-out.

    Extends :class:`~.EventBus` so ``subscribe``/``unsubscribe``/``on_error``
    are inherited unchanged. ``publish`` additionally appends the serialised
    event to the stream and a background reader delivers entries created by
    other processes to local subscribers.

    Parameters
    ----------
    client:
        An async redis client. When omitted one is created from ``redis_url``.
        If the URL is also ``None`` the bus is constructed but never reaches
        Redis (it degrades to a plain in-process bus).
    stream:
        Stream key that stores the journal.
    """

    def __init__(
        self,
        client: aioredis.Redis | None = None,
        *,
        redis_url: str | None = None,
        stream: str = DEFAULT_EVENT_STREAM,
    ) -> None:
        super().__init__()
        self._client = client or (
            aioredis.from_url(redis_url, decode_responses=True)
            if redis_url is not None
            else None
        )
        self._redis_url = redis_url
        self._stream = stream
        self._published_ids: deque[str] = deque(maxlen=_PUBLISHED_ID_WINDOW)
        self._published_set: set[str] = set()
        self._reader_task: asyncio.Task[None] | None = None
        self._reader_ready = asyncio.Event()
        self._last_id = "$"

    # ------------------------------------------------------------- accessors

    @property
    def client(self) -> aioredis.Redis | None:
        """The underlying async redis client (``None`` when unavailable)."""
        return self._client

    @property
    def stream(self) -> str:
        return self._stream

    # ------------------------------------------------------------- lifecycle

    async def start(self) -> None:
        """Ensure the background reader is running (idempotent).

        Returns once the reader has issued its first blocking read, so events
        published immediately after ``start`` are not missed.
        """
        if self._reader_task is not None or self._client is None:
            return
        self._reader_ready = asyncio.Event()
        self._reader_task = asyncio.create_task(self._read_loop())
        self._reader_task.add_done_callback(self._reader_finished)
        await self._reader_ready.wait()

    async def stop(self) -> None:
        """Cancel the background reader and release the client."""
        task = self._reader_task
        self._reader_task = None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _reader_finished(self, task: asyncio.Task[None]) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.warning("redis event bus reader stopped: %s", exc)

    async def _read_loop(self) -> None:
        while self._reader_task is not None:
            if self._client is None:
                return
            try:
                self._reader_ready.set()
                entries = await self._client.xread(
                    {self._stream: self._last_id},
                    count=100,
                    block=1000,
                )
                for entry in entries or []:
                    items = cast(
                        "list[tuple[str, dict[str, Any]]] | None", entry[1]
                    )
                    if items is None:
                        continue
                    for entry_id, fields in items:
                        self._last_id = entry_id
                        event = _deserialize(fields)
                        if event is None:
                            continue
                        if event.event_id in self._published_set:
                            continue  # already dispatched locally on publish
                        await super().publish(event)
            except (TimeoutError, ConnectionError, OSError, redis.RedisError):
                await asyncio.sleep(1.0)  # Redis down: retry silently
            except Exception:
                logger.exception("redis event bus reader error")
                await asyncio.sleep(1.0)

    # ------------------------------------------------------------- interface

    async def publish(self, event: DomainEvent) -> None:
        """Append ``event`` to the journal (best-effort) and deliver locally."""
        self._published_ids.append(event.event_id)
        self._published_set.add(event.event_id)
        if self._client is not None:
            try:
                await self._client.xadd(
                    self._stream,
                    cast(
                        "dict[bytes | bytearray | memoryview | str | int | float, "
                        "bytes | bytearray | memoryview | str | int | float]",
                        _serialize(event),
                    ),
                    maxlen=1_000_000,
                )
            except (ConnectionError, OSError, redis.RedisError):
                logger.warning("redis unavailable; delivering event in-process only")
        await super().publish(event)

    async def replay(
        self,
        consumer: Callable[[DomainEvent], Awaitable[None]],
        *,
        start: str = "0",
        end: str = "+",
    ) -> int:
        """Re-deliver journal entries in order to ``consumer``.

        Returns the number of events replayed. Used to rebuild state after a
        restart or to catch a new terminal up on history.
        """
        if self._client is None:
            return 0
        count = 0
        try:
            entries = await self._client.xrange(self._stream, min=start, max=end)
        except (ConnectionError, OSError, redis.RedisError):
            return 0
        for entry in entries or []:
            fields = cast("dict[str, Any]", entry[1])
            event = _deserialize(fields)
            if event is None:
                continue
            await consumer(event)
            count += 1
        return count
