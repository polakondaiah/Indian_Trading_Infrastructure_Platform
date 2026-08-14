"""WebSocket real-time event broadcasting.

Subscribes to the in-process event bus and forwards domain events to
connected clients. Topics mirror the REST resource families: orders,
positions and executions.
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
}


class ClientConnection:
    """A single connected WebSocket client."""

    def __init__(self, websocket: WebSocket, topic: str) -> None:
        self._websocket = websocket
        self._queue: asyncio.Queue[dict] = asyncio.Queue()

    async def send(self, message: dict) -> None:
        await self._websocket.send_text(json.dumps(message))

    def enqueue(self, event: DomainEvent) -> None:
        self._queue.put_nowait(
            {
                "event_type": event.event_type,
                "order_id": getattr(event, "order_id", None),
                "occurred_at": event.occurred_at.isoformat(),
                "payload": event.payload,
            }
        )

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


async def start_broadcast() -> None:
    """Subscribe the WebSocket broadcaster to the event bus."""
    ctx = get_context()
    ctx.oms.subscribe_events(_forward)


def topic_events() -> dict[str, set[str]]:
    return _TOPIC_EVENTS