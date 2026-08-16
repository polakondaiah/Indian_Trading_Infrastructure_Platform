"""Order Management System (OMS).

The OMS is the single source of truth for orders. It receives order intent,
validates it through the risk engine, drives the order state machine, persists
state and immutable events, forwards orders to an execution gateway, and turns
execution reports into trades and position updates.

No UI or algorithm talks to the gateway directly; everything passes through here.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from decimal import Decimal

from trading_platform.domain.enums import OrderStatus
from trading_platform.domain.events import DomainEvent, OrderEvent
from trading_platform.domain.models import (
    Execution,
    Order,
    OrderRequest,
    OrderResponse,
    Trade,
)
from trading_platform.domain.state_machine import OrderStateMachine, make_order_event
from trading_platform.gateways.base import ExecutionGateway, OrderRejectedError
from trading_platform.infrastructure.event_bus import EventBus
from trading_platform.oms.repositories.base import (
    ExecutionRepository,
    OrderEventRepository,
    OrderRepository,
    PositionRepository,
    TradeRepository,
)
from trading_platform.oms.risk import RiskContext, RiskDecision, RiskEngine, RiskLimit
from trading_platform.positions import PositionEngine


class OrderNotFoundError(Exception):
    """Raised when an order id is unknown to the OMS."""


class OrderInWrongStateError(Exception):
    """Raised when an operation is invalid for the order's current state."""


