"""Unit tests for the pre-trade risk engine."""

from decimal import Decimal

from trading_platform.domain.enums import Exchange, InstrumentType, OrderType, Side
from trading_platform.domain.models import Order, RiskLimit
from trading_platform.oms.risk import (
    AllowedExchangesCheck,
    MaxOrderQuantityCheck,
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