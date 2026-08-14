"""Market data service: wires the simulated provider into the running app.

Owns the deterministic simulation loop and mark-to-market bookkeeping:

1. Builds the ``SimulatedMarketDataProvider`` for the platform instruments.
2. Subscribes the provider to the OMS event bus so market data events reach
   WebSocket terminals and other consumers.
3. Runs an asyncio background loop that advances the simulation and marks
   every open position to the latest observed price.
"""

from __future__ import annotations

import asyncio

from trading_platform.api.context import AppContext
from trading_platform.config import Settings
from trading_platform.domain.enums import Exchange, InstrumentType
from trading_platform.domain.models import Instrument
from trading_platform.market_data import SimulatedMarketDataProvider

#: Instruments streamed by the simulated provider in the demo wiring.
MARKET_INSTRUMENTS = [
    Instrument(
        instrument_id="inst-nifty",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
    ),
    Instrument(
        instrument_id="inst-reliance",
        exchange=Exchange.NSE,
        symbol="RELIANCE",
        instrument_type=InstrumentType.EQUITY,
    ),
]


def build_market_provider(settings: Settings) -> SimulatedMarketDataProvider:
    return SimulatedMarketDataProvider(
        instruments=MARKET_INSTRUMENTS,
        seed=settings.sim_seed,
        reference_price=settings.market_price,
    )


async def run_market_loop(
    context: AppContext,
    provider: SimulatedMarketDataProvider,
    *,
    interval_seconds: float = 0.05,
) -> None:
    """Advance the simulation and mark positions to market until cancelled."""
    while True:
        provider.simulate_step()
        await _mark_positions(context, provider)
        await asyncio.sleep(interval_seconds)


async def _mark_positions(
    context: AppContext, provider: SimulatedMarketDataProvider
) -> None:
    for position in context.position_engine.store().all():
        instrument = _instrument_for(position.instrument_id, position.symbol)
        last_price = await provider.get_last_price(instrument)
        context.position_engine.update_market_price(
            position.account_id, position.instrument_id, last_price
        )


def _instrument_for(instrument_id: str, symbol: str) -> Instrument:
    for instrument in MARKET_INSTRUMENTS:
        if instrument.instrument_id == instrument_id:
            return instrument
    return Instrument(
        instrument_id=instrument_id,
        exchange=Exchange.NSE,
        symbol=symbol,
        instrument_type=InstrumentType.EQUITY,
    )