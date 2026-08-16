"""Unit tests for the pre-trade risk engine."""

from decimal import Decimal

from trading_platform.domain.enums import Exchange, InstrumentType, OrderType, Side
from trading_platform.domain.models import Order, RiskLimit
from trading_platform.oms.risk import (
    AllowedExchangesCheck,
    MaxDailyLossCheck,
    MaxDailyTradedNotionalCheck,
    MaxOpenOrdersCheck,
    MaxOrderQuantityCheck,
    RiskContext,
    RiskDecision,
    RiskEngine,
    TradingSessionCheck,
)


def make_order(**overrides) -> Order:
    defaults = {
        "client_order_id": "co-1",
        "user_id": "user-1",
        "account_id": "acct-1",
        "exchange": Exchange.NSE,
        "symbol": "NIFTY",
        "instrument_id": "inst-1",
        "instrument_type": InstrumentType.FUTURES,
        "side": Side.BUY,
        "order_type": OrderType.LIMIT,
        "quantity": 100,
        "remaining_quantity": 100,
        "price": Decimal("100"),
    }
    defaults.update(overrides)
    return Order(**defaults)


def unrestricted_limits() -> RiskLimit:
    return RiskLimit(account_id="acct-1")


class TestAllowedOrder:
    def test_no_limits_configured(self) -> None:
        engine = RiskEngine()
        decision = engine.evaluate(make_order(), unrestricted_limits())
        assert decision.approved is True

    def test_order_within_limits(self) -> None:
        limits = RiskLimit(
            account_id="acct-1",
            max_order_quantity=1000,
            max_order_notional=Decimal("100000"),
            max_position_quantity=2000,
            max_position_notional=Decimal("200000"),
            allowed_instruments=[InstrumentType.FUTURES],
            allowed_exchanges=[Exchange.NSE],
        )
        engine = RiskEngine()
        assert engine.evaluate(make_order(), limits).approved is True


class TestQuantityViolations:
    def test_max_order_quantity_violation(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_order_quantity=50)
        decision = RiskEngine().evaluate(make_order(quantity=100), limits)
        assert decision.approved is False
        assert decision.reason_code == "MAX_ORDER_QUANTITY_EXCEEDED"

    def test_max_position_quantity_violation(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_position_quantity=50)
        decision = RiskEngine().evaluate(make_order(quantity=100), limits)
        assert decision.approved is False
        assert decision.reason_code == "MAX_POSITION_QUANTITY_EXCEEDED"


class TestNotionalViolations:
    def test_max_order_notional_violation(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_order_notional=Decimal("5000"))
        decision = RiskEngine().evaluate(make_order(quantity=100, price=Decimal("100")), limits)
        assert decision.approved is False
        assert decision.reason_code == "MAX_ORDER_NOTIONAL_EXCEEDED"

    def test_max_position_notional_violation(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_position_notional=Decimal("5000"))
        decision = RiskEngine().evaluate(make_order(quantity=100, price=Decimal("100")), limits)
        assert decision.approved is False
        assert decision.reason_code == "MAX_POSITION_NOTIONAL_EXCEEDED"

    def test_notional_without_price_uses_zero(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_order_notional=Decimal("1"))
        order = make_order(quantity=100, price=None)
        assert RiskEngine().evaluate(order, limits).approved is True


class TestInstrumentAndExchangeChecks:
    def test_instrument_not_allowed(self) -> None:
        limits = RiskLimit(
            account_id="acct-1", allowed_instruments=[InstrumentType.EQUITY]
        )
        decision = RiskEngine().evaluate(make_order(), limits)
        assert decision.approved is False
        assert decision.reason_code == "INSTRUMENT_NOT_ALLOWED"

    def test_exchange_not_allowed(self) -> None:
        limits = RiskLimit(account_id="acct-1", allowed_exchanges=[Exchange.BSE])
        decision = RiskEngine().evaluate(make_order(), limits)
        assert decision.approved is False
        assert decision.reason_code == "EXCHANGE_NOT_ALLOWED"

    def test_empty_restriction_lists_mean_no_restriction(self) -> None:
        limits = RiskLimit(account_id="acct-1", allowed_instruments=[], allowed_exchanges=[])
        assert RiskEngine().evaluate(make_order(), limits).approved is True


class TestSessionCheck:
    def test_session_unavailable(self) -> None:
        limits = RiskLimit(account_id="acct-1", trading_session_available=False)
        decision = RiskEngine().evaluate(make_order(), limits)
        assert decision.approved is False
        assert decision.reason_code == "TRADING_SESSION_UNAVAILABLE"


