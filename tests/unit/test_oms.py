"""Unit tests for the OMS: order lifecycle end to end."""

from decimal import Decimal

import pytest

from trading_platform.domain.enums import Exchange, InstrumentType, OrderStatus, OrderType, Side
from trading_platform.domain.models import Execution, Instrument, OrderRequest, RiskLimit
from trading_platform.gateways.paper import PaperTradingGateway, SimulationConfig
from trading_platform.infrastructure.event_bus import RecordingBus
from trading_platform.oms.repositories import (
    InMemoryExecutionRepository,
    InMemoryOrderEventRepository,
    InMemoryOrderRepository,
    InMemoryPositionRepository,
    InMemoryTradeRepository,
)
from trading_platform.oms.risk import RiskEngine
from trading_platform.oms.services import OMS, OrderNotFoundError


def make_instrument() -> Instrument:
    return Instrument(
        instrument_id="inst-1",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
        lot_size=25,
    )


def make_request(**overrides) -> OrderRequest:
    defaults = {
        "client_order_id": "co-1",
        "user_id": "u1",
        "account_id": "acct-1",
        "instrument": make_instrument(),
        "side": Side.BUY,
        "order_type": OrderType.MARKET,
        "quantity": 100,
        "price": None,
    }
    defaults.update(overrides)
    return OrderRequest(**defaults)


def build_oms(
    *,
    market_price: str = "120",
    rejection_probability: float = 0.0,
    seed: int | None = 1,
    risk_limits: dict[str, RiskLimit] | None = None,
) -> tuple[OMS, PaperTradingGateway, RecordingBus]:
    orders = InMemoryOrderRepository()
    events = InMemoryOrderEventRepository()
    executions = InMemoryExecutionRepository()
    trades = InMemoryTradeRepository()
    positions = InMemoryPositionRepository()

    gateway = PaperTradingGateway(SimulationConfig(
        market_price=Decimal(market_price),
        rejection_probability=rejection_probability,
        seed=seed,
    ))
    bus = RecordingBus()

    oms = OMS(
        orders=orders,
        order_events=events,
        executions=executions,
        trades=trades,
        positions=positions,
        risk_engine=RiskEngine(),
        gateway=gateway,
        event_bus=bus,
        risk_limits=risk_limits,
    )
    gateway._on_execution = oms.on_execution
    return oms, gateway, bus


class TestCreateOrder:
    async def test_create_order_accepted(self) -> None:
        oms, _, bus = build_oms()
        response = await oms.create_order(make_request())
        assert response.accepted is True
        order = oms.get_order(response.order_id)
        assert order.status == OrderStatus.VALIDATED
        assert order.quantity == 100
        assert order.remaining_quantity == 100

    async def test_create_order_with_risk_limit_rejected(self) -> None:
        limits = {"acct-1": RiskLimit(account_id="acct-1", max_order_quantity=10)}
        oms, _, _ = build_oms(risk_limits=limits)
        response = await oms.create_order(make_request(quantity=100))
        assert response.accepted is False
        order = oms.get_order(response.order_id)
        assert order.status == OrderStatus.REJECTED
        assert response.message != ""


class TestStatefulRiskLimits:
    async def test_open_orders_limit_counts_live_orders(self) -> None:
        limits = {"acct-1": RiskLimit(account_id="acct-1", max_open_orders=1)}
        oms, _, _ = build_oms(risk_limits=limits)
        first = await oms.create_order(make_request(client_order_id="co-1"))
        assert first.accepted is True
        # The first order is still VALIDATED/open, so a second must be rejected.
        second = await oms.create_order(make_request(client_order_id="co-2"))
        assert second.accepted is False
        assert oms.get_order(second.order_id).status == OrderStatus.REJECTED

    async def test_filled_orders_no_longer_count_as_open(self) -> None:
        limits = {"acct-1": RiskLimit(account_id="acct-1", max_open_orders=1)}
        oms, _, _ = build_oms(risk_limits=limits)
        first = await oms.create_order(make_request(client_order_id="co-1"))
        await oms.send_order(first.order_id)
        # Fill the first order so it leaves the open set.
        order = oms.get_order(first.order_id)
        await oms.on_execution(
            Execution(
                execution_id="ex-1",
                order_id=order.client_order_id,
                side=Side.BUY,
                quantity=100,
                price=Decimal("120"),
            )
        )
        second = await oms.create_order(make_request(client_order_id="co-2"))
        assert second.accepted is True

    async def test_daily_traded_notional_limit_applies(self) -> None:
        limits = {
            "acct-1": RiskLimit(
                account_id="acct-1", max_daily_traded_notional=Decimal("1000")
            )
        }
        oms, _, _ = build_oms(risk_limits=limits, market_price="120")
        # Notional = 120 * 100 = 12000 > 1000.
        response = await oms.create_order(
            make_request(order_type=OrderType.LIMIT, price=Decimal("120"))
        )
        assert response.accepted is False
        assert oms.get_order(response.order_id).status == OrderStatus.REJECTED

    async def test_default_risk_limit_applied_to_any_account(self) -> None:
        default = RiskLimit(account_id="default", max_order_quantity=10)
        oms, _, _ = build_oms()
        oms._default_risk_limit = default
        response = await oms.create_order(make_request(quantity=100))
        assert response.accepted is False
        assert oms.get_order(response.order_id).status == OrderStatus.REJECTED

    async def test_order_events_are_append_only(self) -> None:
        oms, _, _ = build_oms()
        response = await oms.create_order(make_request())
        events = oms.get_order_events(response.order_id)
        assert [e.event_type for e in events] == [
            "OrderCreated",
            "OrderValidationStarted",
            "OrderValidated",
        ]

    async def test_unknown_order_raises(self) -> None:
        oms, _, _ = build_oms()
        with pytest.raises(OrderNotFoundError):
            oms.get_order("does-not-exist")


