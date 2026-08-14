"""Composition root: wires the OMS, gateway, repositories and event bus.

A simple in-process container keeps global wiring out of components. The API
layer receives an ``AppContext`` via the dependency in ``api.context``.
"""

from __future__ import annotations

from trading_platform.api.context import AppContext, set_context
from trading_platform.config import Settings
from trading_platform.domain.enums import ExecutionAlgorithmType
from trading_platform.execution.algorithms import build_algorithm
from trading_platform.execution.services import ExecutionEngine
from trading_platform.gateways.paper import PaperTradingGateway, SimulationConfig
from trading_platform.infrastructure.event_bus import EventBus
from trading_platform.oms.repositories import (
    InMemoryExecutionRepository,
    InMemoryOrderEventRepository,
    InMemoryOrderRepository,
    InMemoryPositionRepository,
    InMemoryTradeRepository,
)
from trading_platform.oms.risk import RiskEngine
from trading_platform.oms.services import OMS
from trading_platform.positions import PositionEngine


def build_context(settings: Settings) -> AppContext:
    event_bus = EventBus()

    orders = InMemoryOrderRepository()
    order_events = InMemoryOrderEventRepository()
    executions = InMemoryExecutionRepository()
    trades = InMemoryTradeRepository()
    positions = InMemoryPositionRepository()
    position_engine = PositionEngine(positions)

    gateway = PaperTradingGateway(
        SimulationConfig(
            ack_latency_ms=settings.ack_latency_ms,
            fill_latency_ms=settings.fill_latency_ms,
            partial_fill_probability=settings.partial_fill_probability,
            rejection_probability=settings.rejection_probability,
            market_price=settings.market_price,
            seed=settings.sim_seed,
        )
    )

    oms = OMS(
        orders=orders,
        order_events=order_events,
        executions=executions,
        trades=trades,
        positions=positions,
        risk_engine=RiskEngine(),
        gateway=gateway,
        event_bus=event_bus,
        position_engine=position_engine,
    )
    gateway._on_execution = oms.on_execution

    execution_engine = ExecutionEngine(
        oms, build_algorithm(ExecutionAlgorithmType.TWAP)
    )

    context = AppContext(
        oms=oms,
        position_engine=position_engine,
        execution_engine=execution_engine,
    )
    set_context(context)
    return context