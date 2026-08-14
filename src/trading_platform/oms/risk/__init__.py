"""Pre-trade risk engine.

The engine evaluates an order against a set of configurable checks and
returns a structured :class:`RiskDecision`. Checks are composable and
individually testable.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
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


class RiskCheck(ABC):
    """A single, independently testable pre-trade risk check."""

    name: str = "risk_check"

    @abstractmethod
    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision:
        raise NotImplementedError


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
        ]

    def evaluate(self, order: Order, limits: RiskLimit) -> RiskDecision:
        for check in self._checks:
            decision = check.evaluate(order, limits)
            if not decision.approved:
                return decision
        return RiskDecision(approved=True, message="all checks passed")