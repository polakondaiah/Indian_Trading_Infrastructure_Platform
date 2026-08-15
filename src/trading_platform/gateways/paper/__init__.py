"""Deterministic paper trading simulation.

The :class:`PaperSimulator` decides, up front and without awaiting, what an
order will do: whether it is rejected, how many fills it produces, and at what
prices. All randomness flows through a seeded ``random.Random`` so tests are
reproducible. The async :class:`PaperTradingGateway` schedules the planned
events through the asyncio loop.

When a market data provider is supplied the gateway runs in a market-driven
mode: fills are priced against the live bid/ask and sized by available quote
quantity. Without a provider, the reference-price behaviour below is used,
preserving full backward compatibility.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal

from pydantic import BaseModel

from trading_platform.domain.enums import OrderType, Side
from trading_platform.domain.models import Execution, Instrument, OrderRequest
from trading_platform.gateways.base import ExecutionGateway, OrderRejectedError
from trading_platform.market_data import MarketDataProvider


class SimulationConfig(BaseModel):
    """Tunables controlling paper market behaviour.

    Latencies are simulated with ``asyncio.sleep``; set them to 0 for
    deterministic tests.
    """

    ack_latency_ms: int = 0
    fill_latency_ms: int = 0
    partial_fill_probability: float = 0.0
    rejection_probability: float = 0.0
    #: Reference/last price used to decide marketability of limit orders.
    market_price: Decimal = Decimal("100")
    seed: int | None = None


@dataclass
class PlannedFill:
    quantity: int
    price: Decimal


@dataclass
class FillPlan:
    exchange_order_id: str
    ack_delay_ms: int
    fills: list[PlannedFill] = field(default_factory=list)
    rejected: bool = False
    reject_reason: str = ""


class PaperSimulator:
    """Pure fill/reject planner. No I/O; fully deterministic given a seed."""

    def __init__(self, config: SimulationConfig) -> None:
        self.config = config
        self._rng = random.Random(config.seed)
        self._order_counter = 0

    def plan_order(self, request: OrderRequest) -> FillPlan:
        """Produce the fill plan for ``request`` without side effects."""
        self._order_counter += 1
        exchange_order_id = f"PAPER-{self._order_counter:06d}"

        if self._rng.random() < self.config.rejection_probability:
            return FillPlan(
                exchange_order_id=exchange_order_id,
                ack_delay_ms=self.config.ack_latency_ms,
                rejected=True,
                reject_reason="simulated exchange rejection",
            )

        fills = self._plan_fills(request)
        return FillPlan(
            exchange_order_id=exchange_order_id,
            ack_delay_ms=self.config.ack_latency_ms,
            fills=fills,
        )

    def _plan_fills(self, request: OrderRequest) -> list[PlannedFill]:
        """Decide whether and how an order fills against the reference price."""
        market = self.config.market_price

        if not self._is_marketable(request, market):
            # Limit order resting away from the market: no fills yet.
            return []

        fill_price = self._fill_price(request, market)

        if self._rng.random() >= self.config.partial_fill_probability:
            return [PlannedFill(quantity=request.quantity, price=fill_price)]

        # Partial fills: split into two chunks with the remainder last.
        first = self._rng.randint(1, request.quantity - 1)
        second = request.quantity - first
        return [
            PlannedFill(quantity=first, price=fill_price),
            PlannedFill(quantity=second, price=fill_price),
        ]

    @staticmethod
    def _is_marketable(request: OrderRequest, market: Decimal) -> bool:
        if request.order_type == OrderType.MARKET:
            return True
        if request.price is None:
            return True
        if request.side == Side.BUY:
            return request.price >= market
        return request.price <= market

    @staticmethod
    def _fill_price(request: OrderRequest, market: Decimal) -> Decimal:
        if request.order_type == OrderType.MARKET:
            return market
        return request.price or market

    # ------------------------------------------------------- market mode

    def plan_order_against_market(
        self, request: OrderRequest, bid: Decimal, ask: Decimal, bid_qty: int, ask_qty: int
    ) -> FillPlan:
        """Decide fills from a live quote instead of the reference price.

        MARKET BUY  -> fills against the ask, up to ask_qty.
        MARKET SELL -> fills against the bid, up to bid_qty.
        LIMIT BUY   -> eligible when ask <= limit price, sized by ask_qty.
        LIMIT SELL  -> eligible when bid >= limit price, sized by bid_qty.

        An eligible order fills fully if the available quantity is sufficient,
        otherwise it receives a deterministic partial fill for the available
        quantity. An ineligible limit order produces no fills and stays open.
        """
        self._order_counter += 1
        exchange_order_id = f"PAPER-{self._order_counter:06d}"

        if self._rng.random() < self.config.rejection_probability:
            return FillPlan(
                exchange_order_id=exchange_order_id,
                ack_delay_ms=self.config.ack_latency_ms,
                rejected=True,
                reject_reason="simulated exchange rejection",
            )

        fill_qty, fill_price = self._market_eligibility(request, bid, ask, bid_qty, ask_qty)
        fills = []
        if fill_qty > 0:
            fills.append(PlannedFill(quantity=fill_qty, price=fill_price))
        return FillPlan(
            exchange_order_id=exchange_order_id,
            ack_delay_ms=self.config.ack_latency_ms,
            fills=fills,
        )

    @staticmethod
    def _market_eligibility(
        request: OrderRequest, bid: Decimal, ask: Decimal, bid_qty: int, ask_qty: int
    ) -> tuple[int, Decimal]:
        """Return (fill_quantity, fill_price) under the live quote, or (0, 0)."""
        if request.order_type == OrderType.MARKET:
            if request.side == Side.BUY:
                qty = min(request.quantity, ask_qty)
                return (qty, ask)
            qty = min(request.quantity, bid_qty)
            return (qty, bid)
        # Limit order.
        if request.price is None:
            return (0, Decimal("0"))
        if request.side == Side.BUY and ask <= request.price:
            return (min(request.quantity, ask_qty), ask)
        if request.side == Side.SELL and bid >= request.price:
            return (min(request.quantity, bid_qty), bid)
        return (0, Decimal("0"))


class PaperTradingGateway(ExecutionGateway):
    """A deterministic, asyncio-based paper execution gateway.

    The OMS supplies ``on_execution``; the gateway schedules fill events and
    awaits the callback for each planned fill.
    """

    def __init__(
        self,
        config: SimulationConfig,
        on_execution: Callable[[Execution], Awaitable[object]] | None = None,
        market_data: MarketDataProvider | None = None,
    ) -> None:
        self.config = config
        self._simulator = PaperSimulator(config)
        self._on_execution = on_execution
        self._market_data = market_data
        self._open: dict[str, OrderRequest] = {}
        #: Number of fills already scheduled per exchange order id.
        self._scheduled: dict[str, int] = {}
        self._tasks: set[asyncio.Task] = set()
        self._sequence = 0

    def set_execution_handler(
        self, handler: Callable[[Execution], Awaitable[object]]
    ) -> None:
        """Register the callback that receives simulated fills."""
        self._on_execution = handler

    async def submit_order(self, request: OrderRequest) -> str:
        plan = await self._plan(request)
        if plan.rejected:
            raise OrderRejectedError(plan.reject_reason)
        self._open[plan.exchange_order_id] = request
        self._scheduled[plan.exchange_order_id] = len(plan.fills)
        for fill in plan.fills:
            self._schedule_fill(plan.exchange_order_id, request, fill)
        return plan.exchange_order_id

    async def _plan(self, request: OrderRequest) -> FillPlan:
        """Plan fills, using live market data when available."""
        if self._market_data is not None:
            instrument = Instrument(
                instrument_id=request.instrument.instrument_id,
                exchange=request.instrument.exchange,
                symbol=request.instrument.symbol,
                instrument_type=request.instrument.instrument_type,
            )
            quote = await self._market_data.get_quote(instrument)
            if quote is not None and quote.bid_price is not None and quote.ask_price is not None:
                return self._simulator.plan_order_against_market(
                    request,
                    bid=quote.bid_price,
                    ask=quote.ask_price,
                    bid_qty=quote.bid_quantity,
                    ask_qty=quote.ask_quantity,
                )
        return self._simulator.plan_order(request)

    def _schedule_fill(
        self, exchange_order_id: str, request: OrderRequest, fill: PlannedFill
    ) -> None:
        async def _deliver() -> None:
            if self.config.fill_latency_ms:
                await asyncio.sleep(self.config.fill_latency_ms / 1000)
            if exchange_order_id not in self._open:
                return  # cancelled before the fill landed
            self._sequence += 1
            execution = Execution(
                execution_id=f"EXEC-{self._sequence:06d}",
                order_id=request.client_order_id,
                exchange_order_id=exchange_order_id,
                side=request.side,
                quantity=fill.quantity,
                price=fill.price,
            )
            if self._on_execution is not None:
                await self._on_execution(execution)
            if self._is_complete(request, fill):
                self._open.pop(exchange_order_id, None)

        task = asyncio.create_task(_deliver())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @staticmethod
    def _is_complete(request: OrderRequest, fill: PlannedFill) -> bool:
        return fill.quantity >= request.quantity

    async def cancel_order(self, order_id: str) -> None:
        # Remove from open book; in-flight fills for it are dropped because
        # they check membership before delivering.
        self._open.pop(order_id, None)

    async def modify_order(
        self, order_id: str, *, quantity: int | None, price: Decimal | None
    ) -> None:
        request = self._open.get(order_id)
        if request is None:
            raise KeyError(order_id)
        if quantity is not None:
            request = request.model_copy(update={"quantity": quantity})
        if price is not None:
            request = request.model_copy(update={"price": price})
        self._open[order_id] = request
        # A modified resting order may become marketable; re-plan only if no
        # fills were scheduled yet (no in-flight fills to double-count).
        if self._scheduled.get(order_id, 0) == 0:
            plan = self._simulator.plan_order(request)
            if not plan.rejected and plan.fills:
                self._scheduled[order_id] = len(plan.fills)
                for fill in plan.fills:
                    self._schedule_fill(order_id, request, fill)

    async def get_open_orders(self) -> list[str]:
        return list(self._open.keys())

    async def get_positions(self) -> dict[str, int]:
        raise NotImplementedError(
            "Paper gateway does not track positions; the OMS position service does"
        )

    async def wait_idle(self) -> None:
        """Wait until all scheduled fills have been delivered."""
        if self._tasks:
            await asyncio.gather(*list(self._tasks))