class TestCheckComposition:
    def test_first_failing_check_wins(self) -> None:
        """Composition order matters: first reject short-circuits."""
        limits = RiskLimit(
            account_id="acct-1",
            max_order_quantity=10,
            allowed_exchanges=[Exchange.BSE],
        )
        engine = RiskEngine(
            checks=[MaxOrderQuantityCheck(), AllowedExchangesCheck(), TradingSessionCheck()]
        )
        decision = engine.evaluate(make_order(quantity=100), limits)
        assert decision.reason_code == "MAX_ORDER_QUANTITY_EXCEEDED"

    def test_decision_is_truthy_falsy(self) -> None:
        assert bool(RiskDecision(approved=True)) is True
        assert bool(RiskDecision(approved=False)) is False


class TestMaxOpenOrders:
    def test_no_limit_configured(self) -> None:
        limits = RiskLimit(account_id="acct-1")
        decision = MaxOpenOrdersCheck().evaluate(make_order(), limits)
        assert decision.approved is True

    def test_within_limit(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_open_orders=5)
        context = RiskContext(open_order_count=3)
        decision = MaxOpenOrdersCheck().evaluate_with_context(
            make_order(), limits, context
        )
        assert decision.approved is True

    def test_at_limit_is_rejected(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_open_orders=5)
        context = RiskContext(open_order_count=5)
        decision = MaxOpenOrdersCheck().evaluate_with_context(
            make_order(), limits, context
        )
        assert decision.approved is False
        assert decision.reason_code == "MAX_OPEN_ORDERS_EXCEEDED"

    def test_empty_context_approves(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_open_orders=5)
        assert MaxOpenOrdersCheck().evaluate(make_order(), limits).approved is True


class TestMaxDailyTradedNotional:
    def test_projects_this_order_notional(self) -> None:
        limits = RiskLimit(
            account_id="acct-1", max_daily_traded_notional=Decimal("10000")
        )
        context = RiskContext(daily_traded_notional=Decimal("9000"))
        # 9000 + 100*100 = 19000 > 10000.
        decision = MaxDailyTradedNotionalCheck().evaluate_with_context(
            make_order(quantity=100, price=Decimal("100")), limits, context
        )
        assert decision.approved is False
        assert decision.reason_code == "MAX_DAILY_TRADED_NOTIONAL_EXCEEDED"

    def test_within_projected_notional(self) -> None:
        limits = RiskLimit(
            account_id="acct-1", max_daily_traded_notional=Decimal("10000")
        )
        context = RiskContext(daily_traded_notional=Decimal("5000"))
        decision = MaxDailyTradedNotionalCheck().evaluate_with_context(
            make_order(quantity=10, price=Decimal("100")), limits, context
        )
        assert decision.approved is True

    def test_no_limit_configured(self) -> None:
        limits = RiskLimit(account_id="acct-1")
        assert MaxDailyTradedNotionalCheck().evaluate(make_order(), limits).approved is True


class TestMaxDailyLoss:
    def test_loss_within_limit(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_daily_loss=Decimal("1000"))
        context = RiskContext(daily_realized_pnl=Decimal("-500"))
        decision = MaxDailyLossCheck().evaluate_with_context(
            make_order(), limits, context
        )
        assert decision.approved is True

    def test_loss_exceeds_limit(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_daily_loss=Decimal("1000"))
        context = RiskContext(daily_realized_pnl=Decimal("-1500"))
        decision = MaxDailyLossCheck().evaluate_with_context(
            make_order(), limits, context
        )
        assert decision.approved is False
        assert decision.reason_code == "MAX_DAILY_LOSS_EXCEEDED"

    def test_profit_is_fine(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_daily_loss=Decimal("1000"))
        context = RiskContext(daily_realized_pnl=Decimal("2000"))
        decision = MaxDailyLossCheck().evaluate_with_context(
            make_order(), limits, context
        )
        assert decision.approved is True

    def test_no_limit_configured(self) -> None:
        limits = RiskLimit(account_id="acct-1")
        assert MaxDailyLossCheck().evaluate(make_order(), limits).approved is True


class TestRiskEngineContext:
    def test_engine_passes_context_to_stateful_checks(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_open_orders=1)
        engine = RiskEngine(checks=[MaxOpenOrdersCheck()])
        context = RiskContext(open_order_count=2)
        decision = engine.evaluate(make_order(), limits, context)
        assert decision.approved is False
        assert decision.reason_code == "MAX_OPEN_ORDERS_EXCEEDED"

    def test_engine_without_context_uses_empty_snapshot(self) -> None:
        limits = RiskLimit(account_id="acct-1", max_open_orders=1)
        engine = RiskEngine(checks=[MaxOpenOrdersCheck()])
        assert engine.evaluate(make_order(), limits).approved is True