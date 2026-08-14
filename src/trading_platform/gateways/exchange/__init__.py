"""Exchange gateway namespace.

A direct-exchange adapter (e.g. the NSE NNF binary protocol) implements
``trading_platform.gateways.base.ExecutionGateway``. Not implemented in
Phase 1; the interface is designed so a future NNF adapter can plug in.
"""

from __future__ import annotations

from decimal import Decimal

from trading_platform.domain.models import OrderRequest
from trading_platform.gateways.base import ExecutionGateway

__all__ = ["ExecutionGateway"]


class NNFGateway(ExecutionGateway):
    """Placeholder for a future NSE NNF protocol adapter."""

    async def submit_order(self, request: OrderRequest) -> str:  # type: ignore[no-untyped-def]
        raise NotImplementedError("NNFGateway is a later-phase component")

    async def cancel_order(self, order_id: str) -> None:
        raise NotImplementedError("NNFGateway is a later-phase component")

    async def modify_order(
        self, order_id: str, *, quantity: int | None, price: Decimal | None
    ) -> None:
        raise NotImplementedError("NNFGateway is a later-phase component")

    async def get_open_orders(self) -> list[str]:
        raise NotImplementedError("NNFGateway is a later-phase component")

    async def get_positions(self) -> dict[str, int]:
        raise NotImplementedError("NNFGateway is a later-phase component")