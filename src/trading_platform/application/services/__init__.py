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
from trading_platform.domain.enums import ExecutionAlgorithmType
from trading_platform.domain.events import PositionUpdated
from trading_platform.domain.models import Position
from trading_platform.execution.algorithms import build_algorithm
from trading_platform.execution.services import ExecutionEngine
from trading_platform.gateways.paper import PaperTradingGateway, SimulationConfig
from trading_platform.infrastructure.database import (
    init_db,
    make_engine,
    make_session_factory,
)
from trading_platform.infrastructure.event_bus import EventBus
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
from trading_platform.oms.risk import RiskEngine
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


def build_context(
    settings: Settings,
    market_data: MarketDataProvider | None = None,
) -> AppContext:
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
    )
    gateway._on_execution = oms.on_execution

    execution_engine = ExecutionEngine(
        oms,
        build_algorithm(ExecutionAlgorithmType.TWAP),
        market_data=market_data,
    )

    context = AppContext(
        oms=oms,
        position_engine=position_engine,
        execution_engine=execution_engine,
        extra={"session": session, "market_data": market_data},
    )
    set_context(context)
    return context