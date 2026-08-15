"""Integration tests: Redis bus + journal wired into the OMS and app.

Runs the composition root with ``use_redis_bus=True`` over fakeredis and proves
the durable journal captures every published domain event, replay re-delivers
it, and the event stream survives a "restart" (a fresh bus instance reading the
same stream). Also proves the graceful-fallback path: when Redis is
unreachable the platform still operates (local in-process delivery).
"""

import asyncio

import fakeredis.aioredis

from trading_platform.api.context import reset_context, set_context
from trading_platform.application.services import _compose_app_context, _position_publisher
from trading_platform.config import Settings
from trading_platform.domain.events import PositionUpdated
from trading_platform.gateways.paper import PaperTradingGateway, SimulationConfig
from trading_platform.infrastructure.event_bus import DEFAULT_EVENT_STREAM, RedisStreamEventBus


def build_context_with_redis(redis_url: str):
    """Compose the app context over a Redis event bus using a paper gateway."""
    settings = Settings(
        use_redis_bus=True,
        redis_url=redis_url,
        partial_fill_probability=0.0,
        market_price="120",
    )
    gateway = PaperTradingGateway(
        SimulationConfig(
            market_price=settings.market_price,
            seed=1,
            partial_fill_probability=0.0,
        )
    )
    context = _compose_app_context(
        settings,
        None,
        gateway,
        lambda oms: gateway.set_execution_handler(oms.on_execution),
    )
    set_context(context)
    return context, gateway


class TestRedisBusAppWiring:
    async def test_context_wires_redis_bus(self) -> None:
        try:
            context, _gateway = build_context_with_redis(
                "redis://localhost:6379/0"
            )
            # The wiring passes the redis_url through; the bus owns its client.
            bus = context.extra["redis_bus"]
            assert isinstance(bus, RedisStreamEventBus)
            assert bus.client is not None
            assert bus.stream == DEFAULT_EVENT_STREAM
        finally:
            reset_context()

    async def test_oms_events_flow_through_bus_and_journal(self) -> None:
        server = fakeredis.aioredis.FakeServer()
        reader = fakeredis.aioredis.FakeRedis(server=server)

        settings = Settings(
            use_redis_bus=True,
            partial_fill_probability=0.0,
            market_price="120",
        )
        gateway = PaperTradingGateway(SimulationConfig(market_price=settings.market_price, seed=1))
        context = _compose_app_context(
            settings, None, gateway, lambda oms: gateway.set_execution_handler(oms.on_execution)
        )
        bus = context.extra["redis_bus"]
        # Point the bus's client at our fakeredis server so a separate reader
        # process can observe the journaled events.
        bus._client = reader
        collected: list[str] = []

        async def consumer(event) -> None:
            collected.append(event.event_type)

        reader_bus = RedisStreamEventBus(client=reader)
        reader_bus.subscribe(None, consumer)
        await reader_bus.start()
        try:
            # Drive an order through the OMS; OrderCreated is published on the
            # bus and journaled to the stream.
            from trading_platform.domain.enums import Exchange, InstrumentType, OrderType, Side
            from trading_platform.domain.models import Instrument, OrderRequest

            request = OrderRequest(
                client_order_id="co-redis-1",
                user_id="u1",
                account_id="acct-1",
                instrument=Instrument(
                    instrument_id="inst-1",
                    exchange=Exchange.NSE,
                    symbol="NIFTY",
                    instrument_type=InstrumentType.FUTURES,
                ),
                side=Side.BUY,
                order_type=OrderType.MARKET,
                quantity=10,
                price=None,
            )
            response = await context.oms.create_order(request)
            assert response.accepted is True

            # The journaled OrderCreated event is visible to the reader bus.
            for _ in range(100):
                if collected:
                    break
                await asyncio.sleep(0.01)
            assert "OrderCreated" in collected

            # Replay the journal through the reader bus and count.
            replayed: list[str] = []

            async def replay_consumer(event) -> None:
                replayed.append(event.event_type)

            count = await reader_bus.replay(replay_consumer)
            assert count == 1
            assert replayed == ["OrderCreated"]
        finally:
            await reader_bus.stop()
            reset_context()

    async def test_position_events_journaled(self) -> None:
        client = fakeredis.aioredis.FakeRedis()
        context, _gateway = build_context_with_redis("redis://localhost:6379/0")
        bus = context.extra["redis_bus"]
        bus._client = client
        try:
            publisher = _position_publisher(bus)
            publisher(
                PositionUpdated(
                    account_id="acct-1",
                    instrument_id="inst-1",
                    symbol="NIFTY",
                    quantity=75,
                    average_cost=120.0,
                    unrealized_pnl=0.0,
                    last_price=120.0,
                )
            )
            await asyncio.sleep(0.1)
            length = await client.xlen(DEFAULT_EVENT_STREAM)
            assert length >= 1
        finally:
            reset_context()


class TestRedisFallback:
    async def test_context_without_redis_uses_in_process_bus(self) -> None:
        context, _gateway = build_context_with_redis("redis://localhost:6379/0")
        try:
            bus = context.extra["redis_bus"]
            # Without a reachable Redis the bus still exists (constructed from
            # the url) and publish degrades to local-only delivery.
            received: list[str] = []

            async def consumer(event) -> None:
                received.append(event.event_type)

            bus.subscribe("OrderCreated", consumer)
            from trading_platform.domain.events import OrderEvent

            await bus.publish(
                OrderEvent(
                    event_type="OrderCreated",
                    event_id="e1",
                    order_id="o1",
                    previous_status=None,
                    new_status=None,
                )
            )
            assert received == ["OrderCreated"]
        finally:
            reset_context()
