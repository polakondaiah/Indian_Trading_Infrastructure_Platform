"""In-memory repository implementations.

Used as the default wiring and in unit tests. They satisfy the repository
protocols from ``oms.repositories.base``.
"""

from __future__ import annotations

from trading_platform.domain.events import OrderEvent
from trading_platform.domain.models import Execution, Order, Position, Trade


class InMemoryOrderRepository:
    def __init__(self) -> None:
        self._orders: dict[str, Order] = {}

    def add(self, order: Order) -> None:
        self._orders[order.order_id] = order

    def get(self, order_id: str) -> Order | None:
        return self._orders.get(order_id)

    def update(self, order: Order) -> None:
        self._orders[order.order_id] = order

    def list(self, *, user_id: str | None = None) -> list[Order]:
        orders = list(self._orders.values())
        if user_id is not None:
            orders = [o for o in orders if o.user_id == user_id]
        return sorted(orders, key=lambda o: o.created_at)


class InMemoryOrderEventRepository:
    def __init__(self) -> None:
        self._events: list[OrderEvent] = []

    def add(self, event: OrderEvent) -> None:
        self._events.append(event)

    def list_for_order(self, order_id: str) -> list[OrderEvent]:
        return [e for e in self._events if e.order_id == order_id]


class InMemoryExecutionRepository:
    def __init__(self) -> None:
        self._executions: dict[str, Execution] = {}

    def add(self, execution: Execution) -> None:
        self._executions[execution.execution_id] = execution

    def get(self, execution_id: str) -> Execution | None:
        return self._executions.get(execution_id)

    def list(self, *, order_id: str | None = None) -> list[Execution]:
        executions = list(self._executions.values())
        if order_id is not None:
            executions = [e for e in executions if e.order_id == order_id]
        return sorted(executions, key=lambda e: e.executed_at)


class InMemoryTradeRepository:
    def __init__(self) -> None:
        self._trades: list[Trade] = []

    def add(self, trade: Trade) -> None:
        self._trades.append(trade)

    def list(self, *, order_id: str | None = None) -> list[Trade]:
        trades = self._trades
        if order_id is not None:
            trades = [t for t in trades if t.order_id == order_id]
        return sorted(trades, key=lambda t: t.executed_at)


class InMemoryPositionRepository:
    def __init__(self) -> None:
        self._positions: dict[tuple[str, str], Position] = {}

    def get(self, account_id: str, instrument_id: str) -> Position | None:
        return self._positions.get((account_id, instrument_id))

    def put(self, position: Position) -> None:
        self._positions[(position.account_id, position.instrument_id)] = position

    def list_for_account(self, account_id: str) -> list[Position]:
        return [
            p
            for (acct, _), p in self._positions.items()
            if acct == account_id
        ]

    def all(self) -> list[Position]:
        return list(self._positions.values())