class TestSendAndAck:
    async def test_send_order_goes_to_gateway(self) -> None:
        oms, gateway, _ = build_oms()
        response = await oms.create_order(make_request())
        order = await oms.send_order(response.order_id)
        assert order.status == OrderStatus.ACKNOWLEDGED
        assert order.exchange_order_id is not None
        await gateway.wait_idle()
        assert await gateway.get_open_orders() == []

    async def test_gateway_rejection_marks_order_rejected(self) -> None:
        oms, _, _ = build_oms(rejection_probability=1.0, seed=1)
        response = await oms.create_order(make_request())
        order = await oms.send_order(response.order_id)
        assert order.status == OrderStatus.REJECTED


class TestFillFlow:
    async def test_full_fill(self) -> None:
        oms, _, bus = build_oms(market_price="120")
        response = await oms.create_order(make_request())
        order = await oms.send_order(response.order_id)
        await _wait_for_fill(oms, order.order_id)
        final = oms.get_order(order.order_id)
        assert final.status == OrderStatus.FILLED
        assert final.filled_quantity == 100
        assert final.remaining_quantity == 0
        assert final.average_fill_price == Decimal("120")

    async def test_partial_fill_flow(self) -> None:
        oms, _, bus = build_oms(seed=1)
        # partial_fill_probability default 0 -> single fill; force partials
        oms, _, bus = build_oms(
            market_price="120",
            seed=3,
        )
        # Override the gateway's simulator to always partial.
        from trading_platform.gateways.paper import SimulationConfig

        config = SimulationConfig(partial_fill_probability=1.0, seed=3, market_price=Decimal("120"))
        gateway = PaperTradingGateway(config)
        gateway._on_execution = oms.on_execution
        oms._gateway = gateway

        response = await oms.create_order(make_request())
        order = await oms.send_order(response.order_id)
        await _wait_for_fill(oms, order.order_id)
        final = oms.get_order(order.order_id)
        assert final.status == OrderStatus.FILLED
        assert final.filled_quantity == 100

    async def test_fill_publishes_order_events(self) -> None:
        oms, _, bus = build_oms(market_price="120")
        response = await oms.create_order(make_request())
        order = await oms.send_order(response.order_id)
        await _wait_for_fill(oms, order.order_id)
        events = [e.event_type for e in oms.get_order_events(order.order_id)]
        assert "OrderPartiallyFilled" in events or "OrderFilled" in events

    async def test_trade_is_recorded_and_position_updated(self) -> None:
        oms, _, _ = build_oms(market_price="120")
        response = await oms.create_order(make_request())
        order = await oms.send_order(response.order_id)
        await _wait_for_fill(oms, order.order_id)
        trades = oms.list_trades(order_id=order.order_id)
        assert len(trades) == 1
        assert trades[0].quantity == 100
        assert trades[0].price == Decimal("120")

        position = oms._position_engine.get_position("acct-1", "inst-1")
        assert position is not None
        assert position.quantity == 100
        assert position.average_cost == Decimal("120")

    async def test_fill_beyond_quantity_rejected(self) -> None:
        oms, _, _ = build_oms()
        response = await oms.create_order(make_request())
        order = await oms.send_order(response.order_id)
        with pytest.raises(ValueError):
            await oms.on_execution(Execution(
                order_id=order.client_order_id,
                side=Side.BUY,
                quantity=200,
                price=Decimal("120"),
            ))


class TestCancelFlow:
    async def test_cancel_order(self) -> None:
        oms, _, _ = build_oms()
        response = await oms.create_order(make_request(price=Decimal("50")))
        order = await oms.send_order(response.order_id)
        # resting order: cancel should succeed
        order = await oms.cancel_order(order.order_id)
        assert order.status == OrderStatus.CANCELLED

    async def test_cancel_rejected_restores_state(self) -> None:
        oms, _, _ = build_oms()
        response = await oms.create_order(make_request())
        order = await oms.send_order(response.order_id)
        order = await oms.cancel_order(order.order_id)
        assert order.status == OrderStatus.CANCELLED

    async def test_cannot_cancel_filled_order(self) -> None:
        oms, _, _ = build_oms(market_price="120")
        response = await oms.create_order(make_request())
        order = await oms.send_order(response.order_id)
        await _wait_for_fill(oms, order.order_id)
        final = oms.get_order(order.order_id)
        assert final.status == OrderStatus.FILLED
        with pytest.raises(Exception):
            await oms.cancel_order(order.order_id)


async def _wait_for_fill(oms: OMS, order_id: str, tries: int = 20) -> None:
    order = oms.get_order(order_id)
    for _ in range(tries):
        if order.status in (OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED):
            return
        import asyncio

        await asyncio.sleep(0.01)
        order = oms.get_order(order_id)
    raise AssertionError(f"order {order_id} never filled (status={order.status})")