"""Tests for market-driven paper execution against live bid/ask quotes."""

from decimal import Decimal

from trading_platform.domain.enums import Exchange, InstrumentType, OrderType, Side
from trading_platform.domain.models import Execution, Instrument, OrderRequest
from trading_platform.gateways.paper import PaperSimulator, SimulationConfig
from trading_platform.market_data import MarketDataProvider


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


# bid = 99.95, ask = 100.05, bid_qty = 50, ask_qty = 40
BID = Decimal("99.95")
ASK = Decimal("100.05")
BID_QTY = 50
ASK_QTY = 40


class TestPlanOrderAgainstMarket:
    def setup_method(self) -> None:
        self.sim = PaperSimulator(SimulationConfig())

    def test_market_buy_fills_at_ask(self) -> None:
        plan = self.sim.plan_order_against_market(
            make_request(order_type=OrderType.MARKET, price=None, quantity=ASK_QTY),
            BID,
            ASK,
            BID_QTY,
            ASK_QTY,
        )
        assert plan.rejected is False
        assert len(plan.fills) == 1
        assert plan.fills[0].price == ASK
        assert plan.fills[0].quantity == ASK_QTY

    def test_market_buy_limited_by_ask_quantity(self) -> None:
        plan = self.sim.plan_order_against_market(
            make_request(order_type=OrderType.MARKET, price=None, quantity=500),
            BID,
            ASK,
            BID_QTY,
            ASK_QTY,
        )
        assert len(plan.fills) == 1
        assert plan.fills[0].quantity == ASK_QTY

    def test_market_sell_fills_at_bid(self) -> None:
        plan = self.sim.plan_order_against_market(
            make_request(order_type=OrderType.MARKET, price=None, side=Side.SELL, quantity=BID_QTY),
            BID,
            ASK,
            BID_QTY,
            ASK_QTY,
        )
        assert len(plan.fills) == 1
        assert plan.fills[0].price == BID
        assert plan.fills[0].quantity == BID_QTY

    def test_market_sell_limited_by_bid_quantity(self) -> None:
        plan = self.sim.plan_order_against_market(
            make_request(order_type=OrderType.MARKET, price=None, side=Side.SELL, quantity=500),
            BID,
            ASK,
            BID_QTY,
            ASK_QTY,
        )
        assert len(plan.fills) == 1
        assert plan.fills[0].quantity == BID_QTY

    def test_limit_buy_eligible_when_ask_below_price(self) -> None:
        plan = self.sim.plan_order_against_market(
            make_request(order_type=OrderType.LIMIT, price=Decimal("100.50")),
            BID,
            ASK,
            BID_QTY,
            ASK_QTY,
        )
        assert len(plan.fills) == 1
        assert plan.fills[0].price == ASK

    def test_limit_buy_not_eligible_when_ask_above_price(self) -> None:
        plan = self.sim.plan_order_against_market(
            make_request(order_type=OrderType.LIMIT, price=Decimal("99.90")),
            BID,
            ASK,
            BID_QTY,
            ASK_QTY,
        )
        assert plan.fills == []

    def test_limit_sell_eligible_when_bid_at_or_above_price(self) -> None:
        plan = self.sim.plan_order_against_market(
            make_request(order_type=OrderType.LIMIT, price=Decimal("99.95"), side=Side.SELL),
            BID,
            ASK,
            BID_QTY,
            ASK_QTY,
        )
        assert len(plan.fills) == 1
        assert plan.fills[0].price == BID

    def test_limit_sell_not_eligible_when_bid_below_price(self) -> None:
        plan = self.sim.plan_order_against_market(
            make_request(order_type=OrderType.LIMIT, price=Decimal("100.50"), side=Side.SELL),
            BID,
            ASK,
            BID_QTY,
            ASK_QTY,
        )
        assert plan.fills == []

    def test_limit_buy_partial_by_ask_quantity(self) -> None:
        plan = self.sim.plan_order_against_market(
            make_request(order_type=OrderType.LIMIT, price=Decimal("100.50"), quantity=500),
            BID,
            ASK,
            BID_QTY,
            ASK_QTY,
        )
        assert len(plan.fills) == 1
        assert plan.fills[0].quantity == ASK_QTY


class FakeProvider(MarketDataProvider):
    """Minimal provider returning a fixed quote."""

    def __init__(self, quote) -> None:
        self._quote = quote

    async def get_last_price(self, instrument) -> Decimal:
        return self._quote.bid_price or Decimal("100")

    async def get_volume(self, instrument) -> int:
        return 0

    async def get_quote(self, instrument):
        return self._quote

    async def get_snapshot(self, instrument):
        return None

    async def subscribe(self, consumer) -> None:
        return None

    async def subscribe_market_data(self, instrument) -> None:
        return None


class TestGatewayMarketDriven:
    def test_market_driven_gateway_prices_fill_at_ask(self) -> None:
        from trading_platform.domain.models import Quote
        from trading_platform.gateways.paper import PaperTradingGateway

        quote = Quote(
            instrument_id="inst-1",
            symbol="NIFTY",
            exchange=Exchange.NSE,
            bid_price=BID,
            bid_quantity=BID_QTY,
            ask_price=ASK,
            ask_quantity=ASK_QTY,
        )
        executions: list[Execution] = []

        async def on_execution(execution: Execution) -> None:
            executions.append(execution)

        import asyncio

        async def scenario() -> None:
            gateway = PaperTradingGateway(
                config=SimulationConfig(),
                on_execution=on_execution,
                market_data=FakeProvider(quote),
            )
            order_id = await gateway.submit_order(
                make_request(order_type=OrderType.MARKET, price=None, quantity=ASK_QTY)
            )
            await gateway.wait_idle()
            assert order_id.startswith("PAPER-")

        asyncio.run(scenario())
        assert len(executions) == 1
        assert executions[0].price == ASK
        assert executions[0].quantity == ASK_QTY

    def test_market_driven_gateway_falls_back_without_provider(self) -> None:
        from trading_platform.gateways.paper import PaperTradingGateway

        executions: list[Execution] = []

        async def on_execution(execution: Execution) -> None:
            executions.append(execution)

        import asyncio

        async def scenario() -> None:
            gateway = PaperTradingGateway(
                config=SimulationConfig(),
                on_execution=on_execution,
                market_data=None,
            )
            await gateway.submit_order(
                make_request(order_type=OrderType.LIMIT, price=Decimal("100"))
            )
            await gateway.wait_idle()

        asyncio.run(scenario())
        # Without a provider the reference-price path is used.
        assert len(executions) == 1
        assert executions[0].price == Decimal("100")