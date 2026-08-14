"""Position accounting engine.

Consumes trade/execution events and maintains positions keyed by
(account_id, instrument_id). Implements average-cost accounting:

- Buys add to quantity and recompute average cost as a weighted average.
- Sells reduce quantity; realized P&L is booked against the average cost.
- A sell that would close a long position books the closing leg.

The engine is independent of the Trading UI and of any gateway.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Protocol

from trading_platform.domain.enums import Side
from trading_platform.domain.models import Position, Trade


class PositionStore(Protocol):
    """Persistence abstraction the position engine writes through."""

    def get(self, account_id: str, instrument_id: str) -> Position | None: ...
    def put(self, position: Position) -> None: ...
    def all(self) -> list[Position]: ...


class InMemoryPositionStore:
    """Simple in-memory store used by tests and the default wiring."""

    def __init__(self) -> None:
        self._positions: dict[tuple[str, str], Position] = {}

    def get(self, account_id: str, instrument_id: str) -> Position | None:
        return self._positions.get((account_id, instrument_id))

    def put(self, position: Position) -> None:
        self._positions[(position.account_id, position.instrument_id)] = position

    def all(self) -> list[Position]:
        return list(self._positions.values())


class PositionEngine:
    """Maintains positions by applying trades sequentially."""

    def __init__(
        self,
        store: PositionStore,
        on_update: Callable[[Position], None] | None = None,
    ) -> None:
        self._store = store
        self._on_update = on_update

    def _notify(self, position: Position) -> None:
        if self._on_update is not None:
            self._on_update(position)

    def apply_trade(self, trade: Trade) -> Position:
        position = self._store.get(trade.account_id, trade.instrument_id)
        if position is None:
            position = Position(
                account_id=trade.account_id,
                instrument_id=trade.instrument_id,
                exchange=trade.exchange,
                symbol=trade.symbol,
            )

        position = self._apply(trade, position)
        self._store.put(position)
        self._notify(position)
        return position

    def _apply(self, trade: Trade, position: Position) -> Position:
        price = trade.price
        quantity = trade.quantity

        if trade.side == Side.BUY:
            position = position.model_copy(
                update={
                    "quantity": position.quantity + quantity,
                    "average_cost": self._weighted_avg(
                        position.quantity,
                        position.average_cost,
                        quantity,
                        price,
                    ),
                    "updated_at": trade.executed_at,
                }
            )
        else:  # SELL
            if position.quantity < quantity:
                raise ValueError(
                    f"Cannot sell {quantity} when position is {position.quantity}"
                )
            realized = (price - position.average_cost) * quantity
            position = position.model_copy(
                update={
                    "quantity": position.quantity - quantity,
                    "realized_pnl": position.realized_pnl + realized,
                    "updated_at": trade.executed_at,
                }
            )

        if position.last_price is not None:
            unrealized = (
                position.last_price - position.average_cost
            ) * position.quantity
            position = position.model_copy(update={"unrealized_pnl": unrealized})
        return position

    @staticmethod
    def _weighted_avg(
        old_qty: int, old_price: Decimal, new_qty: int, new_price: Decimal
    ) -> Decimal:
        total = old_qty + new_qty
        if total == 0:
            return Decimal("0")
        return (old_qty * old_price + new_qty * new_price) / total

    def update_market_price(
        self, account_id: str, instrument_id: str, last_price: Decimal
    ) -> Position | None:
        """Refresh the unrealized P&L using an observed market price."""
        position = self._store.get(account_id, instrument_id)
        if position is None:
            return None
        position = position.model_copy(
            update={
                "last_price": last_price,
                "unrealized_pnl": (last_price - position.average_cost)
                * position.quantity,
            }
        )
        self._store.put(position)
        self._notify(position)
        return position

    def get_position(self, account_id: str, instrument_id: str) -> Position | None:
        return self._store.get(account_id, instrument_id)

    def store(self) -> PositionStore:
        return self._store