"""Market data provider abstraction and a deterministic simulated provider.

The market data layer is independent of the OMS, any broker and any specific
data vendor. Providers publish quotes, market trades and aggregated snapshots
for instruments. ``SimulatedMarketDataProvider`` is the only concrete provider
shipped in this phase; future broker/exchange providers implement the same
interface.

Providers must be deterministic: all randomness flows through a seeded
``random.Random`` so tests are reproducible. Events are published on the
existing event bus (or to a registered consumer callback) so the layer stays
decoupled from consumers.
"""

from __future__ import annotations

import asyncio
import contextlib
import random
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal

from trading_platform.domain.events import (
    DomainEvent,
    MarketSnapshotUpdated,
    MarketTradeReceived,
    QuoteUpdated,
)
from trading_platform.domain.models import (
    Instrument,
    MarketSnapshot,
    MarketTrade,
    Quote,
)


class MarketDataProvider(ABC):
    """Interface for market data providers."""

    @abstractmethod
    async def get_last_price(self, instrument: Instrument) -> Decimal:
        """Return the last traded price for an instrument."""

    @abstractmethod
    async def get_volume(self, instrument: Instrument) -> int:
        """Return the traded volume for an instrument."""

    @abstractmethod
    async def get_quote(self, instrument: Instrument) -> Quote | None:
        """Return the latest quote for an instrument, if one exists."""

    @abstractmethod
    async def get_snapshot(self, instrument: Instrument) -> MarketSnapshot | None:
        """Return the latest market snapshot for an instrument, if any."""

    @abstractmethod
    async def subscribe(
        self, consumer: Callable[[DomainEvent], Awaitable[None]]
    ) -> None:
        """Register an async consumer for market data events."""

    @abstractmethod
    async def subscribe_market_data(self, instrument: Instrument) -> None:
        """Begin streaming updates for an instrument (no-op by default)."""


class StaticMarketDataProvider(MarketDataProvider):
    """Returns a fixed price/volume per instrument id."""

    def __init__(
        self, prices: dict[str, Decimal] | None = None, volume: int = 0
    ) -> None:
        self._prices = prices or {}
        self._volume = volume
        self._snapshots: dict[str, MarketSnapshot] = {}

    async def get_last_price(self, instrument: Instrument) -> Decimal:
        return self._prices.get(instrument.instrument_id, Decimal("100"))

    async def get_volume(self, instrument: Instrument) -> int:
        return self._volume

    async def get_quote(self, instrument: Instrument) -> Quote | None:
        price = await self.get_last_price(instrument)
        return Quote(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            bid_price=price,
            bid_quantity=1,
            ask_price=price,
            ask_quantity=1,
        )

    async def get_snapshot(self, instrument: Instrument) -> MarketSnapshot | None:
        snapshot = self._snapshots.get(instrument.instrument_id)
        if snapshot is not None:
            return snapshot
        price = await self.get_last_price(instrument)
        return MarketSnapshot(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            last_price=price,
            bid_price=price,
            ask_price=price,
            volume=self._volume,
        )

    async def subscribe(
        self, consumer: Callable[[DomainEvent], Awaitable[None]]
    ) -> None:
        return None

    async def subscribe_market_data(self, instrument: Instrument) -> None:
        return None


