"""Unit tests for the order state machine."""

import pytest

from trading_platform.domain.enums import OrderStatus
from trading_platform.domain.state_machine import (
    InvalidTransitionError,
    OrderStateMachine,
)


def run_happy_path(machine: OrderStateMachine, order_id: str) -> None:
    machine.transition("start_validation", order_id=order_id)
    machine.transition("validate", order_id=order_id)
    machine.transition("send", order_id=order_id)
    machine.transition("acknowledge", order_id=order_id)
    machine.transition("fill", order_id=order_id, metadata={"remaining_quantity": 100})
    machine.transition("fill", order_id=order_id, metadata={"remaining_quantity": 0})


class TestValidTransitions:
    def test_new_to_filled_happy_path(self) -> None:
        machine = OrderStateMachine(OrderStatus.NEW)
        run_happy_path(machine, "o1")
        assert machine.current == OrderStatus.FILLED

    def test_rejection_flow(self) -> None:
        machine = OrderStateMachine(OrderStatus.NEW)
        machine.transition("start_validation", order_id="o1")
        machine.transition("reject", order_id="o1")
        assert machine.current == OrderStatus.REJECTED

    def test_rejection_during_send(self) -> None:
        machine = OrderStateMachine(OrderStatus.NEW)
        machine.transition("start_validation", order_id="o1")
        machine.transition("validate", order_id="o1")
        machine.transition("send", order_id="o1")
        machine.transition("reject", order_id="o1")
        assert machine.current == OrderStatus.REJECTED

    def test_partial_then_full_fill(self) -> None:
        machine = OrderStateMachine(OrderStatus.ACKNOWLEDGED)
        machine.transition("fill", order_id="o1", metadata={"remaining_quantity": 40})
        assert machine.current == OrderStatus.PARTIALLY_FILLED
        machine.transition("fill", order_id="o1", metadata={"remaining_quantity": 0})
        assert machine.current == OrderStatus.FILLED

    def test_full_fill_in_one_step(self) -> None:
        machine = OrderStateMachine(OrderStatus.ACKNOWLEDGED)
        machine.transition("fill", order_id="o1", metadata={"remaining_quantity": 0})
        assert machine.current == OrderStatus.FILLED

    def test_cancel_flow(self) -> None:
        machine = OrderStateMachine(OrderStatus.ACKNOWLEDGED)
        machine.transition("cancel_request", order_id="o1")
        assert machine.current == OrderStatus.PENDING_CANCEL
        machine.transition("cancel_confirm", order_id="o1")
        assert machine.current == OrderStatus.CANCELLED

    def test_cancel_rejected_restores_prior_state(self) -> None:
        machine = OrderStateMachine(OrderStatus.ACKNOWLEDGED)
        machine.transition("cancel_request", order_id="o1")
        machine.transition("cancel_reject", order_id="o1")
        assert machine.current == OrderStatus.ACKNOWLEDGED

    def test_cancel_rejected_from_partially_filled(self) -> None:
        machine = OrderStateMachine(OrderStatus.ACKNOWLEDGED)
        machine.transition("fill", order_id="o1", metadata={"remaining_quantity": 50})
        machine.transition("cancel_request", order_id="o1")
        machine.transition("cancel_reject", order_id="o1")
        assert machine.current == OrderStatus.PARTIALLY_FILLED

    def test_expire_flow(self) -> None:
        machine = OrderStateMachine(OrderStatus.ACKNOWLEDGED)
        machine.transition("expire", order_id="o1")
        assert machine.current == OrderStatus.EXPIRED


class TestInvalidTransitions:
    def test_new_to_filled_directly(self) -> None:
        machine = OrderStateMachine(OrderStatus.NEW)
        with pytest.raises(InvalidTransitionError):
            machine.transition("fill", order_id="o1")

    def test_acknowledge_before_send(self) -> None:
        machine = OrderStateMachine(OrderStatus.VALIDATED)
        with pytest.raises(InvalidTransitionError):
            machine.transition("acknowledge", order_id="o1")

    def test_transition_out_of_terminal_state(self) -> None:
        machine = OrderStateMachine(OrderStatus.NEW)
        machine.transition("start_validation", order_id="o1")
        machine.transition("validate", order_id="o1")
        machine.transition("send", order_id="o1")
        machine.transition("acknowledge", order_id="o1")
        machine.transition("fill", order_id="o1", metadata={"remaining_quantity": 0})
        assert machine.current == OrderStatus.FILLED
        with pytest.raises(InvalidTransitionError):
            machine.transition("acknowledge", order_id="o1")

    def test_cancel_confirm_without_request(self) -> None:
        machine = OrderStateMachine(OrderStatus.ACKNOWLEDGED)
        with pytest.raises(InvalidTransitionError):
            machine.transition("cancel_confirm", order_id="o1")

    def test_send_from_new(self) -> None:
        machine = OrderStateMachine(OrderStatus.NEW)
        with pytest.raises(InvalidTransitionError):
            machine.transition("send", order_id="o1")


class TestHistory:
    def test_history_records_transitions(self) -> None:
        machine = OrderStateMachine(OrderStatus.NEW)
        machine.transition("start_validation", order_id="o1")
        machine.transition("validate", order_id="o1")
        assert len(machine.history) == 2
        assert machine.history[0].from_status == OrderStatus.NEW
        assert machine.history[0].to_status == OrderStatus.VALIDATING
        assert machine.history[1].to_status == OrderStatus.VALIDATED

    def test_invalid_initial_state(self) -> None:
        with pytest.raises(ValueError):
            OrderStateMachine(OrderStatus.CANCELLED)

    def test_can_reports_validity_without_mutation(self) -> None:
        machine = OrderStateMachine(OrderStatus.NEW)
        assert machine.can("start_validation") is True
        assert machine.can("send") is False
        assert machine.current == OrderStatus.NEW
        assert machine.history == ()