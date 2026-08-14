"""Unit tests for the deterministic simulated market data provider."""

import asyncio
from decimal import Decimal

from trading_platform.domain.enums import Exchange, InstrumentType
from trading_platform.domain.models import Instrument
from trading_platform.market_data import SimulatedMarketDataProvider


def make_instrument(instrument_id: str = "inst-1") -> Instrument:
    return Instrument(
        instrument_id=instrument_id,
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
    )


def make_provider(seed: int = 42) -> SimulatedMarketDataProvider:
    return SimulatedMarketDataProvider(
        instruments=[make_instrument()],
        seed=seed,
        reference_price=Decimal("100"),
    )


class TestSimulatedMarketDataProvider:
    def test_reproducible_with_seed(self) -> None:
        async def run(seed: int) -> tuple[Decimal, int, Decimal]:
            provider = make_provider(seed=seed)
            provider.simulate_step()
            instrument = make_instrument()
            price = await provider.get_last_price(instrument)
            volume = await provider.get_volume(instrument)
            quote = await provider.get_quote(instrument)
            assert quote is not None and quote.bid_price is not None
            return price, volume, quote.bid_price

        a = asyncio.run(run(7))
        b = asyncio.run(run(7))
        assert a == b

    def test_step_produces_quote_trade_snapshot_events(self) -> None:
        events = make_provider().simulate_step()
        event_types = {e.event_type for e in events}
        assert {"QuoteUpdated", "MarketTradeReceived", "MarketSnapshotUpdated"} <= event_types

    def test_quote_has_bid_below_ask(self) -> None:
        provider = make_provider()
        provider.simulate_step()
        instrument = make_instrument()
        quote = asyncio.run(provider.get_quote(instrument))
        assert quote is not None
        assert quote.bid_price is not None
        assert quote.ask_price is not None
        assert quote.bid_price < quote.ask_price

    def test_last_price_tracks_reference(self) -> None:
        provider = make_provider()
        provider.simulate_step()
        price = asyncio.run(provider.get_last_price(make_instrument()))
        assert price is not None
        assert price >= Decimal("0.05")

    def test_volume_accumulates(self) -> None:
        provider = make_provider()
        instrument = make_instrument()
        provider.simulate_step()
        provider.simulate_step()
        provider.simulate_step()
        volume = asyncio.run(provider.get_volume(instrument))
        assert volume > 0

    def test_snapshot_reflects_latest_state(self) -> None:
        provider = make_provider()
        provider.simulate_step()
        snapshot = asyncio.run(provider.get_snapshot(make_instrument()))
        assert snapshot is not None
        assert snapshot.last_price is not None
        assert snapshot.bid_quantity >= 0

    def test_get_quote_before_first_step_returns_none(self) -> None:
        provider = make_provider()
        quote = asyncio.run(provider.get_quote(make_instrument()))
        assert quote is None

    def test_events_recorded_for_observability(self) -> None:
        provider = make_provider()
        provider.simulate_step()
        assert len(provider.events) == 3

    def test_async_consumer_receives_events(self) -> None:
        provider = make_provider()
        received: list = []

        async def consume(event) -> None:
            received.append(event)

        async def scenario() -> None:
            await provider.subscribe(consume)
            provider.simulate_step()
            await asyncio.sleep(0)

        asyncio.run(scenario())
        assert len(received) == 3

    def test_multiple_instruments_each_ticked(self) -> None:
        provider = SimulatedMarketDataProvider(
            instruments=[make_instrument("a"), make_instrument("b")],
            seed=1,
            reference_price=Decimal("100"),
        )
        events = provider.simulate_step()
        assert len(events) == 6

    def test_deterministic_price_walk_stays_positive(self) -> None:
        provider = SimulatedMarketDataProvider(
            instruments=[make_instrument()],
            seed=99,
            reference_price=Decimal("0.05"),
        )
        for _ in range(50):
            provider.simulate_step()
        price = asyncio.run(provider.get_last_price(make_instrument()))
        assert price >= Decimal("0.05")