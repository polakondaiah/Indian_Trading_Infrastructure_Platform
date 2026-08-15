"""Integration tests: loopback broadcast market data and the book WebSocket.

Proves the real TCP path: FakeBroadcastServer pushes BcastPackData envelopes,
LoopbackBroadcastTransport consumes them, the broadcast codec decodes the
packets and NNFBroadcastMarketDataProvider ingests them into live quotes,
trades, snapshots and level-2 books. A second test drives the /ws/book/{symbol}
endpoint and verifies the depth snapshot is streamed to the terminal.
"""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from trading_platform.api.context import set_context
from trading_platform.application.services import build_context
from trading_platform.config import Settings
from trading_platform.domain.enums import Exchange, InstrumentType
from trading_platform.domain.models import Instrument
from trading_platform.gateways.nnf import (
    BroadcastInstrumentConfig,
    FakeBroadcastServer,
    LoopbackBroadcastTransport,
)
from trading_platform.gateways.nnf.fixtures import NNF_FIXTURES
from trading_platform.gateways.nnf.protocol.broadcast import (
    unpack_broadcast_envelope,
)
from trading_platform.gateways.nnf.protocol.codec import decode_broadcast
from trading_platform.gateways.nnf.protocol.messages import (
    BcastMboMbpMessage,
    BcastOnlyMbpMessage,
    BcastTickerMessage,
)
from trading_platform.main import app
from trading_platform.market_data.nnf import NNFBroadcastMarketDataProvider


def make_instruments() -> dict[int, Instrument]:
    return {
        123456: Instrument(
            instrument_id="inst-nifty",
            exchange=Exchange.NSE,
            symbol="NIFTY",
            instrument_type=InstrumentType.FUTURES,
        ),
        2885: Instrument(
            instrument_id="inst-reliance",
            exchange=Exchange.NSE,
            symbol="RELIANCE",
            instrument_type=InstrumentType.EQUITY,
        ),
    }


async def _drain_provider(
    provider: NNFBroadcastMarketDataProvider,
    transport: LoopbackBroadcastTransport,
    envelopes: int = 8,
) -> None:
    """Consume envelopes from the broadcast stream into the provider."""
    for _ in range(envelopes):
        envelope = await transport.receive_envelope()
        _, packets = unpack_broadcast_envelope(envelope)
        for packet in packets:
            header, message = decode_broadcast(packet)
            provider.ingest(message)


class TestLoopbackBroadcastStream:
    @pytest.fixture
    async def broadcast_env(self):
        server = FakeBroadcastServer(
            instruments=[
                BroadcastInstrumentConfig(token=123456, reference_price=12000),
                BroadcastInstrumentConfig(token=2885, reference_price=256000),
            ],
            interval_seconds=0.005,
            seed=7,
        )
        await server.start()
        provider = NNFBroadcastMarketDataProvider(make_instruments())
        transport = LoopbackBroadcastTransport(port=server.bound_port)
        await transport.connect()
        yield server, provider, transport
        await transport.close()
        await server.close()

    async def test_stream_populates_quotes_books_and_snapshots(
        self, broadcast_env
    ) -> None:
        server, provider, transport = broadcast_env
        await _drain_provider(provider, transport)

        nifty = make_instruments()[123456]
        reliance = make_instruments()[2885]

        quote = await provider.get_quote(nifty)
        assert quote is not None
        assert quote.bid_price is not None and quote.ask_price is not None
        assert quote.bid_price < quote.ask_price

        book = await provider.get_book(nifty)
        assert book is not None
        assert len(book.bids) == 5 and len(book.asks) == 5
        assert book.bids[0].price > book.bids[-1].price
        assert book.asks[0].price < book.asks[-1].price

        snapshot = await provider.get_snapshot(reliance)
        assert snapshot is not None
        assert snapshot.last_price is not None

        # Both instruments streamed within the drained envelopes.
        assert provider._books.get("inst-nifty") is not None
        assert provider._books.get("inst-reliance") is not None

    async def test_stream_emits_domain_events(self, broadcast_env) -> None:
        _, provider, transport = broadcast_env
        before = len(provider.events)
        await _drain_provider(provider, transport, envelopes=4)
        assert len(provider.events) > before
        types = {e.event_type for e in provider.events}
        assert {"QuoteUpdated", "OrderBookUpdated", "MarketSnapshotUpdated"} <= types

    async def test_stream_emits_ticker_trades(self, broadcast_env) -> None:
        server, provider, transport = broadcast_env
        # Force deterministic ticks long enough to hit a 70%+ trade path.
        await _drain_provider(provider, transport, envelopes=40)
        trade_events = [
            e for e in provider.events if e.event_type == "MarketTradeReceived"
        ]
        assert len(trade_events) >= 1


