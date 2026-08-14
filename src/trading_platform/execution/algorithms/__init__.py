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

    ``observed_volume`` is the market volume observed since the execution
    started (supplied by the execution engine from a market data provider).
    When available, the planned size is the participation rate of the observed
    volume, capped by the remaining target. When volume is unavailable the
    planned size falls back to the requested target (single slice).
    """

    def __init__(
        self,
        participation_rate: Decimal | None = None,
        observed_volume: int | None = None,
    ) -> None:
        self._participation_rate = participation_rate
        self._observed_volume = observed_volume

    def plan(self, request: ExecutionRequest) -> ExecutionPlan:
        rate = request.participation_rate or self._participation_rate
        if rate is None:
            raise PlanningError("participation_rate is required")
        if not Decimal("0") < rate <= Decimal("1"):
            raise PlanningError("participation_rate must be in (0, 1]")

        planned = self._planned_quantity(request.target_quantity, rate)
        return ExecutionPlan(
            execution_id=request.execution_id,
            slices=[
                ExecutionSlice(
                    execution_id=request.execution_id,
                    sequence=1,
                    quantity=planned,
                    order_type=request.order_type,
                    price=request.limit_price,
                )
            ],
        )

    def _planned_quantity(self, target_quantity: int, rate: Decimal) -> int:
        """Size the child order from observed volume, falling back to target."""
        volume = self._observed_volume
        if volume is not None and volume > 0:
            planned = int(Decimal(volume) * rate)
            return min(max(planned, 1), target_quantity)
        # No volume source: submit the full target as a single slice.
        return target_quantity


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