"""WebSocket real-time event broadcasting.

Subscribes to the in-process event bus and forwards domain events to
connected clients. Topics mirror the REST resource families: orders,
positions, executions, market-data and level-2 order books.
"""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from trading_platform.api.context import get_context
from trading_platform.domain.events import DomainEvent

router = APIRouter()

#: Map of client topic -> domain event types forwarded on it.
_TOPIC_EVENTS: dict[str, set[str]] = {
    "orders": {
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
    },
    "positions": {"PositionUpdated"},
    "executions": {"OrderPartiallyFilled", "OrderFilled"},
    "market-data": {
        "QuoteUpdated",
        "MarketTradeReceived",
        "MarketSnapshotUpdated",
        "OrderBookUpdated",
    },
    "book": {"OrderBookUpdated"},
}


class ClientConnection:
    """A single connected WebSocket client."""

    def __init__(self, websocket: WebSocket, topic: str) -> None:
        self._websocket = websocket
        self._queue: asyncio.Queue[dict] = asyncio.Queue()

    async def send(self, message: dict) -> None:
        await self._websocket.send_text(json.dumps(message))

    def enqueue(self, event: DomainEvent) -> None:
        message: dict = {
            "event_type": event.event_type,
            "order_id": getattr(event, "order_id", None),
            "occurred_at": event.occurred_at.isoformat(),
            "payload": event.payload,
        }
        for field in (
            "symbol",
            "bid_price",
            "ask_price",
            "bid_quantity",
            "ask_quantity",
            "price",
            "quantity",
            "volume",
            "last_price",
        ):
            if hasattr(event, field):
                message[field] = getattr(event, field)
        for field in ("bids", "asks"):
            if hasattr(event, field):
                message[field] = getattr(event, field)
        self._queue.put_nowait(message)

    async def pump(self) -> None:
        while True:
            message = await self._queue.get()
            await self.send(message)


_connections: dict[str, list[ClientConnection]] = {topic: [] for topic in _TOPIC_EVENTS}


async def _forward(event: DomainEvent) -> None:
    for topic, event_types in _TOPIC_EVENTS.items():
        if event.event_type in event_types:
            for conn in list(_connections[topic]):
                conn.enqueue(event)


@router.websocket("/ws/{topic}")
async def ws_topic(websocket: WebSocket, topic: str) -> None:
    if topic not in _TOPIC_EVENTS:
        await websocket.close(code=4404)
        return

    await websocket.accept()
    conn = ClientConnection(websocket, topic)
    _connections[topic].append(conn)

    pump_task = asyncio.create_task(conn.pump())
    try:
        # Consume inbound pings so the socket stays responsive.
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        _connections[topic].remove(conn)
        pump_task.cancel()


@router.websocket("/ws/book/{symbol}")
async def ws_book(websocket: WebSocket, symbol: str) -> None:
    """Stream level-2 order book updates for a single symbol.

    Clients receive the latest snapshot immediately on connect, then every
    OrderBookUpdated event for that symbol as the market data provider
    ingests new depth. The symbol path is case-insensitive.
    """
    ctx = get_context()
    provider = ctx.extra.get("market_data")
    if provider is None:
        await websocket.close(code=4403)
        return

    await websocket.accept()
    conn = ClientConnection(websocket, "book")
    _connections["book"].append(conn)

    target = symbol.upper()

    async def forward(event: DomainEvent) -> None:
        if (
            event.event_type == "OrderBookUpdated"
            and getattr(event, "symbol", "").upper() == target
        ):
            conn.enqueue(event)

    pump_task = asyncio.create_task(conn.pump())
    await provider.subscribe(forward)
    if hasattr(provider, "get_book_for_symbol"):
        snapshot = await provider.get_book_for_symbol(target)
        if snapshot is not None:
            conn.enqueue(snapshot)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        _connections["book"].remove(conn)
        pump_task.cancel()


async def start_broadcast() -> None:
    """Subscribe the WebSocket broadcaster to domain event sources.

    The OMS publishes order/position/execution events. When a market data
    provider is wired into the context, its events are forwarded too.
    """
    ctx = get_context()
    ctx.oms.subscribe_events(_forward)
    provider = ctx.extra.get("market_data")
    if provider is not None:
        await provider.subscribe(_forward)


def topic_events() -> dict[str, set[str]]:
    return _TOPIC_EVENTS