class TestBroadcastWireDecode:
    async def test_every_envelope_carries_a_decodable_packet(self) -> None:
        server = FakeBroadcastServer(
            instruments=[
                BroadcastInstrumentConfig(token=123456, reference_price=12000),
            ],
            interval_seconds=0.005,
        )
        await server.start()
        transport = LoopbackBroadcastTransport(port=server.bound_port)
        await transport.connect()
        try:
            for _ in range(6):
                envelope = await transport.receive_envelope()
                assert len(envelope) == 516
                _, packets = unpack_broadcast_envelope(envelope)
                assert len(packets) == 1
                _, message = decode_broadcast(packets[0])
                # The server alternates MBO_MBP (7200) and ticker (7202) packets.
                assert isinstance(message, (BcastMboMbpMessage, BcastTickerMessage))
                token = (
                    message.token
                    if isinstance(message, BcastMboMbpMessage)
                    else message.records[0].token
                )
                assert token == 123456
        finally:
            await transport.close()
            await server.close()

    async def test_only_mbp_packet_decodes_round_trip(self) -> None:
        server = FakeBroadcastServer(
            instruments=[
                BroadcastInstrumentConfig(token=123456, reference_price=12000),
            ],
        )
        await server.start()
        try:
            raw = server.build_only_mbp(server.instruments[0])
            _, packets = unpack_broadcast_envelope(raw)
            _, message = decode_broadcast(packets[0])
            assert isinstance(message, BcastOnlyMbpMessage)
            assert message.no_of_records == 1
            assert len(message.records[0].mbp_information) == 10
        finally:
            await server.close()


class TestBookWebSocket:
    def test_book_topic_streams_depth_snapshot(self) -> None:
        provider = NNFBroadcastMarketDataProvider(make_instruments())
        provider.ingest(NNF_FIXTURES_DECODED_MBO)
        context = build_context(Settings(partial_fill_probability=0.0), market_data=provider)
        context.extra["market_data"] = provider
        set_context(context)
        try:
            with TestClient(app) as client, client.websocket_connect("/ws/book/NIFTY") as ws:
                data = json.loads(ws.receive_text())
                assert data["event_type"] == "OrderBookUpdated"
                assert data["symbol"] == "NIFTY"
                assert len(data["bids"]) == 5
                assert len(data["asks"]) == 5
                assert data["bids"][0]["price"] == 119.0
                assert data["asks"][0]["price"] == 121.0
        finally:
            from trading_platform.api.context import reset_context

            reset_context()

    def test_book_topic_receives_live_update(self) -> None:
        provider = NNFBroadcastMarketDataProvider(make_instruments())
        provider.ingest(NNF_FIXTURES_DECODED_MBO)
        context = build_context(Settings(partial_fill_probability=0.0), market_data=provider)
        context.extra["market_data"] = provider
        set_context(context)
        try:
            with TestClient(app) as client, client.websocket_connect("/ws/book/NIFTY") as ws:
                json.loads(ws.receive_text())  # snapshot

                async def ingest_update() -> None:
                    provider.ingest(NNF_FIXTURES_DECODED_MBO)
                    await asyncio.sleep(0)

                asyncio.run(ingest_update())
                update = json.loads(ws.receive_text())
                assert update["event_type"] == "OrderBookUpdated"
                assert update["bids"][0]["price"] == 119.0
        finally:
            from trading_platform.api.context import reset_context

            reset_context()


_, NNF_FIXTURES_DECODED_MBO = decode_broadcast(NNF_FIXTURES["bcast_mbo_mbp"])
