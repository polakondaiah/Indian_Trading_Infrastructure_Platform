"""Execution engine service.

Tracks execution state and dispatches planned slices through the OMS. The
engine never bypasses the OMS: every slice becomes an OrderRequest that goes
through the OMS and then to the execution gateway.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from decimal import Decimal

from trading_platform.domain.enums import (
    ExecutionState,
    OrderStatus,
    OrderType,
)
from trading_platform.domain.models import (
    ExecutionRequest,
    ExecutionStateModel,
    Order,
    OrderRequest,
)
from trading_platform.execution.algorithms import ExecutionAlgorithm, ParticipationExecution
from trading_platform.market_data import MarketDataProvider
from trading_platform.oms.services import OMS


class ExecutionNotFoundError(Exception):
    pass


class ExecutionEngine:
    """Coordinates one or more running algorithmic executions."""

    def __init__(
        self,
        oms: OMS,
        algorithm: ExecutionAlgorithm,
        *,
        on_state_change: Callable[[ExecutionStateModel], None] | None = None,
        slice_interval_seconds: float = 0.0,
        market_data: MarketDataProvider | None = None,
    ) -> None:
        self._oms = oms
        self._algorithm = algorithm
        self._on_state_change = on_state_change
        self._slice_interval = slice_interval_seconds
        self._market_data = market_data
        self._executions: dict[str, ExecutionStateModel] = {}

    async def start(
        self,
        request: ExecutionRequest,
        algorithm: ExecutionAlgorithm | None = None,
    ) -> ExecutionStateModel:
        selected = algorithm if algorithm is not None else self._algorithm
        algorithm = await self._prepare_algorithm(request, selected)
        plan = algorithm.plan(request)
        state = ExecutionStateModel(
            execution_id=request.execution_id,
            target_quantity=request.target_quantity,
            remaining_quantity=request.target_quantity,
            status=ExecutionState.RUNNING,
        )
        self._executions[state.execution_id] = state
        self._notify(state)

        try:
            state = await self._dispatch_slices(request, plan.slices, state)
            state = state.model_copy(
                update={
                    "status": ExecutionState.COMPLETED,
                    "end_time": state.start_time,
                }
            )
        except Exception:
            state = state.model_copy(update={"status": ExecutionState.FAILED})
            self._executions[state.execution_id] = state
            self._notify(state)
            raise
        self._executions[state.execution_id] = state
        self._notify(state)
        return state

    async def _prepare_algorithm(
        self,
        request: ExecutionRequest,
        algorithm: ExecutionAlgorithm,
    ) -> ExecutionAlgorithm:
        """Inject observed volume into a POV algorithm when available."""
        if not isinstance(algorithm, ParticipationExecution):
            return algorithm
        if self._market_data is None:
            return algorithm
        volume = await self._market_data.get_volume(request.instrument)
        if volume > 0:
            return ParticipationExecution(
                participation_rate=request.participation_rate,
                observed_volume=volume,
            )
        return algorithm

    async def _dispatch_slices(
        self,
        request: ExecutionRequest,
        slices: list,
        state: ExecutionStateModel,
    ) -> ExecutionStateModel:
        for slice in slices:
            order_request = self._to_order_request(
                request, slice.quantity, slice.order_type, slice.price, slice.sequence
            )
            order_response = await self._oms.create_order(order_request)
            if not order_response.accepted:
                continue
            order = await self._oms.send_order(order_response.order_id)
            await self._await_order_completion(order.order_id)
            state = self._record_progress(state, self._oms.get_order(order.order_id))
            if self._slice_interval:
                await asyncio.sleep(self._slice_interval)
        return state

    async def _await_order_completion(self, order_id: str) -> None:
        # In the paper setup fills land via the gateway callback; wait briefly.
        for _ in range(200):
            order = self._oms.get_order(order_id)
            if order.status in (
                OrderStatus.FILLED,
                OrderStatus.CANCELLED,
                OrderStatus.REJECTED,
            ):
                return
            await asyncio.sleep(0.01)
        raise TimeoutError(f"order {order_id} did not reach a terminal state")

    def _record_progress(
        self, state: ExecutionStateModel, order: Order
    ) -> ExecutionStateModel:
        executed = state.executed_quantity + order.filled_quantity
        updated = state.model_copy(
            update={
                "executed_quantity": executed,
                "remaining_quantity": state.target_quantity - executed,
            }
        )
        self._executions[state.execution_id] = updated
        self._notify(updated)
        return updated

    def get_execution(self, execution_id: str) -> ExecutionStateModel:
        try:
            return self._executions[execution_id]
        except KeyError:
            raise ExecutionNotFoundError(execution_id) from None

    def list_executions(self) -> list[ExecutionStateModel]:
        """Return all tracked executions, most recent first."""
        return sorted(
            self._executions.values(),
            key=lambda state: state.start_time,
            reverse=True,
        )

    def _notify(self, state: ExecutionStateModel) -> None:
        if self._on_state_change is not None:
            self._on_state_change(state)

    @staticmethod
    def _to_order_request(
        request: ExecutionRequest,
        quantity: int,
        order_type: OrderType,
        price: Decimal | None,
        sequence: int | None = None,
    ) -> OrderRequest:
        return OrderRequest(
            client_order_id=f"{request.execution_id}-{sequence or quantity}",
            user_id=request.user_id,
            account_id=request.account_id,
            strategy_id=request.strategy_id,
            parent_order_id=request.execution_id,
            instrument=request.instrument,
            side=request.side,
            order_type=order_type,
            quantity=quantity,
            price=price,
            client_metadata={"algo": request.algorithm.value},
        )