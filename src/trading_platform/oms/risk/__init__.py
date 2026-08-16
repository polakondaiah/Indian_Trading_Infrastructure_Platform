"""Pre-trade risk engine.

The engine evaluates an order against a set of configurable checks and
returns a structured :class:`RiskDecision`. Checks are composable and
individually testable.

Static checks (quantity, notional, instrument, exchange, session) need only
the order and its account's :class:`RiskLimit`. Stateful checks (open-order
count, daily traded notional, daily loss) additionally read a runtime
:class:`RiskContext` snapshot so limits that depend on current book state can
be enforced pre-trade.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from pydantic import BaseModel

from trading_platform.domain.models import Order, RiskLimit


class RiskDecision(BaseModel):
    approved: bool
    reason_code: str | None = None
    message: str = ""

    def __bool__(self) -> bool:
        return self.approved


@dataclass
class RiskContext:
    """Runtime snapshot of book state consumed by stateful risk checks."""

    #: Number of non-terminal orders open for the account.
    open_order_count: int = 0
    #: Cumulative notional (price x quantity) traded by the account today.
    daily_traded_notional: Decimal = Decimal("0")
    #: Realized P&L for the account today (losses are negative).
    daily_realized_pnl: Decimal = Decimal("0")


class RiskCheck(ABC):
    """A single, independently testable pre-trade risk check."""

    name: str = "risk_check"

    @abstractmethod
    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision:
        raise NotImplementedError


class ContextRiskCheck(RiskCheck):
    """A risk check that also consumes runtime book state.

    ``evaluate`` delegates to ``evaluate_with_context`` with an empty context
    so stateful checks remain usable without an OMS snapshot.
    """

    name: str = "context_risk_check"

    @abstractmethod
    def evaluate_with_context(
        self, order: Order, limits: RiskLimit, context: RiskContext
    ) -> RiskDecision:
        raise NotImplementedError

    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision:
        return self.evaluate_with_context(order, limits, RiskContext())


class RiskCheckProtocol(Protocol):
    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision: ...


class MaxOrderQuantityCheck(RiskCheck):
    name = "MAX_ORDER_QUANTITY"

    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision:
        if limits.max_order_quantity is None:
            return RiskDecision(approved=True, message="no limit configured")
        if order.quantity > limits.max_order_quantity:
            return RiskDecision(
                approved=False,
                reason_code="MAX_ORDER_QUANTITY_EXCEEDED",
                message=(
                    f"Order quantity {order.quantity} exceeds configured limit "
                    f"{limits.max_order_quantity}"
                ),
            )
        return RiskDecision(approved=True, message="within limit")


class MaxOrderNotionalCheck(RiskCheck):
    name = "MAX_ORDER_NOTIONAL"

    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision:
        if limits.max_order_notional is None:
            return RiskDecision(approved=True, message="no limit configured")
        price = order.price or Decimal("0")
        notional = price * order.quantity
        if notional > limits.max_order_notional:
            return RiskDecision(
                approved=False,
                reason_code="MAX_ORDER_NOTIONAL_EXCEEDED",
                message=(
                    f"Order notional {notional} exceeds configured limit "
                    f"{limits.max_order_notional}"
                ),
            )
        return RiskDecision(approved=True, message="within limit")


class MaxPositionQuantityCheck(RiskCheck):
    name = "MAX_POSITION_QUANTITY"

    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision:
        # Position deltas are not available to this check; it validates the
        # outright order size only. Position-aware checks can be layered by a
        # future PositionService-aware check.
        if limits.max_position_quantity is None:
            return RiskDecision(approved=True, message="no limit configured")
        if order.quantity > limits.max_position_quantity:
            return RiskDecision(
                approved=False,
                reason_code="MAX_POSITION_QUANTITY_EXCEEDED",
                message=(
                    f"Order quantity {order.quantity} exceeds max position "
                    f"quantity {limits.max_position_quantity}"
                ),
            )
        return RiskDecision(approved=True, message="within limit")


class MaxPositionNotionalCheck(RiskCheck):
    name = "MAX_POSITION_NOTIONAL"

    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision:
        if limits.max_position_notional is None:
            return RiskDecision(approved=True, message="no limit configured")
        price = order.price or Decimal("0")
        notional = price * order.quantity
        if notional > limits.max_position_notional:
            return RiskDecision(
                approved=False,
                reason_code="MAX_POSITION_NOTIONAL_EXCEEDED",
                message=(
                    f"Order notional {notional} exceeds max position notional "
                    f"{limits.max_position_notional}"
                ),
            )
        return RiskDecision(approved=True, message="within limit")


class AllowedInstrumentsCheck(RiskCheck):
    name = "ALLOWED_INSTRUMENTS"

    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision:
        if not limits.allowed_instruments:
            return RiskDecision(approved=True, message="no restriction configured")
        if order.instrument_type not in limits.allowed_instruments:
            return RiskDecision(
                approved=False,
                reason_code="INSTRUMENT_NOT_ALLOWED",
                message=(
                    f"Instrument type {order.instrument_type} not allowed for "
                    f"account {order.account_id}"
                ),
            )
        return RiskDecision(approved=True, message="instrument allowed")


class AllowedExchangesCheck(RiskCheck):
    name = "ALLOWED_EXCHANGES"

    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision:
        if not limits.allowed_exchanges:
            return RiskDecision(approved=True, message="no restriction configured")
        if order.exchange not in limits.allowed_exchanges:
            return RiskDecision(
                approved=False,
                reason_code="EXCHANGE_NOT_ALLOWED",
                message=(
                    f"Exchange {order.exchange} not allowed for account "
                    f"{order.account_id}"
                ),
            )
        return RiskDecision(approved=True, message="exchange allowed")


class TradingSessionCheck(RiskCheck):
    name = "TRADING_SESSION"

    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision:
        if not limits.trading_session_available:
            return RiskDecision(
                approved=False,
                reason_code="TRADING_SESSION_UNAVAILABLE",
                message="Trading session is not available",
            )
        return RiskDecision(approved=True, message="session available")


class MaxOpenOrdersCheck(ContextRiskCheck):
    name = "MAX_OPEN_ORDERS"

    def evaluate_with_context(
        self, order: Order, limits: RiskLimit, context: RiskContext
    ) -> RiskDecision:
        if limits.max_open_orders is None:
            return RiskDecision(approved=True, message="no limit configured")
        if context.open_order_count >= limits.max_open_orders:
            return RiskDecision(
                approved=False,
                reason_code="MAX_OPEN_ORDERS_EXCEEDED",
                message=(
                    f"Account {order.account_id} already has "
                    f"{context.open_order_count} open orders (limit "
                    f"{limits.max_open_orders})"
                ),
            )
        return RiskDecision(approved=True, message="within open-order limit")


class MaxDailyTradedNotionalCheck(ContextRiskCheck):
    name = "MAX_DAILY_TRADED_NOTIONAL"

    def evaluate_with_context(
        self, order: Order, limits: RiskLimit, context: RiskContext
    ) -> RiskDecision:
        if limits.max_daily_traded_notional is None:
            return RiskDecision(approved=True, message="no limit configured")
        price = order.price or Decimal("0")
        projected = context.daily_traded_notional + price * order.quantity
        if projected > limits.max_daily_traded_notional:
            return RiskDecision(
                approved=False,
                reason_code="MAX_DAILY_TRADED_NOTIONAL_EXCEEDED",
                message=(
                    f"Projected daily notional {projected} exceeds limit "
                    f"{limits.max_daily_traded_notional}"
                ),
            )
        return RiskDecision(approved=True, message="within daily notional limit")


class MaxDailyLossCheck(ContextRiskCheck):
    name = "MAX_DAILY_LOSS"

    def evaluate_with_context(
        self, order: Order, limits: RiskLimit, context: RiskContext
    ) -> RiskDecision:
        if limits.max_daily_loss is None:
            return RiskDecision(approved=True, message="no limit configured")
        if context.daily_realized_pnl < -limits.max_daily_loss:
            return RiskDecision(
                approved=False,
                reason_code="MAX_DAILY_LOSS_EXCEEDED",
                message=(
                    f"Account {order.account_id} daily realized loss "
                    f"{context.daily_realized_pnl} exceeds limit "
                    f"{-limits.max_daily_loss}"
                ),
            )
        return RiskDecision(approved=True, message="within daily loss limit")


class RiskEngine:
    """Runs a configurable list of checks and aggregates their decisions."""

    def __init__(self, checks: list[RiskCheck] | None = None) -> None:
        self._checks: list[RiskCheck] = checks or self._default_checks()

    @staticmethod
    def _default_checks() -> list[RiskCheck]:
        return [
            MaxOrderQuantityCheck(),
            MaxOrderNotionalCheck(),
            MaxPositionQuantityCheck(),
            MaxPositionNotionalCheck(),
            AllowedInstrumentsCheck(),
            AllowedExchangesCheck(),
            TradingSessionCheck(),
            MaxOpenOrdersCheck(),
            MaxDailyTradedNotionalCheck(),
            MaxDailyLossCheck(),
        ]

    def evaluate(
        self,
        order: Order,
        limits: RiskLimit,
        context: RiskContext | None = None,
    ) -> RiskDecision:
        ctx = context or RiskContext()
        for check in self._checks:
            if isinstance(check, ContextRiskCheck):
                decision = check.evaluate_with_context(order, limits, ctx)
            else:
                decision = check.evaluate(order, limits)
            if not decision.approved:
                return decision
        return RiskDecision(approved=True, message="all checks passed")