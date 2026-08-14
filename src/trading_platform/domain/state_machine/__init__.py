"""Explicit order state machine.

The state machine is a pure, testable component: it owns the transition
table, validates every move, records a transition history, and produces a
domain event for each transition. It does not mutate the ``Order`` itself —
the OMS applies the resulting state and persists the event.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from trading_platform.domain.enums import OrderStatus
from trading_platform.domain.events import OrderEvent, OrderEventType

#: Actions accepted by the state machine.
OrderAction = str


class InvalidTransitionError(Exception):
    """Raised when an order state transition is not allowed."""


@dataclass(frozen=True)
class Transition:
    action: str
    from_status: OrderStatus
    to_status: OrderStatus
    occurred_at: datetime

    @property
    def event_type(self) -> OrderEventType:
        # Map an action to its canonical domain event type.
        return _ACTION_EVENT_MAP[self.action]


#: action -> new state (except PENDING_CANCEL, which depends on prior state)
_ACTION_TABLE: dict[OrderAction, set[OrderStatus]] = {
    "start_validation": {OrderStatus.NEW},
    "validate": {OrderStatus.VALIDATING},
    "reject": {
        OrderStatus.VALIDATING,
        OrderStatus.VALIDATED,
        OrderStatus.PENDING_SEND,
        OrderStatus.SENT,
    },
    "send": {OrderStatus.VALIDATED, OrderStatus.PENDING_SEND},
    "acknowledge": {OrderStatus.SENT},
    "fill": {OrderStatus.ACKNOWLEDGED, OrderStatus.PARTIALLY_FILLED},
    "cancel_request": {OrderStatus.ACKNOWLEDGED, OrderStatus.PARTIALLY_FILLED},
    "cancel_confirm": {OrderStatus.PENDING_CANCEL},
    "cancel_reject": {OrderStatus.PENDING_CANCEL},
    "expire": {OrderStatus.ACKNOWLEDGED, OrderStatus.PARTIALLY_FILLED},
}

#: action -> resulting status for one-step transitions.
_FIXED_RESULT: dict[OrderAction, OrderStatus] = {
    "start_validation": OrderStatus.VALIDATING,
    "validate": OrderStatus.VALIDATED,
    "reject": OrderStatus.REJECTED,
    "send": OrderStatus.SENT,
    "acknowledge": OrderStatus.ACKNOWLEDGED,
    "expire": OrderStatus.EXPIRED,
}

_ACTION_EVENT_MAP: dict[OrderAction, OrderEventType] = {
    "start_validation": "OrderValidationStarted",
    "validate": "OrderValidated",
    "reject": "OrderRejected",
    "send": "OrderSent",
    "acknowledge": "OrderAcknowledged",
    "fill": "OrderPartiallyFilled",
    "cancel_request": "OrderCancelRequested",
    "cancel_confirm": "OrderCancelled",
    "cancel_reject": "OrderCancelRejected",
    "expire": "OrderExpired",
}

#: Terminal states: no outgoing transitions allowed.
_TERMINAL: frozenset[OrderStatus] = frozenset(
    {
        OrderStatus.REJECTED,
        OrderStatus.FILLED,
        OrderStatus.CANCELLED,
        OrderStatus.EXPIRED,
    }
)


class OrderStateMachine:
    """Tracks order state and validates/enforces all transitions."""

    def __init__(self, initial: OrderStatus = OrderStatus.NEW) -> None:
        if initial in _TERMINAL:
            raise ValueError(f"{initial} is a terminal state; not usable as initial")
        self._current: OrderStatus = initial
        self._history: list[Transition] = []
        # State to restore if a pending cancel is rejected by the exchange.
        self._pre_cancel_state: OrderStatus | None = None

    @property
    def current(self) -> OrderStatus:
        return self._current

    @property
    def history(self) -> tuple[Transition, ...]:
        return tuple(self._history)

    def can(self, action: OrderAction) -> bool:
        """Return whether ``action`` is valid from the current state."""
        if self._current in _TERMINAL and action != "reject":
            return False
        allowed = _ACTION_TABLE.get(action, set())
        return self._current in allowed

    def transition(
        self,
        action: OrderAction,
        *,
        order_id: str,
        metadata: dict | None = None,
        force: bool = False,
    ) -> Transition:
        """Apply ``action`` from the current state.

        Raises :class:`InvalidTransitionError` if the action is not allowed.
        If ``force`` is True, a REJECTED-terminal order may still move
        (used to recover from a rejected order that was nevertheless filled).
        """
        from_status = self._current
        if not self.can(action) and not (force and action == "reject"):
            raise InvalidTransitionError(
                f"Invalid transition {from_status} -[{action}]-> ?"
            )

        if action == "fill":
            to_status = (
                OrderStatus.FILLED
                if self._fill_is_complete(metadata)
                else OrderStatus.PARTIALLY_FILLED
            )
        elif action == "cancel_request":
            to_status = OrderStatus.PENDING_CANCEL
            self._pre_cancel_state = from_status
        elif action == "cancel_confirm":
            to_status = OrderStatus.CANCELLED
        elif action == "cancel_reject":
            to_status = self._pre_cancel_state or OrderStatus.ACKNOWLEDGED
        else:
            to_status = _FIXED_RESULT[action]

        now = datetime.now(UTC)
        t = Transition(
            action=action,
            from_status=from_status,
            to_status=to_status,
            occurred_at=now,
        )
        self._history.append(t)
        self._current = to_status
        return t

    @staticmethod
    def _fill_is_complete(metadata: dict | None) -> bool:
        """A fill completes the order when the remaining quantity is zero."""
        return bool(metadata and metadata.get("remaining_quantity") == 0)


def make_order_event(
    transition: Transition,
    order_id: str,
    payload: dict | None = None,
) -> OrderEvent:
    event_type: OrderEventType = transition.event_type
    if transition.action == "fill" and transition.to_status == OrderStatus.FILLED:
        event_type = "OrderFilled"
    return OrderEvent(
        event_type=event_type,
        event_id=uuid.uuid4().hex,
        order_id=order_id,
        previous_status=transition.from_status,
        new_status=transition.to_status,
        occurred_at=transition.occurred_at,
        payload=payload or {},
    )
