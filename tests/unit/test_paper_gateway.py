"""Unit tests for the deterministic paper trading gateway."""

from decimal import Decimal

import pytest

from trading_platform.domain.enums import Exchange, InstrumentType, OrderType, Side
from trading_platform.domain.models import Execution, Instrument, OrderRequest
from trading_platform.gateways.base import OrderRejectedError
from trading_platform.gateways.paper import PaperSimulator, PaperTradingGateway, SimulationConfig


def make_request(**overrides) -> OrderRequest:
    instrument = Instrument(
        instrument_id="inst-1",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
        lot_size=25,
    )
    defaults = {
        "client_order_id": "co-1",
        "user_id": "u1",
        "account_id": "acct-1",
        "instrument": instrument,
        "side": Side.BUY,
        "order_type": OrderType.LIMIT,
        "quantity": 100,
        "price": Decimal("100"),
    }
    defaults.update(overrides)
    return OrderRequest(**defaults)


class TestPaperSimulator:
    def test_market_order_fills_at_market_price(self) -> None:
        sim = PaperSimulator(SimulationConfig(market_price=Decimal("120")))
        plan = sim.plan_order(make_request(order_type=OrderType.MARKET, price=None))
        assert plan.rejected is False
        assert len(plan.fills) == 1
        assert plan.fills[0].quantity == 100
        assert plan.fills[0].price == Decimal("120")

    def test_marketable_limit_buy_fills_at_limit(self) -> None:
        sim = PaperSimulator(SimulationConfig(market_price=Decimal("100")))
        plan = sim.plan_order(make_request(price=Decimal("100")))
        assert plan.fills[0].price == Decimal("100")

    def test_buy_limit_below_market_rests(self) -> None:
        sim = PaperSimulator(SimulationConfig(market_price=Decimal("110")))
        plan = sim.plan_order(make_request(price=Decimal("100")))
        assert plan.fills == []

    def test_sell_limit_above_market_rests(self) -> None:
        sim = PaperSimulator(SimulationConfig(market_price=Decimal("100")))
        plan = sim.plan_order(make_request(side=Side.SELL, price=Decimal("110")))
        assert plan.fills == []

    def test_rejection_probability_zero_never_rejects(self) -> None:
        sim = PaperSimulator(SimulationConfig(rejection_probability=0.0, seed=42))
        for _ in range(50):
            plan = sim.plan_order(make_request(client_order_id=f"c{_}", price=Decimal("100")))
            assert plan.rejected is False

    def test_seeded_simulation_is_reproducible(self) -> None:
        config = SimulationConfig(
            partial_fill_probability=1.0, seed=1234, market_price=Decimal("100")
        )
        first = [f.quantity for f in PaperSimulator(config).plan_order(make_request()).fills]
        second = [f.quantity for f in PaperSimulator(config).plan_order(make_request()).fills]
        assert first == second

    def test_partial_fill_splits_quantity(self) -> None:
        sim = PaperSimulator(SimulationConfig(partial_fill_probability=1.0, seed=1))
        plan = sim.plan_order(make_request(quantity=100))
        assert len(plan.fills) == 2
        assert sum(f.quantity for f in plan.fills) == 100

    def test_exchange_order_id_is_sequential(self) -> None:
        sim = PaperSimulator(SimulationConfig(seed=1))
        a = sim.plan_order(make_request(client_order_id="a"))
        b = sim.plan_order(make_request(client_order_id="b"))
        assert a.exchange_order_id == "PAPER-000001"
        assert b.exchange_order_id == "PAPER-000002"


class TestPaperGateway:
    async def test_submit_market_order_delivers_fill(self) -> None:
        gateway = PaperTradingGateway(
            SimulationConfig(market_price=Decimal("120")),
            on_execution=None,
        )
        fills: list[Execution] = []

        async def handler(execution: Execution) -> None:
            fills.append(execution)

        gateway._on_execution = handler
        exchange_id = await gateway.submit_order(
            make_request(order_type=OrderType.MARKET, price=None)
        )
        await gateway.wait_idle()
        assert exchange_id.startswith("PAPER-")
        assert len(fills) == 1
        assert fills[0].quantity == 100
        assert fills[0].price == Decimal("120")

    async def test_rejection_raises_and_no_fill(self) -> None:
        gateway = PaperTradingGateway(SimulationConfig(rejection_probability=1.0, seed=1))
        with pytest.raises(OrderRejectedError):
            await gateway.submit_order(make_request())
        await gateway.wait_idle()
        assert await gateway.get_open_orders() == []

    async def test_cancel_prevents_in_flight_fill(self) -> None:
        gateway = PaperTradingGateway(
            SimulationConfig(fill_latency_ms=50, market_price=Decimal("120"))
        )
        fills: list[Execution] = []

        async def handler(execution: Execution) -> None:
            fills.append(execution)

        gateway._on_execution = handler
        exchange_id = await gateway.submit_order(
            make_request(order_type=OrderType.MARKET, price=None)
        )
        await gateway.cancel_order(exchange_id)
        await gateway.wait_idle()
        assert fills == []

    async def test_non_marketable_order_rests_open(self) -> None:
        gateway = PaperTradingGateway(SimulationConfig(market_price=Decimal("100")))
        exchange_id = await gateway.submit_order(make_request(price=Decimal("50")))
        await gateway.wait_idle()
        assert exchange_id in await gateway.get_open_orders()

    async def test_cancel_removes_from_open_book(self) -> None:
        gateway = PaperTradingGateway(SimulationConfig(market_price=Decimal("100")))
        exchange_id = await gateway.submit_order(make_request(price=Decimal("50")))
        await gateway.cancel_order(exchange_id)
        assert await gateway.get_open_orders() == []

    async def test_modify_updates_open_order(self) -> None:
        gateway = PaperTradingGateway(SimulationConfig(market_price=Decimal("100")))
        exchange_id = await gateway.submit_order(make_request(price=Decimal("50")))
        await gateway.modify_order(exchange_id, quantity=None, price=Decimal("120"))
        await gateway.wait_idle()
        assert exchange_id not in await gateway.get_open_orders()

    async def test_zero_latency_fill_is_immediate(self) -> None:
        gateway = PaperTradingGateway(SimulationConfig(market_price=Decimal("120")))
        fills: list[Execution] = []

        async def handler(execution: Execution) -> None:
            fills.append(execution)

        gateway._on_execution = handler
        await gateway.submit_order(make_request(order_type=OrderType.MARKET, price=None))
        await gateway.wait_idle()
        assert len(fills) == 1

    async def test_partial_fills_deliver_sequentially(self) -> None:
        gateway = PaperTradingGateway(
            SimulationConfig(partial_fill_probability=1.0, seed=1, market_price=Decimal("100"))
        )
        fills: list[Execution] = []

        async def handler(execution: Execution) -> None:
            fills.append(execution)

        gateway._on_execution = handler
        await gateway.submit_order(make_request(quantity=100))
        await gateway.wait_idle()
        assert len(fills) == 2
        assert sum(f.quantity for f in fills) == 100