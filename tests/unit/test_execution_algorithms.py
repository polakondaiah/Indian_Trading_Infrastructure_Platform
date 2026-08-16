"""Unit tests for execution planning algorithms."""

from decimal import Decimal

import pytest

from trading_platform.domain.enums import (
    Exchange,
    ExecutionAlgorithmType,
    InstrumentType,
    OrderType,
    Side,
)
from trading_platform.domain.models import ExecutionRequest, Instrument
from trading_platform.execution.algorithms import (
    IcebergExecution,
    ImmediateExecution,
    ParticipationExecution,
    PlanningError,
    TWAPExecution,
    VWAPExecution,
    build_algorithm,
)


def make_request(algorithm: ExecutionAlgorithmType, **overrides) -> ExecutionRequest:
    instrument = Instrument(
        instrument_id="inst-1",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
    )
    defaults = {
        "execution_id": "exec-1",
        "user_id": "u1",
        "account_id": "acct-1",
        "instrument": instrument,
        "side": Side.BUY,
        "target_quantity": 1000,
        "algorithm": algorithm,
        "order_type": OrderType.LIMIT,
        "limit_price": Decimal("100"),
    }
    defaults.update(overrides)
    return ExecutionRequest(**defaults)


class TestImmediate:
    def test_single_slice_full_quantity(self) -> None:
        plan = ImmediateExecution().plan(make_request(ExecutionAlgorithmType.IMMEDIATE))
        assert len(plan.slices) == 1
        assert plan.slices[0].quantity == 1000
        assert plan.slices[0].sequence == 1


class TestTWAP:
    def test_even_split(self) -> None:
        plan = TWAPExecution().plan(
            make_request(ExecutionAlgorithmType.TWAP, target_quantity=1000, slice_count=10)
        )
        assert len(plan.slices) == 10
        assert [s.quantity for s in plan.slices] == [100] * 10
        assert sum(s.quantity for s in plan.slices) == 1000

    def test_remainder_distributed_to_first_slices(self) -> None:
        plan = TWAPExecution().plan(
            make_request(ExecutionAlgorithmType.TWAP, target_quantity=103, slice_count=10)
        )
        assert sum(s.quantity for s in plan.slices) == 103
        # 103 / 10 = 10 remainder 3 -> first three slices get +1
        assert [s.quantity for s in plan.slices[:3]] == [11, 11, 11]
        assert [s.quantity for s in plan.slices[3:]] == [10] * 7

    def test_slices_are_sequential(self) -> None:
        plan = TWAPExecution().plan(
            make_request(ExecutionAlgorithmType.TWAP, target_quantity=100, slice_count=5)
        )
        assert [s.sequence for s in plan.slices] == [1, 2, 3, 4, 5]

    def test_slice_count_zero_raises(self) -> None:
        with pytest.raises(PlanningError):
            TWAPExecution().plan(
                make_request(ExecutionAlgorithmType.TWAP, target_quantity=100, slice_count=0)
            )

    def test_slice_count_too_large_raises(self) -> None:
        with pytest.raises(PlanningError):
            TWAPExecution().plan(
                make_request(ExecutionAlgorithmType.TWAP, target_quantity=5, slice_count=10)
            )


class TestParticipation:
    def test_requires_rate(self) -> None:
        with pytest.raises(PlanningError):
            ParticipationExecution().plan(
                make_request(ExecutionAlgorithmType.POV, participation_rate=None)
            )

    def test_invalid_rate(self) -> None:
        with pytest.raises(PlanningError):
            ParticipationExecution().plan(
                make_request(ExecutionAlgorithmType.POV, participation_rate=Decimal("2"))
            )

    def test_valid_rate_plans_full_target(self) -> None:
        plan = ParticipationExecution().plan(
            make_request(
                ExecutionAlgorithmType.POV,
                participation_rate=Decimal("0.2"),
                target_quantity=500,
            )
        )
        assert len(plan.slices) == 1
        assert plan.slices[0].quantity == 500


class TestParticipationObservedVolume:
    def test_observed_volume_scales_target(self) -> None:
        plan = ParticipationExecution(
            participation_rate=Decimal("0.2"), observed_volume=1000
        ).plan(
            make_request(
                ExecutionAlgorithmType.POV,
                participation_rate=Decimal("0.2"),
                target_quantity=500,
            )
        )
        # 20% of 1000 = 200, capped by target.
        assert plan.slices[0].quantity == 200

    def test_observed_volume_capped_by_target(self) -> None:
        plan = ParticipationExecution(
            participation_rate=Decimal("0.5"), observed_volume=10000
        ).plan(
            make_request(
                ExecutionAlgorithmType.POV,
                participation_rate=Decimal("0.5"),
                target_quantity=100,
            )
        )
        assert plan.slices[0].quantity == 100

    def test_observed_volume_rounds_down_to_at_least_one(self) -> None:
        plan = ParticipationExecution(
            participation_rate=Decimal("0.01"), observed_volume=50
        ).plan(
            make_request(
                ExecutionAlgorithmType.POV,
                participation_rate=Decimal("0.01"),
                target_quantity=500,
            )
        )
        assert plan.slices[0].quantity >= 1

    def test_zero_volume_falls_back_to_full_target(self) -> None:
        plan = ParticipationExecution(
            participation_rate=Decimal("0.2"), observed_volume=0
        ).plan(
            make_request(
                ExecutionAlgorithmType.POV,
                participation_rate=Decimal("0.2"),
                target_quantity=500,
            )
        )
        assert plan.slices[0].quantity == 500

    def test_none_volume_falls_back_to_full_target(self) -> None:
        plan = ParticipationExecution(
            participation_rate=Decimal("0.2"), observed_volume=None
        ).plan(
            make_request(
                ExecutionAlgorithmType.POV,
                participation_rate=Decimal("0.2"),
                target_quantity=500,
            )
        )
        assert plan.slices[0].quantity == 500


