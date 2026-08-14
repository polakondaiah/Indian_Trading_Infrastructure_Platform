"""Unit tests for the in-process event bus."""

import asyncio

from trading_platform.domain.events import OrderEvent
from trading_platform.infrastructure.event_bus import RecordingBus


async def test_subscribe_and_dispatch() -> None:
    bus = RecordingBus()
    received: list[OrderEvent] = []

    async def handler(event: OrderEvent) -> None:
        received.append(event)

    bus.subscribe("OrderAcknowledged", handler)
    event = OrderEvent(
        event_type="OrderAcknowledged",
        event_id="e1",
        order_id="o1",
        previous_status="SENT",
        new_status="ACKNOWLEDGED",
    )
    await bus.publish(event)
    assert received == [event]


async def test_wildcard_subscription() -> None:
    bus = RecordingBus()
    received: list[str] = []

    async def handler(event: OrderEvent) -> None:
        received.append(event.event_type)

    bus.subscribe(None, handler)
    await bus.publish(
        OrderEvent(
            event_type="OrderFilled",
            event_id="e1",
            order_id="o1",
            previous_status="PARTIALLY_FILLED",
            new_status="FILLED",
        )
    )
    await bus.publish(
        OrderEvent(
            event_type="OrderCancelled",
            event_id="e2",
            order_id="o2",
            previous_status="PENDING_CANCEL",
            new_status="CANCELLED",
        )
    )
    assert received == ["OrderFilled", "OrderCancelled"]


async def test_consumer_error_does_not_block_others() -> None:
    bus = RecordingBus()

    async def bad(_: OrderEvent) -> None:
        raise RuntimeError("boom")

    got = []

    async def good(event: OrderEvent) -> None:
        got.append(event.event_type)

    bus.subscribe("OrderAcknowledged", bad)
    bus.subscribe("OrderAcknowledged", good)

    await bus.publish(
        OrderEvent(
            event_type="OrderAcknowledged",
            event_id="e1",
            order_id="o1",
            previous_status="SENT",
            new_status="ACKNOWLEDGED",
        )
    )
    assert got == ["OrderAcknowledged"]
    assert len(bus.errors) == 1


async def test_unsubscribe() -> None:
    bus = RecordingBus()
    received: list[str] = []

    async def handler(event: OrderEvent) -> None:
        received.append(event.event_type)

    bus.subscribe("OrderAcknowledged", handler)
    bus.unsubscribe("OrderAcknowledged", handler)

    await bus.publish(
        OrderEvent(
            event_type="OrderAcknowledged",
            event_id="e1",
            order_id="o1",
            previous_status="SENT",
            new_status="ACKNOWLEDGED",
        )
    )
    assert received == []


async def test_no_subscribers_is_noop() -> None:
    bus = RecordingBus()
    await bus.publish(
        OrderEvent(
            event_type="OrderAcknowledged",
            event_id="e1",
            order_id="o1",
            previous_status="SENT",
            new_status="ACKNOWLEDGED",
        )
    )
    assert bus.published[0].event_type == "OrderAcknowledged"


async def test_publish_preserves_order_across_consumers() -> None:
    bus = RecordingBus()
    seen: list[str] = []

    async def first(event: OrderEvent) -> None:
        await asyncio.sleep(0)
        seen.append(f"first:{event.event_id}")

    async def second(event: OrderEvent) -> None:
        await asyncio.sleep(0.01)
        seen.append(f"second:{event.event_id}")

    bus.subscribe("OrderAcknowledged", first)
    bus.subscribe("OrderAcknowledged", second)

    await bus.publish(
        OrderEvent(
            event_type="OrderAcknowledged",
            event_id="e1",
            order_id="o1",
            previous_status="SENT",
            new_status="ACKNOWLEDGED",
        )
    )
    await bus.publish(
        OrderEvent(
            event_type="OrderAcknowledged",
            event_id="e2",
            order_id="o2",
            previous_status="SENT",
            new_status="ACKNOWLEDGED",
        )
    )
    assert seen == [
        "first:e1",
        "second:e1",
        "first:e2",
        "second:e2",
    ]