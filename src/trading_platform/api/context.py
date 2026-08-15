"""Holds the application context for the API layer.

The context is populated at app startup and injected into routes via
FastAPI dependencies, keeping the API layer decoupled from the composition
root.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from trading_platform.execution.services import ExecutionEngine
from trading_platform.oms.services import OMS
from trading_platform.positions import PositionEngine


@dataclass
class AppContext:
    oms: OMS
    position_engine: PositionEngine
    execution_engine: ExecutionEngine
    extra: dict = field(default_factory=dict)


_context: AppContext | None = None


def set_context(context: AppContext) -> None:
    global _context
    _context = context


def get_context() -> AppContext:
    if _context is None:
        raise RuntimeError("application context is not initialised")
    return _context


def reset_context() -> None:
    """Clear the application context (app shutdown / test isolation)."""
    global _context
    _context = None