class TestBuildAlgorithm:
    def test_build_immediate(self) -> None:
        assert isinstance(
            build_algorithm(ExecutionAlgorithmType.IMMEDIATE), ImmediateExecution
        )

    def test_build_twap(self) -> None:
        assert isinstance(build_algorithm(ExecutionAlgorithmType.TWAP), TWAPExecution)

    def test_build_vwap(self) -> None:
        assert isinstance(build_algorithm(ExecutionAlgorithmType.VWAP), VWAPExecution)

    def test_build_pov_with_rate(self) -> None:
        algo = build_algorithm(ExecutionAlgorithmType.POV, participation_rate=Decimal("0.1"))
        assert isinstance(algo, ParticipationExecution)
        assert algo._participation_rate == Decimal("0.1")

    def test_build_iceberg(self) -> None:
        assert isinstance(
            build_algorithm(ExecutionAlgorithmType.ICEBERG), IcebergExecution
        )


class TestVWAP:
    def test_slice_count_splits_by_volume_weights(self) -> None:
        plan = VWAPExecution().plan(
            make_request(
                ExecutionAlgorithmType.VWAP,
                target_quantity=100,
                slice_count=5,
            )
        )
        assert len(plan.slices) == 5
        # U-shaped weights for 5 slices: [5, 4, 3, 4, 5] (total 21).
        assert [s.quantity for s in plan.slices] == [24, 19, 14, 19, 24]
        assert sum(s.quantity for s in plan.slices) == 100

    def test_derives_slice_count_from_duration(self) -> None:
        plan = VWAPExecution().plan(
            make_request(
                ExecutionAlgorithmType.VWAP,
                target_quantity=100,
                duration_seconds=4,
            )
        )
        assert len(plan.slices) == 4
        assert sum(s.quantity for s in plan.slices) == 100

    def test_slices_are_sequential(self) -> None:
        plan = VWAPExecution().plan(
            make_request(
                ExecutionAlgorithmType.VWAP,
                target_quantity=100,
                slice_count=5,
            )
        )
        assert [s.sequence for s in plan.slices] == [1, 2, 3, 4, 5]

    def test_mid_day_slices_are_lighter(self) -> None:
        plan = VWAPExecution().plan(
            make_request(
                ExecutionAlgorithmType.VWAP,
                target_quantity=100,
                slice_count=7,
            )
        )
        quantities = [s.quantity for s in plan.slices]
        # U-shape: the middle slice is the lightest.
        assert quantities[3] == min(quantities)

    def test_requires_slice_count_or_duration(self) -> None:
        with pytest.raises(PlanningError):
            VWAPExecution().plan(
                make_request(ExecutionAlgorithmType.VWAP, slice_count=None, duration_seconds=None)
            )

    def test_zero_slice_count_raises(self) -> None:
        with pytest.raises(PlanningError):
            VWAPExecution().plan(
                make_request(ExecutionAlgorithmType.VWAP, slice_count=0)
            )

    def test_plan_sums_exactly_to_target(self) -> None:
        for target in (1, 7, 100, 1000):
            plan = VWAPExecution().plan(
                make_request(
                    ExecutionAlgorithmType.VWAP,
                    target_quantity=target,
                    slice_count=10,
                )
            )
            assert sum(s.quantity for s in plan.slices) == target


class TestIceberg:
    def test_slices_capped_at_display_quantity(self) -> None:
        plan = IcebergExecution().plan(
            make_request(
                ExecutionAlgorithmType.ICEBERG,
                target_quantity=100,
                display_quantity=20,
            )
        )
        assert len(plan.slices) == 5
        assert [s.quantity for s in plan.slices] == [20] * 5

    def test_final_slice_carries_remainder(self) -> None:
        plan = IcebergExecution().plan(
            make_request(
                ExecutionAlgorithmType.ICEBERG,
                target_quantity=100,
                display_quantity=30,
            )
        )
        assert len(plan.slices) == 4
        assert [s.quantity for s in plan.slices] == [30, 30, 30, 10]

    def test_slices_are_sequential(self) -> None:
        plan = IcebergExecution().plan(
            make_request(
                ExecutionAlgorithmType.ICEBERG,
                target_quantity=100,
                display_quantity=25,
            )
        )
        assert [s.sequence for s in plan.slices] == [1, 2, 3, 4]

    def test_requires_display_quantity(self) -> None:
        with pytest.raises(PlanningError):
            IcebergExecution().plan(
                make_request(ExecutionAlgorithmType.ICEBERG, display_quantity=None)
            )

    def test_display_quantity_must_be_smaller_than_target(self) -> None:
        with pytest.raises(PlanningError):
            IcebergExecution().plan(
                make_request(
                    ExecutionAlgorithmType.ICEBERG,
                    target_quantity=50,
                    display_quantity=50,
                )
            )

    def test_plan_sums_exactly_to_target(self) -> None:
        plan = IcebergExecution().plan(
            make_request(
                ExecutionAlgorithmType.ICEBERG,
                target_quantity=99,
                display_quantity=10,
            )
        )
        assert sum(s.quantity for s in plan.slices) == 99