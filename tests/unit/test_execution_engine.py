"""Tests for the execution engine driving slices through the OMS."""

from decimal import Decimal

import pytest

from trading_platform.domain.enums import (
    Exchange,
    ExecutionAlgorithmType,
    ExecutionState,
    InstrumentType,
    OrderType,
    Side,
)
from trading_platform.domain.models import ExecutionRequest, Instrument
from trading_platform.execution.algorithms import TWAPExecution
from trading_platform.execution.services import ExecutionEngine
from trading_platform.gateways.paper import PaperTradingGateway, SimulationConfig
from trading_platform.infrastructure.event_bus import RecordingBus
from trading_platform.oms.repositories import (
    InMemoryExecutionRepository,
    InMemoryOrderEventRepository,
    InMemoryOrderRepository,
    InMemoryPositionRepository,
    InMemoryTradeRepository,
)
from trading_platform.oms.risk import RiskEngine
from trading_platform.oms.services import OMS


def make_instrument() -> Instrument:
    return Instrument(
        instrument_id="inst-1",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
    )


def build_oms(market_price: str = "100") -> tuple[OMS, PaperTradingGateway]:
    gateway = PaperTradingGateway(
        SimulationConfig(market_price=Decimal(market_price), seed=1)
    )
    oms = OMS(
        orders=InMemoryOrderRepository(),
        order_events=InMemoryOrderEventRepository(),
        executions=InMemoryExecutionRepository(),
        trades=InMemoryTradeRepository(),
        positions=InMemoryPositionRepository(),
        risk_engine=RiskEngine(),
        gateway=gateway,
        event_bus=RecordingBus(),
    )
    gateway._on_execution = oms.on_execution
    return oms, gateway


def make_request(algorithm: ExecutionAlgorithmType, **overrides) -> ExecutionRequest:
    defaults = {
        "execution_id": "exec-1",
        "user_id": "u1",
        "account_id": "acct-1",
        "strategy_id": "twap-strategy",
        "instrument": make_instrument(),
        "side": Side.BUY,
        "target_quantity": 1000,
        "algorithm": algorithm,
        "order_type": OrderType.LIMIT,
        "limit_price": Decimal("100"),
    }
    defaults.update(overrides)
    return ExecutionRequest(**defaults)


class TestExecutionEngine:
    async def test_immediate_execution_completes(self) -> None:
        from trading_platform.execution.algorithms import ImmediateExecution

        oms, _ = build_oms()
        engine = ExecutionEngine(oms, ImmediateExecution())
        state = await engine.start(
            make_request(ExecutionAlgorithmType.IMMEDIATE, target_quantity=100)
        )
        assert state.status == ExecutionState.COMPLETED
        assert state.executed_quantity == 100
        assert state.remaining_quantity == 0

    async def test_twap_execution_slices_through_oms(self) -> None:
        oms, gateway = build_oms()
        engine = ExecutionEngine(oms, TWAPExecution())
        state = await engine.start(
            make_request(
                ExecutionAlgorithmType.TWAP,
                target_quantity=100,
                slice_count=5,
            )
        )
        assert state.status == ExecutionState.COMPLETED
        assert state.executed_quantity == 100
        assert state.remaining_quantity == 0
        # Every slice became an order that reached a terminal state.
        orders = oms.list_orders()
        assert len(orders) == 5
        assert all(o.status.value in ("FILLED", "CANCELLED", "REJECTED") for o in orders)

    async def test_twap_orders_have_parent_links(self) -> None:
        oms, _ = build_oms()
        engine = ExecutionEngine(oms, TWAPExecution())
        await engine.start(
            make_request(
                ExecutionAlgorithmType.TWAP,
                execution_id="parent-exec",
                target_quantity=100,
                slice_count=4,
            )
        )
        assert all(o.parent_order_id == "parent-exec" for o in oms.list_orders())

    async def test_position_reflects_execution(self) -> None:
        oms, _ = build_oms()
        engine = ExecutionEngine(oms, TWAPExecution())
        await engine.start(
            make_request(
                ExecutionAlgorithmType.TWAP,
                target_quantity=100,
                slice_count=2,
            )
        )
        position = oms._position_engine.get_position("acct-1", "inst-1")
        assert position is not None
        assert position.quantity == 100
        assert position.average_cost == Decimal("100")

    async def test_execution_not_found(self) -> None:
        oms, _ = build_oms()
        engine = ExecutionEngine(oms, TWAPExecution())
        with pytest.raises(Exception):
            engine.get_execution("nope")


class TestExecutionEngineMarketData:
    async def test_pov_uses_observed_volume_from_provider(self) -> None:
        from trading_platform.execution.algorithms import ParticipationExecution
        from trading_platform.market_data import SimulatedMarketDataProvider

        oms, _ = build_oms()
        provider = SimulatedMarketDataProvider(
            instruments=[make_instrument()], seed=1, reference_price=Decimal("100")
        )
        provider.simulate_step()
        volume = await provider.get_volume(make_instrument())
        assert volume > 0

        algo = ParticipationExecution(participation_rate=Decimal("1"))
        engine = ExecutionEngine(oms, algo, market_data=provider)
        state = await engine.start(
            make_request(
                ExecutionAlgorithmType.POV,
                participation_rate=Decimal("1"),
                target_quantity=100,
            )
        )
        assert state.status == ExecutionState.COMPLETED
        # Rate 1.0 => child sized to the observed volume.
        assert state.executed_quantity == volume

    async def test_pov_without_market_data_falls_back_to_target(self) -> None:
        from trading_platform.execution.algorithms import ParticipationExecution

        oms, _ = build_oms()
        algo = ParticipationExecution(participation_rate=Decimal("1"))
        engine = ExecutionEngine(oms, algo, market_data=None)
        state = await engine.start(
            make_request(
                ExecutionAlgorithmType.POV,
                participation_rate=Decimal("1"),
                target_quantity=100,
            )
        )
        assert state.status == ExecutionState.COMPLETED
        assert state.executed_quantity == 100

    async def test_pov_slices_scaled_to_observed_volume(self) -> None:
        from trading_platform.execution.algorithms import ParticipationExecution

        oms, _ = build_oms()
        # Simulate a provider that reports 200 lots of volume.
        class FakeVolumeProvider:
            async def get_volume(self, instrument) -> int:
                return 200

        algo = ParticipationExecution(participation_rate=Decimal("0.5"))
        engine = ExecutionEngine(oms, algo, market_data=FakeVolumeProvider())  # type: ignore[arg-type]
        state = await engine.start(
            make_request(
                ExecutionAlgorithmType.POV,
                participation_rate=Decimal("0.5"),
                target_quantity=1000,
            )
        )
        assert state.status == ExecutionState.COMPLETED
        orders = oms.list_orders()
        assert len(orders) == 1
        # 50% of 200 = 100, so the single slice is sized 100.
        assert orders[0].quantity == 100