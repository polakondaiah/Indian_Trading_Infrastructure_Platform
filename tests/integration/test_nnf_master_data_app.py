"""Integration tests: Chapter 9 master-data broadcasts over the TCP stream.

The loopback broadcast server periodically emits security-master (7305),
market status (6511) and continuity (5294) packets alongside the quote
stream; this proves they travel through BcastPackData envelopes and populate
the provider's master-data caches.
"""

import pytest

from trading_platform.domain.enums import Exchange, InstrumentType
from trading_platform.domain.models import Instrument
from trading_platform.gateways.nnf import (
    BroadcastInstrumentConfig,
    FakeBroadcastServer,
    LoopbackBroadcastTransport,
)
from trading_platform.gateways.nnf.protocol.broadcast import (
    unpack_broadcast_envelope,
)
from trading_platform.gateways.nnf.protocol.codec import decode_broadcast
from trading_platform.gateways.nnf.protocol.messages import (
    BroadcastContMessage,
    BroadcastVctMessage,
)
from trading_platform.market_data.nnf import NNFBroadcastMarketDataProvider


def make_instruments() -> dict[int, Instrument]:
    return {
        123456: Instrument(
            instrument_id="inst-nifty",
            exchange=Exchange.NSE,
            symbol="NIFTY",
            instrument_type=InstrumentType.FUTURES,
        ),
    }


async def _drain_provider(
    provider: NNFBroadcastMarketDataProvider,
    transport: LoopbackBroadcastTransport,
    envelopes: int,
) -> None:
    for _ in range(envelopes):
        envelope = await transport.receive_envelope()
        _, packets = unpack_broadcast_envelope(envelope)
        for packet in packets:
            header, message = decode_broadcast(packet)
            provider.ingest(message)


@pytest.fixture
async def master_data_env():
    server = FakeBroadcastServer(
        instruments=[
            BroadcastInstrumentConfig(
                token=123456,
                symbol="NIFTY",
                reference_price=12000,
                tick_size_paise=5,
                lot_size=25,
            ),
        ],
        interval_seconds=0.005,
        seed=7,
        master_data_interval_ticks=2,
    )
    await server.start()
    provider = NNFBroadcastMarketDataProvider(make_instruments())
    transport = LoopbackBroadcastTransport(port=server.bound_port)
    await transport.connect()
    yield server, provider, transport
    await transport.close()
    await server.close()


class TestMasterDataBroadcastStream:
    async def test_stream_populates_security_master(self, master_data_env) -> None:
        server, provider, transport = master_data_env
        # Drain past the first master-data tick (interval=2).
        await _drain_provider(provider, transport, envelopes=12)
        security = provider.get_security(123456)
        assert security is not None
        assert security.token == 123456
        assert security.sec_info.symbol == "NIFTY"
        assert security.tick_size == 5
        assert security.base_price == 12000
        assert security.board_lot_quantity == 25

    async def test_stream_populates_market_status(self, master_data_env) -> None:
        server, provider, transport = master_data_env
        await _drain_provider(provider, transport, envelopes=12)
        status = provider.get_market_status(123456)
        assert status is not None
        assert isinstance(status, BroadcastVctMessage)
        assert status.broadcast_message == "OPEN"

    async def test_stream_populates_continuity(self, master_data_env) -> None:
        server, provider, transport = master_data_env
        await _drain_provider(provider, transport, envelopes=12)
        continuity = provider.get_continuity()
        assert continuity is not None
        assert isinstance(continuity, BroadcastContMessage)
        assert continuity.status == 1

    async def test_quote_stream_still_flows_alongside(self, master_data_env) -> None:
        server, provider, transport = master_data_env
        await _drain_provider(provider, transport, envelopes=8)
        instrument = make_instruments()[123456]
        quote = await provider.get_quote(instrument)
        assert quote is not None
        assert quote.bid_price is not None and quote.ask_price is not None
