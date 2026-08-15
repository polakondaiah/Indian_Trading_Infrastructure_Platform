"""Order routing across multiple execution gateways.

The OMS talks to a single :class:`ExecutionGateway`; :class:`OrderRouter` is
itself one of those gateways, dispatching each order to one of several
registered gateways based on routing rules (:class:`Route`). This lets the
platform connect to multiple venues/brokers at once and direct each order to
the gateway that can serve it (e.g. NNF for NSE derivatives, paper as default)
without changing the OMS at all.

Routes are evaluated in registration order; the first route whose predicates
match the order is used. A default route (or explicit default gateway) catches
everything else. Once an order is submitted the router remembers which gateway
owns its exchange order id so later ``cancel_order``/``modify_order`` calls
reach the same gateway.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal

from trading_platform.domain.enums import Exchange, InstrumentType
from trading_platform.domain.models import Execution, OrderRequest
from trading_platform.gateways.base import ExecutionGateway

#: Callback signature concrete gateways accept for execution reports.
ExecutionHandler = Callable[[Execution], Awaitable[object]]


class NoRouteError(Exception):
    """Raised when no route matches an order and no default route is set."""


@dataclass
class Route:
    """A named routing rule mapping matching orders to a gateway.

    Empty predicate sets match everything. ``is_default`` marks the catch-all
    route used when no other route matches.
    """

    name: str
    gateway: ExecutionGateway
    exchanges: set[Exchange] = field(default_factory=set)
    symbols: set[str] = field(default_factory=set)
    accounts: set[str] = field(default_factory=set)
    instrument_types: set[InstrumentType] = field(default_factory=set)
    is_default: bool = False

    def matches(self, request: OrderRequest) -> bool:
        if self.exchanges and request.instrument.exchange not in self.exchanges:
            return False
        if self.symbols and request.instrument.symbol not in self.symbols:
            return False
        if self.accounts and request.account_id not in self.accounts:
            return False
        if self.instrument_types:
            return request.instrument.instrument_type in self.instrument_types
        return True


class OrderRouter(ExecutionGateway):
    """An :class:`ExecutionGateway` that dispatches orders by routing rules."""

    def __init__(self) -> None:
        self._routes: list[Route] = []
        self._owners: dict[str, ExecutionGateway] = {}
        self._handler: ExecutionHandler | None = None

    @property
    def routes(self) -> list[Route]:
        return list(self._routes)

    def add_route(self, route: Route) -> None:
        """Register a route; later routes have lower priority than earlier ones."""
        self._routes.append(route)
        if self._handler is not None:
            self._wire_handler(route.gateway, self._handler)

    def add_default(self, name: str, gateway: ExecutionGateway) -> None:
        """Register (or replace) the catch-all default route."""
        for existing in self._routes:
            if existing.is_default:
                existing.name = name
                existing.gateway = gateway
                return
        self._routes.append(Route(name=name, gateway=gateway, is_default=True))
        if self._handler is not None:
            self._wire_handler(gateway, self._handler)

    def route_for(self, request: OrderRequest) -> ExecutionGateway:
        for route in self._routes:
            if route.matches(request):
                return route.gateway
        raise NoRouteError(
            f"no route matches exchange={request.instrument.exchange}, "
            f"symbol={request.instrument.symbol}, account={request.account_id}"
        )

    def route_name(self, request: OrderRequest) -> str:
        for route in self._routes:
            if route.matches(request):
                return route.name
        raise NoRouteError(
            f"no route matches exchange={request.instrument.exchange}, "
            f"symbol={request.instrument.symbol}, account={request.account_id}"
        )

    # ------------------------------------------------------------- dispatch

    async def submit_order(self, request: OrderRequest) -> str:
        gateway = self.route_for(request)
        exchange_order_id = await gateway.submit_order(request)
        self._owners[exchange_order_id] = gateway
        return exchange_order_id

    async def cancel_order(self, order_id: str) -> None:
        gateway = self._resolve_owner(order_id)
        await gateway.cancel_order(order_id)

    async def modify_order(
        self, order_id: str, *, quantity: int | None, price: Decimal | None
    ) -> None:
        gateway = self._resolve_owner(order_id)
        await gateway.modify_order(order_id, quantity=quantity, price=price)

    async def get_open_orders(self) -> list[str]:
        open_orders: list[str] = []
        for gateway in self._unique_gateways():
            try:
                open_orders.extend(await gateway.get_open_orders())
            except NotImplementedError:
                continue
        return open_orders

    async def get_positions(self) -> dict[str, int]:
        positions: dict[str, int] = {}
        for gateway in self._unique_gateways():
            try:
                positions.update(await gateway.get_positions())
            except NotImplementedError:
                continue
        return positions

    # ---------------------------------------------------------- execution

    def set_execution_handler(self, handler: ExecutionHandler) -> None:
        """Register the fill callback and forward it to every route gateway."""
        self._handler = handler
        for gateway in self._unique_gateways():
            self._wire_handler(gateway, handler)

    # ------------------------------------------------------------- helpers

    @staticmethod
    def _wire_handler(gateway: ExecutionGateway, handler: ExecutionHandler) -> None:
        setter = getattr(gateway, "set_execution_handler", None)
        if setter is not None:
            setter(handler)

    def _resolve_owner(self, order_id: str) -> ExecutionGateway:
        owner = self._owners.get(order_id)
        if owner is not None:
            return owner
        for route in self._routes:
            if route.is_default:
                return route.gateway
        raise NoRouteError(f"no gateway owns order {order_id}")

    def _unique_gateways(self) -> list[ExecutionGateway]:
        seen: set[int] = set()
        gateways: list[ExecutionGateway] = []
        for route in self._routes:
            if id(route.gateway) not in seen:
                seen.add(id(route.gateway))
                gateways.append(route.gateway)
        return gateways
