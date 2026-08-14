"""Market data provider abstraction.

Execution algorithms (e.g. a future VWAP) consume market data through this
interface rather than a concrete feed. The paper market data provider returns
the simulation reference price, keeping tests deterministic.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal

from trading_platform.domain.models import Instrument


class MarketDataProvider(ABC):
    @abstractmethod
    async def get_last_price(self, instrument: Instrument) -> Decimal:
        """Return the last traded price for an instrument."""

    @abstractmethod
    async def get_volume(self, instrument: Instrument) -> int:
        """Return the traded volume for an instrument."""

    @abstractmethod
    async def subscribe_market_data(self, instrument: Instrument) -> None:
        """Begin streaming updates for an instrument (no-op by default)."""


class StaticMarketDataProvider(MarketDataProvider):
    """Returns a fixed price/volume per instrument id."""

    def __init__(self, prices: dict[str, Decimal] | None = None, volume: int = 0) -> None:
        self._prices = prices or {}
        self._volume = volume

    async def get_last_price(self, instrument: Instrument) -> Decimal:
        return self._prices.get(instrument.instrument_id, Decimal("100"))

    async def get_volume(self, instrument: Instrument) -> int:
        return self._volume

    async def subscribe_market_data(self, instrument: Instrument) -> None:
        return None