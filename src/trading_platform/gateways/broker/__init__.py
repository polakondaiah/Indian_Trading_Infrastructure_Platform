"""Broker gateway namespace.

A broker adapter (e.g. a REST-based broker API) implements
``trading_platform.gateways.base.ExecutionGateway``. No implementation is
provided in Phase 1.
"""

from __future__ import annotations

from decimal import Decimal

from trading_platform.domain.models import OrderRequest
from trading_platform.gateways.base import ExecutionGateway

__all__ = ["ExecutionGateway"]


class BrokerGateway(ExecutionGateway):
    """Placeholder for a broker-facing adapter."""

    async def submit_order(self, request: OrderRequest) -> str:  # type: ignore[no-untyped-def]
        raise NotImplementedError("BrokerGateway is a later-phase component")

    async def cancel_order(self, order_id: str) -> None:
        raise NotImplementedError("BrokerGateway is a later-phase component")

    async def modify_order(
        self, order_id: str, *, quantity: int | None, price: Decimal | None
    ) -> None:
        raise NotImplementedError("BrokerGateway is a later-phase component")

    async def get_open_orders(self) -> list[str]:
        raise NotImplementedError("BrokerGateway is a later-phase component")

    async def get_positions(self) -> dict[str, int]:
        raise NotImplementedError("BrokerGateway is a later-phase component")