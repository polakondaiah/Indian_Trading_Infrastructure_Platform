"""Execution gateway abstraction.

The OMS depends only on this interface, never on a concrete gateway. Concrete
adapters (paper, broker, exchange, and eventually a binary NNF adapter) must
implement :class:`ExecutionGateway` semantics.

Gateways are asynchronous and operate on domain ``Order``/``Execution``
objects, keeping the OMS exchange-neutral.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal

from trading_platform.domain.models import OrderRequest


class OrderRejectedError(Exception):
    """Raised by a gateway when it rejects an order submission."""


class OrderNotFoundError(Exception):
    """Raised by a gateway when an order id is unknown to it."""


class ExecutionGateway(ABC):
    """Interface every execution adapter must implement."""

    @abstractmethod
    async def submit_order(self, request: OrderRequest) -> str:
        """Submit an order and return the exchange-assigned order id."""

    @abstractmethod
    async def cancel_order(self, order_id: str) -> None:
        """Request cancellation of an open order."""

    @abstractmethod
    async def modify_order(
        self, order_id: str, *, quantity: int | None, price: Decimal | None
    ) -> None:
        """Request modification of an open order."""

    @abstractmethod
    async def get_open_orders(self) -> list[str]:
        """Return ids of currently open orders."""

    @abstractmethod
    async def get_positions(self) -> dict[str, int]:
        """Return instrument_id -> net quantity held at the gateway."""