class SimulatedMarketDataProvider(MarketDataProvider):
    """Deterministic random-walk quote/trade generator.

    ``simulate_step()`` advances the simulation by one deterministic step,
    updating the latest quote/trade/snapshot for every configured instrument
    and publishing events. ``seed`` makes each run reproducible.
    """

    def __init__(
        self,
        instruments: list[Instrument] | None = None,
        *,
        seed: int | None = None,
        reference_price: Decimal | None = None,
        tick_size: Decimal = Decimal("0.05"),
    ) -> None:
        self._instruments = instruments or []
        self._rng = random.Random(seed)
        self._reference = reference_price or Decimal("100")
        self._tick_size = tick_size
        self._consumers: list[Callable[[DomainEvent], Awaitable[None]]] = []
        self._quotes: dict[str, Quote] = {}
        self._trades: dict[str, list[MarketTrade]] = {}
        self._snapshots: dict[str, MarketSnapshot] = {}
        self._last_price: dict[str, Decimal] = {}
        self._volume: dict[str, int] = {}
        self._sequence = 0
        #: All events published since construction (test observability).
        self.events: list[DomainEvent] = []

    @property
    def instruments(self) -> list[Instrument]:
        return list(self._instruments)

    # ------------------------------------------------------------------ data

    async def get_last_price(self, instrument: Instrument) -> Decimal:
        return self._last_price.get(instrument.instrument_id, self._reference)

    async def get_volume(self, instrument: Instrument) -> int:
        return self._volume.get(instrument.instrument_id, 0)

    async def get_quote(self, instrument: Instrument) -> Quote | None:
        return self._quotes.get(instrument.instrument_id)

    async def get_snapshot(self, instrument: Instrument) -> MarketSnapshot | None:
        return self._snapshots.get(instrument.instrument_id)

    async def subscribe(
        self, consumer: Callable[[DomainEvent], Awaitable[None]]
    ) -> None:
        self._consumers.append(consumer)

    async def subscribe_market_data(self, instrument: Instrument) -> None:
        snapshot = self._snapshots.get(instrument.instrument_id)
        if snapshot is not None:
            self._dispatch(self._snapshot_event(snapshot))

    # ------------------------------------------------------------- simulation

    def simulate_step(self) -> list[DomainEvent]:
        """Advance the simulation and return the events produced this step."""
        self._sequence += 1
        produced: list[DomainEvent] = []
        for instrument in self._instruments:
            produced.extend(self._tick(instrument))
        return produced

    def _tick(self, instrument: Instrument) -> list[DomainEvent]:
        last = self._last_price.get(instrument.instrument_id, self._reference)
        step = self._rng.randint(-4, 4)
        new_price = max(self._tick_size, last + step * self._tick_size)
        self._last_price[instrument.instrument_id] = new_price

        bid = new_price - self._tick_size
        ask = new_price + self._tick_size
        now = datetime.now(UTC)
        quote = Quote(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            bid_price=bid,
            bid_quantity=self._rng.randint(1, 500),
            ask_price=ask,
            ask_quantity=self._rng.randint(1, 500),
            timestamp=now,
        )
        self._quotes[instrument.instrument_id] = quote

        trade = MarketTrade(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            price=new_price,
            quantity=self._rng.randint(1, 100),
            timestamp=now,
        )
        self._trades.setdefault(instrument.instrument_id, []).append(trade)
        self._volume[instrument.instrument_id] = (
            self._volume.get(instrument.instrument_id, 0) + trade.quantity
        )

        snapshot = MarketSnapshot(
            instrument_id=instrument.instrument_id,
            symbol=instrument.symbol,
            exchange=instrument.exchange,
            last_price=new_price,
            bid_price=bid,
            bid_quantity=quote.bid_quantity,
            ask_price=ask,
            ask_quantity=quote.ask_quantity,
            volume=self._volume[instrument.instrument_id],
            timestamp=now,
        )
        self._snapshots[instrument.instrument_id] = snapshot

        events = [
            QuoteUpdated(
                instrument_id=instrument.instrument_id,
                symbol=instrument.symbol,
                bid_price=float(bid),
                bid_quantity=quote.bid_quantity,
                ask_price=float(ask),
                ask_quantity=quote.ask_quantity,
                occurred_at=now,
            ),
            MarketTradeReceived(
                instrument_id=instrument.instrument_id,
                symbol=instrument.symbol,
                price=float(trade.price),
                quantity=trade.quantity,
                occurred_at=now,
            ),
            self._snapshot_event(snapshot),
        ]
        for event in events:
            self._dispatch(event)
        return events

    def _snapshot_event(self, snapshot: MarketSnapshot) -> MarketSnapshotUpdated:
        return MarketSnapshotUpdated(
            instrument_id=snapshot.instrument_id,
            symbol=snapshot.symbol,
            last_price=float(snapshot.last_price) if snapshot.last_price else None,
            bid_price=float(snapshot.bid_price) if snapshot.bid_price else None,
            ask_price=float(snapshot.ask_price) if snapshot.ask_price else None,
            volume=snapshot.volume,
            occurred_at=snapshot.timestamp,
        )

    def _dispatch(self, event: DomainEvent) -> None:
        """Record and forward an event to registered consumers.

        Consumers may be sync (return ``None``) or async (return a coroutine);
        async consumers are scheduled on the running event loop when one is
        active. Without a running loop (e.g. synchronous test context) the live
        event is dropped; ``events`` remains the audit trail.
        """
        self.events.append(event)
        for consumer in list(self._consumers):
            result = consumer(event)
            if hasattr(result, "__await__"):
                with contextlib.suppress(RuntimeError):
                    loop = asyncio.get_running_loop()
                    loop.create_task(self._drive(consumer, event, result))

    async def _drive(
        self,
        consumer: Callable[[DomainEvent], Awaitable[None]],
        event: DomainEvent,
        coroutine: Awaitable[None],
    ) -> None:
        # Consumers must not break the simulation loop.
        with contextlib.suppress(Exception):
            await coroutine