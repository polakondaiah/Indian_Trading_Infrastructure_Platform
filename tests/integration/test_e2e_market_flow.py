"""End-to-end flow: market data -> paper execution -> OMS -> position mark."""

import asyncio
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from trading_platform.application.market_service import build_market_provider
from trading_platform.application.services import build_context
from trading_platform.config import Settings
from trading_platform.domain.enums import Exchange, InstrumentType, OrderType, Side
from trading_platform.domain.models import Instrument, OrderRequest
from trading_platform.gateways.paper import PaperTradingGateway, SimulationConfig
from trading_platform.infrastructure.event_bus import RecordingBus
from trading_platform.main import app
from trading_platform.market_data import SimulatedMarketDataProvider
from trading_platform.oms.repositories import (
    InMemoryExecutionRepository,
    InMemoryOrderEventRepository,
    InMemoryOrderRepository,
    InMemoryPositionRepository,
    InMemoryTradeRepository,
)
from trading_platform.oms.risk import RiskEngine
from trading_platform.oms.services import OMS
from trading_platform.positions import PositionEngine


def make_instrument() -> Instrument:
    return Instrument(
        instrument_id="inst-nifty",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
        lot_size=25,
    )


def make_request(quantity: int = 100, **overrides) -> OrderRequest:
    defaults = {
        "client_order_id": "co-e2e-1",
        "user_id": "u1",
        "account_id": "acct-1",
        "instrument": make_instrument(),
        "side": Side.BUY,
        "order_type": OrderType.MARKET,
        "quantity": quantity,
        "price": None,
    }
    defaults.update(overrides)
    return OrderRequest(**defaults)


async def _wait_for_terminal(oms: OMS, order_id: str, tries: int = 200) -> None:
    for _ in range(tries):
        order = oms.get_order(order_id)
        if order.status.value in ("FILLED", "CANCELLED", "REJECTED"):
            return
        await asyncio.sleep(0.01)
    raise AssertionError("order never reached terminal state")


