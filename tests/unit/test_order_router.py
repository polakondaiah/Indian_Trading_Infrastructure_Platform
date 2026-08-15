"""Unit tests for the multi-gateway order router."""

from decimal import Decimal

import pytest

from trading_platform.domain.enums import Exchange, InstrumentType, OrderType, Side
from trading_platform.domain.models import Instrument, OrderRequest
from trading_platform.gateways.base import ExecutionGateway, OrderRejectedError
from trading_platform.gateways.router import NoRouteError, OrderRouter, Route


class StubGateway(ExecutionGateway):
    """A controllable fake gateway that records what it receives."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.submitted: list[OrderRequest] = []
        self.cancelled: list[str] = []
        self.modified: list[tuple[str, int | None, Decimal | None]] = []
        self.handler = None
        self._counter = 0
        self._reject = False

    def set_execution_handler(self, handler) -> None:
        self.handler = handler

    async def submit_order(self, request: OrderRequest) -> str:
        self.submitted.append(request)
        if self._reject:
            raise OrderRejectedError(f"{self.name} rejected")
        self._counter += 1
        return f"{self.name}-{self._counter}"

    async def cancel_order(self, order_id: str) -> None:
        self.cancelled.append(order_id)

    async def modify_order(
        self, order_id: str, *, quantity: int | None, price: Decimal | None
    ) -> None:
        self.modified.append((order_id, quantity, price))

    async def get_open_orders(self) -> list[str]:
        return [f"{self.name}-open"]

    async def get_positions(self) -> dict[str, int]:
        return {f"{self.name}-pos": 1}


def make_request(
    *, exchange: Exchange = Exchange.NSE, symbol: str = "NIFTY", account: str = "acct-1"
) -> OrderRequest:
    return OrderRequest(
        account_id=account,
        user_id="u1",
        instrument=Instrument(
            instrument_id="inst-1",
            exchange=exchange,
            symbol=symbol,
            instrument_type=InstrumentType.FUTURES,
        ),
        side=Side.BUY,
        order_type=OrderType.MARKET,
        quantity=10,
    )


class TestRouting:
    def test_route_matching_exchange(self) -> None:
        nnf = StubGateway("nnf")
        router = OrderRouter()
        router.add_route(Route(name="nnf", gateway=nnf, exchanges={Exchange.NSE}))

        assert router.route_for(make_request(exchange=Exchange.NSE)) is nnf

    def test_route_matching_symbol_and_account(self) -> None:
        paper = StubGateway("paper")
        nnf = StubGateway("nnf")
        router = OrderRouter()
        router.add_route(Route(
            name="nnf",
            gateway=nnf,
            exchanges={Exchange.NSE},
            symbols={"NIFTY"},
            accounts={"acct-1"},
        ))
        router.add_default("paper", paper)

        assert router.route_for(make_request()) is nnf
        assert router.route_for(
            make_request(symbol="BANKNIFTY")
        ) is paper
        assert router.route_for(make_request(account="acct-2")) is paper
        assert router.route_for(
            make_request(exchange=Exchange.BSE)
        ) is paper

    def test_default_route_catches_everything_else(self) -> None:
        paper = StubGateway("paper")
        router = OrderRouter()
        router.add_default("paper", paper)

        assert router.route_for(make_request(exchange=Exchange.BSE)) is paper

    def test_no_route_raises(self) -> None:
        router = OrderRouter()
        router.add_route(Route(name="nnf", gateway=StubGateway("nnf"), exchanges={Exchange.NSE}))
        with pytest.raises(NoRouteError):
            router.route_for(make_request(exchange=Exchange.BSE))

    def test_route_name_reports_winner(self) -> None:
        nnf = StubGateway("nnf")
        paper = StubGateway("paper")
        router = OrderRouter()
        router.add_route(Route(name="nnf", gateway=nnf, exchanges={Exchange.NSE}))
        router.add_default("paper", paper)

        assert router.route_name(make_request()) == "nnf"
        assert router.route_name(make_request(exchange=Exchange.BSE)) == "paper"


class TestDispatch:
    async def test_submit_routes_to_matching_gateway(self) -> None:
        nnf = StubGateway("nnf")
        paper = StubGateway("paper")
        router = OrderRouter()
        router.add_route(Route(name="nnf", gateway=nnf, exchanges={Exchange.NSE}))
        router.add_default("paper", paper)

        exchange_id = await router.submit_order(make_request(exchange=Exchange.NSE))
        assert exchange_id == "nnf-1"
        assert len(nnf.submitted) == 1
        assert paper.submitted == []

    async def test_submit_routes_to_default(self) -> None:
        nnf = StubGateway("nnf")
        paper = StubGateway("paper")
        router = OrderRouter()
        router.add_route(Route(name="nnf", gateway=nnf, exchanges={Exchange.NSE}))
        router.add_default("paper", paper)

        request = make_request(exchange=Exchange.BSE)
        exchange_id = await router.submit_order(request)
        assert exchange_id == "paper-1"
        assert len(paper.submitted) == 1
        assert paper.submitted[0].instrument.exchange is Exchange.BSE

    async def test_cancel_and_modify_follow_the_owner(self) -> None:
        nnf = StubGateway("nnf")
        paper = StubGateway("paper")
        router = OrderRouter()
        router.add_route(Route(name="nnf", gateway=nnf, exchanges={Exchange.NSE}))
        router.add_default("paper", paper)

        nnf_id = await router.submit_order(make_request(exchange=Exchange.NSE))
        paper_id = await router.submit_order(make_request(exchange=Exchange.BSE))

        await router.cancel_order(nnf_id)
        await router.cancel_order(paper_id)
        await router.modify_order(nnf_id, quantity=5, price=Decimal("101"))

        assert nnf.cancelled == [nnf_id]
        assert paper.cancelled == [paper_id]
        assert nnf.modified == [(nnf_id, 5, Decimal("101"))]

    async def test_cancel_without_owner_falls_back_to_default(self) -> None:
        paper = StubGateway("paper")
        router = OrderRouter()
        router.add_default("paper", paper)

        await router.cancel_order("unknown-id")
        assert paper.cancelled == ["unknown-id"]

    async def test_unknown_owner_without_default_raises(self) -> None:
        nnf = StubGateway("nnf")
        router = OrderRouter()
        router.add_route(Route(name="nnf", gateway=nnf, exchanges={Exchange.NSE}))
        with pytest.raises(NoRouteError):
            await router.cancel_order("unknown-id")

    async def test_open_orders_aggregate_across_gateways(self) -> None:
        nnf = StubGateway("nnf")
        paper = StubGateway("paper")
        router = OrderRouter()
        router.add_route(Route(name="nnf", gateway=nnf, exchanges={Exchange.NSE}))
        router.add_default("paper", paper)

        open_orders = await router.get_open_orders()
        assert set(open_orders) == {"nnf-open", "paper-open"}

    async def test_positions_aggregate_across_gateways(self) -> None:
        nnf = StubGateway("nnf")
        paper = StubGateway("paper")
        router = OrderRouter()
        router.add_route(Route(name="nnf", gateway=nnf, exchanges={Exchange.NSE}))
        router.add_default("paper", paper)

        positions = await router.get_positions()
        assert positions == {"nnf-pos": 1, "paper-pos": 1}


class TestExecutionHandler:
    async def test_handler_forwards_to_all_gateways(self) -> None:
        nnf = StubGateway("nnf")
        paper = StubGateway("paper")
        router = OrderRouter()

        async def handler(_execution) -> None:
            return None

        router.set_execution_handler(handler)
        router.add_route(Route(name="nnf", gateway=nnf, exchanges={Exchange.NSE}))
        router.add_default("paper", paper)

        assert nnf.handler is handler
        assert paper.handler is handler

    async def test_handler_reaches_gateways_added_after_set(self) -> None:
        nnf = StubGateway("nnf")
        router = OrderRouter()

        async def handler(_execution) -> None:
            return None

        router.set_execution_handler(handler)
        router.add_route(Route(name="nnf", gateway=nnf, exchanges={Exchange.NSE}))
        assert nnf.handler is handler
