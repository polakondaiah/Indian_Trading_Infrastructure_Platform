"""Integration test: OMS drives an order lifecycle over the loopback NNF
adapter with zero OMS source changes.

The OMS treats the NNF adapter exactly like any other ExecutionGateway:
create -> send -> acknowledged with the exchange id; gateway rejection marks
the order rejected. Confirmations from the loopback exchange flow through the
adapter's submit/cancel/modify calls and drive the existing OMS transitions.
"""

from decimal import Decimal

import pytest

from trading_platform.domain.enums import Exchange, InstrumentType, OrderStatus, OrderType, Side
from trading_platform.domain.models import Instrument, OrderRequest, RiskLimit
from trading_platform.gateways.nnf import FakeExchangeServer, LoopbackTransport, NNFAdapter
from trading_platform.infrastructure.event_bus import RecordingBus
from trading_platform.oms.repositories import (
    InMemoryExecutionRepository,
    InMemoryOrderEventRepository,
    InMemoryOrderRepository,
    InMemoryPositionRepository,
    InMemoryTradeRepository,
)
from trading_platform.oms.risk import RiskEngine
from trading_platform.oms.services import OMS


def make_request(**overrides) -> OrderRequest:
    instrument = Instrument(
        instrument_id="inst-nifty",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
        lot_size=75,
    )
    defaults = {
        "client_order_id": "co-1",
        "user_id": "u1",
        "account_id": "acct-1",
        "instrument": instrument,
        "side": Side.BUY,
        "order_type": OrderType.LIMIT,
        "quantity": 75,
        "price": Decimal("120.00"),
    }
    defaults.update(overrides)
    return OrderRequest(**defaults)


def build_oms_with(adapter: NNFAdapter) -> OMS:
    orders = InMemoryOrderRepository()
    events = InMemoryOrderEventRepository()
    executions = InMemoryExecutionRepository()
    trades = InMemoryTradeRepository()
    positions = InMemoryPositionRepository()
    return OMS(
        orders=orders,
        order_events=events,
        executions=executions,
        trades=trades,
        positions=positions,
        risk_engine=RiskEngine(),
        gateway=adapter,
        event_bus=RecordingBus(),
        risk_limits={
            "acct-1": RiskLimit(
                account_id="acct-1",
                max_order_quantity=1000,
                max_order_notional=Decimal("100000"),
            )
        },
    )


@pytest.fixture
async def nnf_oms():
    server = FakeExchangeServer()
    await server.start()
    transport = LoopbackTransport(port=server.bound_port)
    await transport.connect()
    adapter = NNFAdapter(transport=transport, password="Neat@FO1")
    await adapter.connect()
    oms = build_oms_with(adapter)
    yield oms, adapter, server
    await adapter.disconnect()
    await server.close()


class TestOMSLoopbackNNF:
    async def test_order_lifecycle_over_loopback(self, nnf_oms) -> None:
        oms, adapter, server = nnf_oms
        response = await oms.create_order(make_request())
        assert response.accepted is True
        order = await oms.send_order(response.order_id)
        assert order.status == OrderStatus.ACKNOWLEDGED
        assert order.exchange_order_id == "NNF-0000000001"
        assert server.order_state(1) is not None
        assert server.order_state(1).remaining == 75

    async def test_gateway_rejection_marks_order_rejected(self, nnf_oms) -> None:
        oms, adapter, server = nnf_oms
        server.reject_order_entries = True
        response = await oms.create_order(make_request())
        order = await oms.send_order(response.order_id)
        assert order.status == OrderStatus.REJECTED

    async def test_cancel_through_oms(self, nnf_oms) -> None:
        oms, adapter, server = nnf_oms
        response = await oms.create_order(make_request())
        order = await oms.send_order(response.order_id)
        order = await oms.cancel_order(response.order_id)
        assert order.status == OrderStatus.CANCELLED
        assert server.order_state(1).cancelled is True

    async def test_cancel_reject_leaves_order_unchanged(self, nnf_oms) -> None:
        oms, adapter, server = nnf_oms
        response = await oms.create_order(make_request())
        await oms.send_order(response.order_id)
        # Cancel once to mark cancelled, then the second cancel is rejected.
        await oms.cancel_order(response.order_id)
        with pytest.raises(Exception):
            await oms.cancel_order(response.order_id)