class TestMarketDrivenE2E:
    async def test_market_order_fills_against_provider_quote(self) -> None:
        provider = SimulatedMarketDataProvider(
            instruments=[make_instrument()], seed=3, reference_price=Decimal("100")
        )
        provider.simulate_step()
        quote = await provider.get_quote(make_instrument())
        assert quote is not None and quote.ask_price is not None

        gateway = PaperTradingGateway(
            SimulationConfig(partial_fill_probability=0.0, seed=1),
            market_data=provider,
        )
        oms = OMS(
            orders=InMemoryOrderRepository(),
            order_events=InMemoryOrderEventRepository(),
            executions=InMemoryExecutionRepository(),
            trades=InMemoryTradeRepository(),
            positions=InMemoryPositionRepository(),
            risk_engine=RiskEngine(),
            gateway=gateway,
            event_bus=RecordingBus(),
            position_engine=PositionEngine(InMemoryPositionRepository()),
        )
        gateway._on_execution = oms.on_execution

        response = await oms.create_order(make_request(quantity=100))
        order = await oms.send_order(response.order_id)
        await _wait_for_terminal(oms, order.order_id)
        await gateway.wait_idle()

        order = oms.get_order(order.order_id)
        assert order.status.value == "FILLED"
        assert order.filled_quantity == 100
        assert order.average_fill_price == quote.ask_price

        position = oms._position_engine.get_position("acct-1", "inst-nifty")
        assert position is not None
        assert position.quantity == 100
        assert position.average_cost == quote.ask_price

    async def test_mark_to_market_updates_position_pnl(self) -> None:
        provider = SimulatedMarketDataProvider(
            instruments=[make_instrument()], seed=3, reference_price=Decimal("100")
        )
        provider.simulate_step()
        gateway = PaperTradingGateway(
            SimulationConfig(partial_fill_probability=0.0, seed=1),
            market_data=provider,
        )
        position_engine = PositionEngine(InMemoryPositionRepository())
        oms = OMS(
            orders=InMemoryOrderRepository(),
            order_events=InMemoryOrderEventRepository(),
            executions=InMemoryExecutionRepository(),
            trades=InMemoryTradeRepository(),
            positions=InMemoryPositionRepository(),
            risk_engine=RiskEngine(),
            gateway=gateway,
            event_bus=RecordingBus(),
            position_engine=position_engine,
        )
        gateway._on_execution = oms.on_execution

        response = await oms.create_order(make_request(quantity=100))
        order = await oms.send_order(response.order_id)
        await _wait_for_terminal(oms, order.order_id)
        await gateway.wait_idle()

        # Advance the market and mark the open position to the new price.
        provider.simulate_step()
        quote = await provider.get_quote(make_instrument())
        assert quote is not None and quote.bid_price is not None
        position_engine.update_market_price("acct-1", "inst-nifty", quote.bid_price)

        position = position_engine.get_position("acct-1", "inst-nifty")
        assert position is not None
        assert position.last_price == quote.bid_price
        assert position.unrealized_pnl == (
            quote.bid_price - position.average_cost
        ) * position.quantity

    async def test_limit_order_waits_when_quote_unfavorable(self) -> None:
        provider = SimulatedMarketDataProvider(
            instruments=[make_instrument()], seed=3, reference_price=Decimal("100")
        )
        provider.simulate_step()
        quote = await provider.get_quote(make_instrument())
        assert quote is not None and quote.ask_price is not None
        low_limit = quote.ask_price - Decimal("10")

        gateway = PaperTradingGateway(
            SimulationConfig(partial_fill_probability=0.0, seed=1),
            market_data=provider,
        )
        oms = OMS(
            orders=InMemoryOrderRepository(),
            order_events=InMemoryOrderEventRepository(),
            executions=InMemoryExecutionRepository(),
            trades=InMemoryTradeRepository(),
            positions=InMemoryPositionRepository(),
            risk_engine=RiskEngine(),
            gateway=gateway,
            event_bus=RecordingBus(),
            position_engine=PositionEngine(InMemoryPositionRepository()),
        )
        gateway._on_execution = oms.on_execution

        response = await oms.create_order(
            make_request(order_type=OrderType.LIMIT, price=low_limit)
        )
        order = await oms.send_order(response.order_id)
        await gateway.wait_idle()

        order = oms.get_order(order.order_id)
        # Ineligible limit order stays open with zero fills.
        assert order.filled_quantity == 0
        assert order.status.value in ("OPEN", "ACKNOWLEDGED", "SENT")


class TestMarketDataAPIEndToEnd:
    @pytest.fixture
    def client(self):
        provider = build_market_provider(Settings(sim_seed=2, market_price="100"))
        context = build_context(
            Settings(partial_fill_probability=0.0), market_data=provider
        )
        context.extra["market_data"] = provider
        with TestClient(app) as test_client:
            yield test_client, provider

    def test_snapshot_available_through_api(self, client) -> None:
        test_client, provider = client
        provider.simulate_step()
        resp = test_client.get("/api/market-data/NIFTY/snapshot")
        assert resp.status_code == 200
        assert float(resp.json()["last_price"]) > 0

    def test_order_creates_position_visible_via_api(self, client) -> None:
        test_client, provider = client
        resp = test_client.post(
            "/api/orders",
            json={
                "client_order_id": "co-api-e2e",
                "user_id": "user-1",
                "account_id": "acct-1",
                "instrument": {
                    "instrument_id": "inst-nifty",
                    "exchange": "NSE",
                    "symbol": "NIFTY",
                    "instrument_type": "FUTURES",
                    "lot_size": 25,
                },
                "side": "BUY",
                "order_type": "MARKET",
                "quantity": 10,
                "price": None,
            },
        )
        assert resp.status_code == 200
        _order_id = resp.json()["order_id"]

        import time

        positions = {}
        for _ in range(50):
            positions_resp = test_client.get("/api/positions")
            assert positions_resp.status_code == 200
            positions = {
                p["instrument_id"]: p
                for p in positions_resp.json()
                if p["instrument_id"] == "inst-nifty"
            }
            if positions:
                break
            time.sleep(0.02)

        assert positions, "position never appeared after order"
        position = positions["inst-nifty"]
        assert position["quantity"] == 10
        assert position["unrealized_pnl"] is not None