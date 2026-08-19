"""Composition root: wires the OMS, gateway, repositories and event bus.

A simple in-process container keeps global wiring out of components. The API
layer receives an ``AppContext`` via the dependency in ``api.context``.

When ``settings.use_persistent_storage`` is enabled the OMS runs on SQLAlchemy
repositories backed by ``settings.database_url`` (Postgres or SQLite) with
seeded development data. The default remains in-memory repositories.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable

from trading_platform.api.context import AppContext, set_context
from trading_platform.config import Settings
from trading_platform.domain.enums import (
    Exchange,
    ExecutionAlgorithmType,
    InstrumentType,
)
from trading_platform.domain.events import PositionUpdated
from trading_platform.domain.models import Position
from trading_platform.execution.algorithms import build_algorithm
from trading_platform.execution.services import ExecutionEngine
from trading_platform.gateways.base import ExecutionGateway
from trading_platform.gateways.nnf import (
    FakeExchangeServer,
    LiveNnfAdapter,
    LiveNnfConfig,
    LoopbackTransport,
    NNFAdapter,
)
from trading_platform.gateways.paper import PaperTradingGateway, SimulationConfig
from trading_platform.gateways.router import OrderRouter, Route
from trading_platform.gateways.session import SessionManager, SessionPolicy
from trading_platform.infrastructure.database import (
    init_db,
    make_engine,
    make_session_factory,
)
from trading_platform.infrastructure.event_bus import EventBus, RedisStreamEventBus
from trading_platform.market_data import MarketDataProvider
from trading_platform.oms.repositories import (
    ExecutionRepository,
    InMemoryExecutionRepository,
    InMemoryOrderEventRepository,
    InMemoryOrderRepository,
    InMemoryPositionRepository,
    InMemoryTradeRepository,
    OrderEventRepository,
    OrderRepository,
    PositionRepository,
    SQLAlchemyExecutionRepository,
    SQLAlchemyOrderEventRepository,
    SQLAlchemyOrderRepository,
    SQLAlchemyPositionRepository,
    SQLAlchemyTradeRepository,
    TradeRepository,
)
from trading_platform.oms.risk import RiskEngine, RiskLimit
from trading_platform.oms.services import OMS
from trading_platform.positions import PositionEngine


def _position_publisher(
    event_bus: EventBus,
) -> Callable[[Position], None]:
    """Build a position-on-update callback that publishes to the event bus.

    A ``PositionUpdated`` domain event is emitted on every position change or
    mark-to-market so terminals and future consumers observe live P&L. The
    OMS/persistence path is untouched; this is purely an event notification.
    """

    def publish(position: Position) -> None:
        import asyncio

        event = PositionUpdated(
            account_id=position.account_id,
            instrument_id=position.instrument_id,
            symbol=position.symbol,
            quantity=position.quantity,
            average_cost=float(position.average_cost),
            unrealized_pnl=float(position.unrealized_pnl),
            last_price=float(position.last_price) if position.last_price is not None else None,
        )
        # No running loop (e.g. sync test context): drop the live event.
        with contextlib.suppress(RuntimeError):
            asyncio.get_running_loop().create_task(event_bus.publish(event))

    return publish


def _compose_app_context(
    settings: Settings,
    market_data: MarketDataProvider | None,
    gateway: ExecutionGateway,
    wire_execution: Callable[[OMS], None],
    resources: dict[str, object] | None = None,
) -> AppContext:
    """Build the shared OMS/repository/execution wiring around a gateway.

    ``wire_execution`` connects the gateway's execution callback to the OMS
    once the OMS exists; ``resources`` are extra lifecycle handles stored on
    the context (e.g. the NNF loopback server/transport) for teardown.
    """
    if settings.use_redis_bus:
        event_bus: EventBus | RedisStreamEventBus = RedisStreamEventBus(
            redis_url=settings.redis_url
        )
    else:
        event_bus = EventBus()

    if settings.use_persistent_storage:
        engine = make_engine(settings.database_url)
        init_db(engine)
        session_factory = make_session_factory(engine)
        session = session_factory()
        orders: OrderRepository = SQLAlchemyOrderRepository(session)
        order_events: OrderEventRepository = SQLAlchemyOrderEventRepository(session)
        executions: ExecutionRepository = SQLAlchemyExecutionRepository(session)
        trades: TradeRepository = SQLAlchemyTradeRepository(session)
        positions: PositionRepository = SQLAlchemyPositionRepository(session)
    else:
        session = None
        orders = InMemoryOrderRepository()
        order_events = InMemoryOrderEventRepository()
        executions = InMemoryExecutionRepository()
        trades = InMemoryTradeRepository()
        positions = InMemoryPositionRepository()

    position_engine = PositionEngine(positions, on_update=_position_publisher(event_bus))

    oms = OMS(
        orders=orders,
        order_events=order_events,
        executions=executions,
        trades=trades,
        positions=positions,
        risk_engine=RiskEngine(),
        gateway=gateway,
        event_bus=event_bus,
        position_engine=position_engine,
        default_risk_limit=_default_risk_limit(settings),
    )
    wire_execution(oms)

    execution_engine = ExecutionEngine(
        oms,
        build_algorithm(ExecutionAlgorithmType.TWAP),
        market_data=market_data,
    )

    extra: dict[str, object] = {"session": session, "market_data": market_data}
    if resources is not None:
        extra.update(resources)
    if settings.use_redis_bus:
        extra["redis_bus"] = event_bus

    return AppContext(
        oms=oms,
        position_engine=position_engine,
        execution_engine=execution_engine,
        extra=extra,
    )


def build_context(
    settings: Settings,
    market_data: MarketDataProvider | None = None,
) -> AppContext:
    gateway = PaperTradingGateway(
        SimulationConfig(
            ack_latency_ms=settings.ack_latency_ms,
            fill_latency_ms=settings.fill_latency_ms,
            partial_fill_probability=settings.partial_fill_probability,
            rejection_probability=settings.rejection_probability,
            market_price=settings.market_price,
            seed=settings.sim_seed,
        ),
        market_data=market_data,
    )
    context = _compose_app_context(
        settings,
        market_data,
        gateway,
        lambda oms: gateway.set_execution_handler(oms.on_execution),
    )
    set_context(context)
    return context


async def build_router_context(
    settings: Settings,
    market_data: MarketDataProvider | None = None,
) -> AppContext:
    """Compose the app context over multiple gateways via an :class:`OrderRouter`.

    Routes NSE/NSE_FUTURES orders to the loopback NNF adapter and every other
    order to the paper gateway. Demonstrates the multi-gateway routing layer
    end to end: the OMS still talks to a single ``ExecutionGateway`` (the
    router) while individual orders flow to the correct backend.
    """
    paper = PaperTradingGateway(
        SimulationConfig(
            ack_latency_ms=settings.ack_latency_ms,
            fill_latency_ms=settings.fill_latency_ms,
            partial_fill_probability=settings.partial_fill_probability,
            rejection_probability=settings.rejection_probability,
            market_price=settings.market_price,
            seed=settings.sim_seed,
        ),
        market_data=market_data,
    )
    server = FakeExchangeServer()
    transport: LoopbackTransport | None = None
    adapter: NNFAdapter | None = None
    session_manager: SessionManager | None = None
    try:
        await server.start()
        transport = LoopbackTransport(port=server.bound_port)
        await transport.connect()
        adapter = await _build_nnf_adapter(settings, server, transport)
        server.auto_fill = settings.nnf_auto_fill
        session_manager = await _maybe_wrap_session(settings, adapter)
    except BaseException:
        await _teardown_partial(server, transport, adapter, session_manager)
        raise

    gateway = session_manager if session_manager is not None else adapter
    router = OrderRouter()
    router.add_route(Route(
        name="nnf",
        gateway=gateway,
        exchanges={Exchange.NSE},
        instrument_types={InstrumentType.FUTURES},
    ))
    router.add_default("paper", paper)

    try:
        context = _compose_app_context(
            settings,
            market_data,
            router,
            lambda oms: router.set_execution_handler(oms.on_execution),
            {
                "nnf_server": server,
                "nnf_transport": transport,
                "nnf_adapter": adapter,
                "nnf_session_manager": session_manager,
                "order_router": router,
            },
        )
    except BaseException:
        await _teardown_partial(server, transport, adapter, session_manager)
        raise

    set_context(context)
    return context


async def build_nnf_context(
    settings: Settings,
    market_data: MarketDataProvider | None = None,
) -> AppContext:
    """Compose the app context over the loopback NNF gateway.

    Startup order is failure-safe: start the FakeExchangeServer, connect the
    LoopbackTransport, sign on the NNFAdapter, then build the shared context
    and register the public execution handler. Any partially-started resource
    is torn down before re-raising.
    """
    server = FakeExchangeServer()
    transport: LoopbackTransport | None = None
    adapter: NNFAdapter | None = None
    session_manager: SessionManager | None = None
    try:
        await server.start()
        transport = LoopbackTransport(port=server.bound_port)
        await transport.connect()
        adapter = await _build_nnf_adapter(settings, server, transport)
        server.auto_fill = settings.nnf_auto_fill
        session_manager = await _maybe_wrap_session(settings, adapter)
    except BaseException:
        await _teardown_partial(server, transport, adapter, session_manager)
        raise

    gateway = session_manager if session_manager is not None else adapter
    try:
        context = _compose_app_context(
            settings,
            market_data,
            gateway,
            lambda oms: gateway.set_execution_handler(oms.on_execution),
            {
                "nnf_server": server,
                "nnf_transport": transport,
                "nnf_adapter": adapter,
                "nnf_session_manager": session_manager,
            },
        )
    except BaseException:
        await _teardown_partial(server, transport, adapter, session_manager)
        raise

    set_context(context)
    return context


async def build_live_nnf_context(
    settings: Settings,
    market_data: MarketDataProvider | None = None,
) -> AppContext:
    """Compose the app context over the live NNF direct interface.

    Connects a :class:`LiveNnfAdapter` to the configured gateway-router
    endpoint and performs the full Chapter 11 box login (GR, secure-box
    registration, box sign-on) plus user logon. Requires real credentials and
    network reachability to the exchange endpoint.
    """
    adapter: LiveNnfAdapter | None = None
    session_manager: SessionManager | None = None
    try:
        config = LiveNnfConfig(
            gr_host=settings.nnf_gr_host,
            gr_port=settings.nnf_gr_port,
            box_id=settings.nnf_box_id,
            broker_id=settings.nnf_broker_id,
            user_id=settings.nnf_user_id,
            password=settings.nnf_password,
            new_encryption=settings.nnf_new_encryption,
            gateway_host=settings.nnf_gateway_host,
            gateway_port=settings.nnf_gateway_port,
        )
        heartbeat = (
            settings.nnf_heartbeat_interval_seconds
            if settings.nnf_session_manager
            else None
        )
        adapter = LiveNnfAdapter(config=config, heartbeat_interval_seconds=heartbeat)
        await adapter.connect()
        session_manager = await _maybe_wrap_session(settings, adapter)
    except BaseException:
        if adapter is not None:
            with contextlib.suppress(Exception):
                await adapter.disconnect()
        raise

    gateway = session_manager if session_manager is not None else adapter
    try:
        context = _compose_app_context(
            settings,
            market_data,
            gateway,
            lambda oms: gateway.set_execution_handler(oms.on_execution),
            {
                "nnf_adapter": adapter,
                "nnf_session_manager": session_manager,
            },
        )
    except BaseException:
        with contextlib.suppress(Exception):
            await adapter.disconnect()
        raise

    set_context(context)
    return context


async def _build_nnf_adapter(
    settings: Settings,
    server: FakeExchangeServer,
    transport: LoopbackTransport,
) -> NNFAdapter:
    """Create a connected NNFAdapter for the given loopback transport.

    When heartbeats are enabled the adapter sends periodic NNF HEARTBEAT
    (23506) frames so its ``last_activity`` stays fresh (the loopback server
    echoes them); this drives SessionManager liveness detection.
    """
    heartbeat = (
        settings.nnf_heartbeat_interval_seconds
        if settings.nnf_session_manager
        else None
    )

    async def transport_factory() -> LoopbackTransport:
        new_transport = LoopbackTransport(port=server.bound_port)
        await new_transport.connect()
        return new_transport

    adapter = NNFAdapter(
        transport=transport,
        transport_factory=transport_factory,
        user_id=settings.nnf_user_id,
        password=settings.nnf_password,
        broker_id=settings.nnf_broker_id,
        heartbeat_interval_seconds=heartbeat,
    )
    await adapter.connect()
    return adapter


async def _maybe_wrap_session(
    settings: Settings,
    adapter: NNFAdapter,
) -> SessionManager | None:
    """Wrap the NNF adapter in a SessionManager when configured."""
    if not settings.nnf_session_manager:
        return None

    async def session_factory() -> NNFAdapter:
        # The adapter re-signs on itself via reconnect(); the factory is only
        # used when the adapter has no active session to revive.
        return adapter

    manager = SessionManager(
        session_factory,
        policy=SessionPolicy(
            check_interval_seconds=0.2,
            heartbeat_timeout_seconds=settings.nnf_heartbeat_interval_seconds * 3,
        ),
    )
    await manager.start()
    return manager


async def shutdown_nnf_resources(context: AppContext) -> None:
    """Gracefully stop the loopback NNF resources owned by the context.

    Ownership order: disconnect/sign-off the adapter (which cancels its
    background pump and closes the loopback transport), stop any session
    manager, then close the transport (idempotent) and finally stop the
    FakeExchangeServer.
    """
    adapter = context.extra.get("nnf_adapter")
    transport = context.extra.get("nnf_transport")
    server = context.extra.get("nnf_server")
    session_manager = context.extra.get("nnf_session_manager")
    if session_manager is not None:
        await session_manager.stop()
    if adapter is not None:
        await adapter.disconnect()
    if transport is not None:
        await transport.close()
    if server is not None:
        await server.close()


async def _teardown_partial(
    server: FakeExchangeServer,
    transport: LoopbackTransport | None,
    adapter: NNFAdapter | LiveNnfAdapter | None,
    session_manager: SessionManager | None = None,
) -> None:
    """Tear down whatever was started during a failed NNF startup."""
    if session_manager is not None:
        with contextlib.suppress(Exception):
            await session_manager.stop()
    if adapter is not None:
        with contextlib.suppress(Exception):
            await adapter.disconnect()
    if transport is not None:
        with contextlib.suppress(Exception):
            await transport.close()
    with contextlib.suppress(Exception):
        await server.close()


def _default_risk_limit(settings: Settings) -> RiskLimit | None:
    """Build the default per-account RiskLimit from configured settings.

    Returns None when no risk setting is configured so the OMS falls back to
    an unrestricted default for the account.
    """
    configured = {
        settings.risk_max_order_quantity,
        settings.risk_max_order_notional,
        settings.risk_max_open_orders,
        settings.risk_max_daily_traded_notional,
        settings.risk_max_daily_loss,
    }
    if all(value is None for value in configured):
        return None
    return RiskLimit(
        account_id="default",
        max_order_quantity=settings.risk_max_order_quantity,
        max_order_notional=settings.risk_max_order_notional,
        max_open_orders=settings.risk_max_open_orders,
        max_daily_traded_notional=settings.risk_max_daily_traded_notional,
        max_daily_loss=settings.risk_max_daily_loss,
    )