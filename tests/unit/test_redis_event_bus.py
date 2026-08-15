"""Unit tests for the Redis-backed event bus and order event journal.

Uses ``fakeredis`` so the full Redis surface (streams, lists, scan) is
exercised without a live server. Covers the durable journal, cross-process
fan-out through the reader, replay, and graceful fallback when Redis is
unavailable.
"""

import asyncio

import fakeredis.aioredis
import pytest

from trading_platform.domain.events import OrderEvent, PositionUpdated
from trading_platform.infrastructure.event_bus import DEFAULT_EVENT_STREAM, RedisStreamEventBus
from trading_platform.infrastructure.redis import (
    RedisOrderEventRepository,
    make_sync_redis_client,
)


def make_order_event(event_type: str, order_id: str) -> OrderEvent:
    return OrderEvent(
        event_type=event_type,
        event_id=f"evt-{event_type}-{order_id}",
        order_id=order_id,
        previous_status=None,
        new_status=None,
        payload={"order_id": order_id},
    )


@pytest.fixture
def redis_client():
    client = fakeredis.aioredis.FakeRedis()
    yield client
    import asyncio as _asyncio

    _asyncio.run(client.aclose())


class TestRedisStreamEventBus:
    async def test_publish_dispatches_to_local_subscriber(self, redis_client) -> None:
        bus = RedisStreamEventBus(client=redis_client)
        received: list[OrderEvent] = []

        async def handler(event: OrderEvent) -> None:
            received.append(event)

        bus.subscribe("OrderCreated", handler)
        event = make_order_event("OrderCreated", "o1")
        await bus.publish(event)
        assert received == [event]

    async def test_wildcard_subscription(self, redis_client) -> None:
        bus = RedisStreamEventBus(client=redis_client)
        received: list[str] = []

        async def handler(event: OrderEvent) -> None:
            received.append(event.event_type)

        bus.subscribe(None, handler)
        await bus.publish(make_order_event("OrderCreated", "o1"))
        await bus.publish(make_order_event("OrderFilled", "o1"))
        assert received == ["OrderCreated", "OrderFilled"]

    async def test_publish_appends_to_journal(self, redis_client) -> None:
        bus = RedisStreamEventBus(client=redis_client)
        await bus.publish(make_order_event("OrderCreated", "o1"))
        length = await redis_client.xlen(DEFAULT_EVENT_STREAM)
        assert length == 1

    async def test_reader_forwards_events_from_other_process(self, redis_client) -> None:
        # Two bus instances share the same stream, simulating two processes.
        producer = RedisStreamEventBus(client=redis_client)
        consumer = RedisStreamEventBus(client=redis_client)
        received: list[OrderEvent] = []

        async def handler(event: OrderEvent) -> None:
            received.append(event)

        consumer.subscribe("OrderCreated", handler)
        await consumer.start()
        try:
            await producer.publish(make_order_event("OrderCreated", "o1"))
            # Give the blocking XREAD reader a moment to pick the entry up.
            for _ in range(100):
                if received:
                    break
                await asyncio.sleep(0.01)
            assert [e.event_id for e in received] == ["evt-OrderCreated-o1"]
        finally:
            await consumer.stop()

    async def test_reader_skips_own_events(self, redis_client) -> None:
        bus = RedisStreamEventBus(client=redis_client)
        received: list[str] = []

        async def handler(event: OrderEvent) -> None:
            received.append(event.event_type)

        bus.subscribe(None, handler)
        await bus.start()
        try:
            await bus.publish(make_order_event("OrderCreated", "o1"))
            await asyncio.sleep(0.05)
            # Published locally exactly once; the reader must not echo it.
            assert received == ["OrderCreated"]
        finally:
            await bus.stop()

    async def test_replay_redelivers_journal_in_order(self, redis_client) -> None:
        bus = RedisStreamEventBus(client=redis_client)
        await bus.publish(make_order_event("OrderCreated", "o1"))
        await bus.publish(make_order_event("OrderValidated", "o1"))
        await bus.publish(make_order_event("OrderSent", "o1"))

        replayed: list[str] = []

        async def handler(event: OrderEvent) -> None:
            replayed.append(event.event_type)

        count = await bus.replay(handler)
        assert count == 3
        assert replayed == ["OrderCreated", "OrderValidated", "OrderSent"]

    async def test_publish_falls_back_when_redis_down(self) -> None:
        # A closed client simulates an unreachable Redis server.
        client = fakeredis.aioredis.FakeRedis()
        await client.aclose()
        bus = RedisStreamEventBus(client=client)
        received: list[str] = []

        async def handler(event: OrderEvent) -> None:
            received.append(event.event_type)

        bus.subscribe("OrderCreated", handler)
        await bus.publish(make_order_event("OrderCreated", "o1"))
        assert received == ["OrderCreated"]

    async def test_position_event_round_trip(self, redis_client) -> None:
        bus = RedisStreamEventBus(client=redis_client)
        received: list[PositionUpdated] = []

        async def handler(event: PositionUpdated) -> None:
            received.append(event)

        bus.subscribe("PositionUpdated", handler)
        event = PositionUpdated(
            event_id="pos-1",
            account_id="acct-1",
            instrument_id="inst-1",
            symbol="NIFTY",
            quantity=75,
            average_cost=120.0,
            unrealized_pnl=0.0,
            last_price=120.0,
        )
        await bus.publish(event)
        assert received == [event]


class TestRedisOrderEventRepository:
    def test_append_and_list_in_order(self) -> None:
        repo = RedisOrderEventRepository(client=fakeredis.FakeRedis())
        events = [
            make_order_event("OrderCreated", "o1"),
            make_order_event("OrderValidated", "o1"),
            make_order_event("OrderSent", "o1"),
        ]
        for event in events:
            repo.add(event)
        assert repo.list_for_order("o1") == events

    def test_replay_all_across_orders(self) -> None:
        repo = RedisOrderEventRepository(client=fakeredis.FakeRedis())
        repo.add(make_order_event("OrderCreated", "o1"))
        repo.add(make_order_event("OrderValidated", "o1"))
        repo.add(make_order_event("OrderCreated", "o2"))

        replayed: list[tuple[str, str]] = []

        def handler(event: OrderEvent) -> None:
            replayed.append((event.order_id, event.event_type))

        count = repo.replay_all(handler)
        assert count == 3
        assert replayed == [
            ("o1", "OrderCreated"),
            ("o1", "OrderValidated"),
            ("o2", "OrderCreated"),
        ]

    def test_delete_removes_journal(self) -> None:
        repo = RedisOrderEventRepository(client=fakeredis.FakeRedis())
        repo.add(make_order_event("OrderCreated", "o1"))
        assert repo.list_for_order("o1")
        repo.delete("o1")
        assert repo.list_for_order("o1") == []

    def test_make_sync_redis_client(self) -> None:
        client = make_sync_redis_client("redis://localhost:6379/0")
        assert client is not None
        client.close()