class OMS:
    """Coordinates order lifecycle, persistence, risk and execution."""

    def __init__(
        self,
        *,
        orders: OrderRepository,
        order_events: OrderEventRepository,
        executions: ExecutionRepository,
        trades: TradeRepository,
        positions: PositionRepository,
        risk_engine: RiskEngine,
        gateway: ExecutionGateway,
        event_bus: EventBus,
        position_engine: PositionEngine | None = None,
        risk_limits: dict[str, RiskLimit] | None = None,
        default_risk_limit: RiskLimit | None = None,
    ) -> None:
        self._orders = orders
        self._order_events = order_events
        self._executions = executions
        self._trades = trades
        self._positions = positions
        self._risk_engine = risk_engine
        self._gateway = gateway
        self._event_bus = event_bus
        self._position_engine = position_engine or PositionEngine(positions)
        self._risk_limits = risk_limits or {}
        self._default_risk_limit = default_risk_limit

    # ---------------------------------------------------------------- orders

    async def create_order(self, request: OrderRequest) -> OrderResponse:
        """Ingest order intent: build order, run risk, persist, transition."""
        order = Order.from_request(request)
        # Snapshot the book state before the new order is added so it does not
        # count against its own open-order/notional limits.
        risk_context = self._build_risk_context(request)
        self._orders.add(order)
        created = OrderEvent(
            event_type="OrderCreated",
            event_id=order.order_id,
            order_id=order.order_id,
            previous_status=None,
            new_status=order.status,
        )
        self._order_events.add(created)
        await self._publish(created)

        limits = self._risk_limits.get(
            request.account_id,
            self._default_risk_limit
            or RiskLimit(account_id=request.account_id),
        )
        decision = self._risk_engine.evaluate(order, limits, risk_context)
        self._transition(order, "start_validation", {})
        self._persist(order)

        if not decision.approved:
            self._reject(order, decision)
            return OrderResponse(
                order_id=order.order_id,
                client_order_id=order.client_order_id,
                status=order.status,
                accepted=False,
                message=decision.message,
            )

        self._transition(order, "validate", {"risk": "approved"})
        self._persist(order)
        return OrderResponse(
            order_id=order.order_id,
            client_order_id=order.client_order_id,
            status=order.status,
            accepted=True,
            message="validated",
        )

    async def send_order(self, order_id: str) -> Order:
        """Forward a validated order to the execution gateway."""
        order = self._require_order(order_id)
        if order.status not in (OrderStatus.VALIDATED, OrderStatus.PENDING_SEND):
            raise OrderInWrongStateError(
                f"cannot send order in state {order.status}"
            )
        self._transition(order, "send", {})
        try:
            exchange_order_id = await self._gateway.submit_order(
                self._to_request(order)
            )
        except OrderRejectedError as exc:
            self._reject(order, RiskDecision(
                approved=False,
                reason_code="GATEWAY_REJECTED",
                message=str(exc),
            ))
            return order

        order.exchange_order_id = exchange_order_id
        self._transition(order, "acknowledge", {"exchange_order_id": exchange_order_id})
        self._persist(order)
        return order

    def acknowledge_order(self, order_id: str) -> Order:
        """Mark an order as acknowledged (used when the gateway ack arrives)."""
        order = self._require_order(order_id)
        self._transition(order, "acknowledge", {})
        self._persist(order)
        return order

    async def cancel_order(self, order_id: str) -> Order:
        order = self._require_order(order_id)
        if order.status not in (OrderStatus.ACKNOWLEDGED, OrderStatus.PARTIALLY_FILLED):
            raise OrderInWrongStateError(
                f"cannot cancel order in state {order.status}"
            )
        self._transition(order, "cancel_request", {})
        self._persist(order)
        await self._gateway.cancel_order(order.exchange_order_id or order_id)
        self._transition(order, "cancel_confirm", {})
        self._persist(order)
        return order

    async def cancel_rejected(self, order_id: str) -> Order:
        """Exchange refused the cancel: order returns to its prior state."""
        order = self._require_order(order_id)
        self._transition(order, "cancel_reject", {})
        self._persist(order)
        return order

    # ----------------------------------------------------------- executions

    async def on_execution(self, execution: Execution) -> Order:
        """Process an execution report from the gateway.

        Matches the execution to the order, applies the fill, records a trade,
        updates the position and publishes OrderFilled / OrderPartiallyFilled.
        """
        order = self._resolve_order(execution.order_id)
        if order.status not in (OrderStatus.ACKNOWLEDGED, OrderStatus.PARTIALLY_FILLED):
            raise OrderInWrongStateError(
                f"cannot apply fill to order in state {order.status}"
            )
        # Normalise the gateway-reported reference to the internal order id so
        # executions and trades are keyed consistently in the OMS.
        execution = execution.model_copy(update={"order_id": order.order_id})

        self._executions.add(execution)

        new_filled = order.filled_quantity + execution.quantity
        if new_filled > order.quantity:
            raise ValueError(
                f"fill {execution.quantity} would exceed order quantity {order.quantity}"
            )
        remaining = order.quantity - new_filled
        order.filled_quantity = new_filled
        order.remaining_quantity = remaining
        order.average_fill_price = self._new_avg(
            order.filled_quantity, order.average_fill_price, execution.quantity, execution.price
        )

        trade = Trade(
            order_id=order.order_id,
            execution_id=execution.execution_id,
            account_id=order.account_id,
            user_id=order.user_id,
            instrument_id=order.instrument_id,
            exchange=order.exchange,
            symbol=order.symbol,
            side=order.side,
            quantity=execution.quantity,
            price=execution.price,
            executed_at=execution.executed_at,
        )
        self._trades.add(trade)

        self._position_engine.apply_trade(trade)

        self._transition(
            order,
            "fill",
            {"filled_quantity": new_filled, "remaining_quantity": remaining},
        )
        self._persist(order)
        return order

    # ----------------------------------------------------------------- utils

    def get_order(self, order_id: str) -> Order:
        return self._require_order(order_id)

    def list_orders(self, *, user_id: str | None = None) -> list[Order]:
        return self._orders.list(user_id=user_id)

    def list_trades(self, *, order_id: str | None = None) -> list[Trade]:
        return self._trades.list(order_id=order_id)

    def get_execution(self, execution_id: str) -> Execution | None:
        return self._executions.get(execution_id)

    def list_executions(self, *, order_id: str | None = None) -> list[Execution]:
        return self._executions.list(order_id=order_id)

    def get_order_events(self, order_id: str) -> list[OrderEvent]:
        return self._order_events.list_for_order(order_id)

    def subscribe_events(
        self, consumer: Callable[[DomainEvent], Awaitable[None]]
    ) -> None:
        """Subscribe a consumer to all domain events the OMS publishes."""
        self._event_bus.subscribe(None, consumer)

    def _require_order(self, order_id: str) -> Order:
        order = self._orders.get(order_id)
        if order is None:
            raise OrderNotFoundError(order_id)
        return order

    def _build_risk_context(self, request: OrderRequest) -> RiskContext:
        """Snapshot the account's current book state for stateful risk checks."""
        from datetime import UTC, datetime

        account_id = request.account_id
        terminal = {
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
            OrderStatus.EXPIRED,
        }
        open_order_count = sum(
            1
            for order in self._orders.list()
            if order.account_id == account_id and order.status not in terminal
        )
        today = datetime.now(UTC).date()
        daily_traded_notional = sum(
            (
                Decimal(trade.price) * trade.quantity
                for trade in self._trades.list()
                if trade.account_id == account_id
                and trade.executed_at.date() == today
            ),
            Decimal("0"),
        )
        daily_realized_pnl = sum(
            (
                position.realized_pnl
                for position in self._positions.all()
                if position.account_id == account_id
            ),
            Decimal("0"),
        )
        return RiskContext(
            open_order_count=open_order_count,
            daily_traded_notional=daily_traded_notional,
            daily_realized_pnl=daily_realized_pnl,
        )

    def _resolve_order(self, reference: str) -> Order:
        """Resolve an execution's order reference to an internal order.

        Gateways report fills against the ``client_order_id`` they were given;
        fall back to the internal order id for direct reports.
        """
        order = self._orders.get(reference)
        if order is not None:
            return order
        for candidate in self._orders.list():
            if candidate.client_order_id == reference:
                return candidate
        raise OrderNotFoundError(reference)

    def _transition(self, order: Order, action: str, payload: dict) -> None:
        machine = OrderStateMachine(order.status)
        transition = machine.transition(action, order_id=order.order_id, metadata=payload)
        order.status = transition.to_status
        order.updated_at = transition.occurred_at
        event = make_order_event(transition, order.order_id, payload)
        self._order_events.add(event)

    async def _publish(self, event: OrderEvent) -> None:
        await self._event_bus.publish(event)

    def _reject(self, order: Order, decision: RiskDecision) -> None:
        self._transition(order, "reject", {
            "reason_code": decision.reason_code,
            "message": decision.message,
        })
        self._persist(order)

    def _persist(self, order: Order) -> None:
        self._orders.update(order)

    @staticmethod
    def _new_avg(
        filled_qty: int, old_avg: Decimal, add_qty: int, add_price: Decimal
    ) -> Decimal:
        return (old_avg * (filled_qty - add_qty) + add_price * add_qty) / filled_qty

    @staticmethod
    def _to_request(order: Order) -> OrderRequest:
        from trading_platform.domain.models import Instrument

        instrument = Instrument(
            instrument_id=order.instrument_id,
            exchange=order.exchange,
            symbol=order.symbol,
            instrument_type=order.instrument_type,
        )
        return OrderRequest(
            client_order_id=order.client_order_id,
            parent_order_id=order.parent_order_id,
            strategy_id=order.strategy_id,
            user_id=order.user_id,
            account_id=order.account_id,
            instrument=instrument,
            side=order.side,
            order_type=order.order_type,
            quantity=order.remaining_quantity,
            price=order.price,
            trigger_price=order.trigger_price,
        )