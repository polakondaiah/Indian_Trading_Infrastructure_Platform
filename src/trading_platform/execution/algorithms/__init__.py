"""Execution planning algorithms.

Algorithms turn a high-level :class:`ExecutionRequest` into a deterministic
:class:`ExecutionPlan` of child slices. The actual execution of slices happens
through the OMS (never directly to a gateway). All algorithms are pure:
planning does not require network or wall-clock timing.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal

from trading_platform.domain.enums import ExecutionAlgorithmType
from trading_platform.domain.models import ExecutionPlan, ExecutionRequest, ExecutionSlice


class PlanningError(Exception):
    """Raised when an execution request cannot be planned."""


class ExecutionAlgorithm(ABC):
    @abstractmethod
    def plan(self, request: ExecutionRequest) -> ExecutionPlan:
        """Produce the full slice plan for ``request``."""


class ImmediateExecution(ExecutionAlgorithm):
    """Submit the entire quantity as one slice immediately."""

    def plan(self, request: ExecutionRequest) -> ExecutionPlan:
        return ExecutionPlan(
            execution_id=request.execution_id,
            slices=[
                ExecutionSlice(
                    execution_id=request.execution_id,
                    sequence=1,
                    quantity=request.target_quantity,
                    order_type=request.order_type,
                    price=request.limit_price,
                )
            ],
        )


class TWAPExecution(ExecutionAlgorithm):
    """Time-weighted average price: split quantity evenly across slices."""

    def plan(self, request: ExecutionRequest) -> ExecutionPlan:
        if request.slice_count is None or request.slice_count < 1:
            raise PlanningError("TWAP requires slice_count >= 1")
        base, remainder = divmod(request.target_quantity, request.slice_count)
        if base == 0:
            raise PlanningError(
                f"slice_count {request.slice_count} too large for quantity "
                f"{request.target_quantity}"
            )
        slices = [
            ExecutionSlice(
                execution_id=request.execution_id,
                sequence=i,
                quantity=base + (1 if i <= remainder else 0),
                order_type=request.order_type,
                price=request.limit_price,
            )
            for i in range(1, request.slice_count + 1)
        ]
        return ExecutionPlan(execution_id=request.execution_id, slices=slices)


class ParticipationExecution(ExecutionAlgorithm):
    """Participation of order (POV): scales target by observed volume.

    Without a live market feed the planned size is simply the requested
    quantity scaled to the provided participation rate; the running planner
    re-fetches volume via ``MarketDataProvider`` at runtime.
    """

    def __init__(self, participation_rate: Decimal | None = None) -> None:
        self._participation_rate = participation_rate

    def plan(self, request: ExecutionRequest) -> ExecutionPlan:
        rate = request.participation_rate or self._participation_rate
        if rate is None:
            raise PlanningError("participation_rate is required")
        if not Decimal("0") < rate <= Decimal("1"):
            raise PlanningError("participation_rate must be in (0, 1]")
        # Without a volume source we slice the target across a single slice;
        # a live planner can subdivide using observed volume.
        return ExecutionPlan(
            execution_id=request.execution_id,
            slices=[
                ExecutionSlice(
                    execution_id=request.execution_id,
                    sequence=1,
                    quantity=request.target_quantity,
                    order_type=request.order_type,
                    price=request.limit_price,
                )
            ],
        )


def build_algorithm(
    algorithm_type: ExecutionAlgorithmType, **kwargs: object
) -> ExecutionAlgorithm:
    if algorithm_type == ExecutionAlgorithmType.IMMEDIATE:
        return ImmediateExecution()
    if algorithm_type == ExecutionAlgorithmType.TWAP:
        return TWAPExecution()
    if algorithm_type == ExecutionAlgorithmType.POV:
        rate = kwargs.get("participation_rate")
        participation_rate = Decimal(str(rate)) if rate is not None else None
        return ParticipationExecution(participation_rate=participation_rate)
    raise PlanningError(f"unknown algorithm: {algorithm_type}")