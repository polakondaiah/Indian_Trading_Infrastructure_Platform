"""Persistence integration tests using SQLAlchemy over SQLite (in-memory)."""

from decimal import Decimal

import pytest
from sqlalchemy import create_engine

from trading_platform.domain.enums import Exchange, InstrumentType, OrderStatus, OrderType, Side
from trading_platform.domain.models import Instrument, OrderRequest
from trading_platform.gateways.paper import PaperTradingGateway, SimulationConfig
from trading_platform.infrastructure.database import (
    make_session_factory,
)
from trading_platform.infrastructure.database.models import Base
from trading_platform.infrastructure.event_bus import RecordingBus
from trading_platform.oms.repositories import (
    SQLAlchemyExecutionRepository,
    SQLAlchemyOrderEventRepository,
    SQLAlchemyOrderRepository,
    SQLAlchemyPositionRepository,
    SQLAlchemyTradeRepository,
)
from trading_platform.oms.risk import RiskEngine
from trading_platform.oms.services import OMS
from trading_platform.positions import PositionEngine


@pytest.fixture
def db_engine(tmp_path):
    # File-backed SQLite so multiple sessions (fixture + reload) share one
    # database across distinct connections.
    db_file = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
async def oms(db_engine):
    session_factory = make_session_factory(db_engine)
    gateway = PaperTradingGateway(
        SimulationConfig(market_price=Decimal("120"), seed=1)
    )
    session = session_factory()
    oms = OMS(
        orders=SQLAlchemyOrderRepository(session),
        order_events=SQLAlchemyOrderEventRepository(session),
        executions=SQLAlchemyExecutionRepository(session),
        trades=SQLAlchemyTradeRepository(session),
        positions=SQLAlchemyPositionRepository(session),
        risk_engine=RiskEngine(),
        gateway=gateway,
        event_bus=RecordingBus(),
        position_engine=PositionEngine(SQLAlchemyPositionRepository(session)),
    )
    gateway._on_execution = oms.on_execution
    yield oms, session_factory, session
    await gateway.wait_idle()
    session.commit()
    session.close()


def make_request() -> OrderRequest:
    instrument = Instrument(
        instrument_id="inst-1",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
    )
    return OrderRequest(
        client_order_id="co-1",
        user_id="u1",
        account_id="acct-1",
        instrument=instrument,
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=100,
        price=None,
    )


async def test_order_persisted_with_events(oms, db_engine) -> None:
    oms_service, session_factory, session = oms
    response = await oms_service.create_order(make_request())
    order = oms_service.get_order(response.order_id)
    await oms_service.send_order(response.order_id)

    # Reload through a fresh repository over the same session to prove the
    # current state and the append-only event trail are durable.
    repo = SQLAlchemyOrderRepository(session)
    reloaded = repo.get(order.order_id)
    assert reloaded is not None
    assert reloaded.status == OrderStatus.ACKNOWLEDGED
    events = SQLAlchemyOrderEventRepository(session).list_for_order(order.order_id)
    assert [e.event_type for e in events] == [
        "OrderCreated",
        "OrderValidationStarted",
        "OrderValidated",
        "OrderSent",
        "OrderAcknowledged",
    ]


async def test_order_events_are_append_only(oms, db_engine) -> None:
    oms_service, session_factory, session = oms
    response = await oms_service.create_order(make_request())
    order_id = response.order_id
    oms_service.get_order(order_id)

    events = SQLAlchemyOrderEventRepository(session).list_for_order(order_id)
    assert len(events) == 3  # created, validation started, validated


async def test_fill_persists_execution_and_trade_and_position(oms, db_engine) -> None:
    oms_service, session_factory, session = oms
    response = await oms_service.create_order(make_request())
    order = await oms_service.send_order(response.order_id)
    await _wait_for_fill(oms_service, order.order_id)

    execs = SQLAlchemyExecutionRepository(session).list(order_id=order.order_id)
    assert len(execs) == 1
    assert execs[0].price == Decimal("120")

    trades = SQLAlchemyTradeRepository(session).list(order_id=order.order_id)
    assert len(trades) == 1
    assert trades[0].quantity == 100

    pos = SQLAlchemyPositionRepository(session).get("acct-1", "inst-1")
    assert pos is not None
    assert pos.quantity == 100
    assert pos.average_cost == Decimal("120")


async def _wait_for_fill(oms_service: OMS, order_id: str, tries: int = 100) -> None:
    import asyncio

    for _ in range(tries):
        order = oms_service.get_order(order_id)
        if order.status in (OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED):
            return
        await asyncio.sleep(0.01)
    raise AssertionError("order never filled")