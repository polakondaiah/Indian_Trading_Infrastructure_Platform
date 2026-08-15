"""Unit tests for the NNF broadcast protocol layer.

Covers the BCAST_HEADER and the three broadcast message families
(7200 MBO_MBP, 7208 only-MBP, 7202 ticker), the BcastPackData envelope
packing/unpacking (including compressed-record handling) and the
:class:`NNFBroadcastMarketDataProvider` applied on decoded packets.
Expectations are derived from the NSE NNF v9.49 broadcast tables.
"""

import asyncio
from decimal import Decimal

import pytest

from trading_platform.domain.enums import Exchange, InstrumentType
from trading_platform.domain.events import (
    MarketTradeReceived,
)
from trading_platform.domain.models import Instrument
from trading_platform.gateways.nnf.fixtures import NNF_FIXTURES
from trading_platform.gateways.nnf.protocol.broadcast import (
    BroadcastUnpackError,
    pack_broadcast_envelope,
    unpack_broadcast_envelope,
)
from trading_platform.gateways.nnf.protocol.codec import (
    decode_broadcast,
    encode,
    validate_bcast_layout,
)
from trading_platform.gateways.nnf.protocol.messages import (
    BCAST_HEADER,
    BcastMboMbpMessage,
    BcastOnlyMbpMessage,
    BcastTickerMessage,
    MboInfo,
    MbpInfo,
    MbpInformation,
    OnlyMbpData,
    TickerIndexInfo,
)
from trading_platform.market_data.nnf import NNFBroadcastMarketDataProvider

_HEADER = BCAST_HEADER(transaction_code=7200, message_length=410)


def make_instrument(token: int = 123456) -> Instrument:
    return Instrument(
        instrument_id=f"inst-{token}",
        exchange=Exchange.NSE,
        symbol="NIFTY",
        instrument_type=InstrumentType.FUTURES,
    )


def make_provider() -> NNFBroadcastMarketDataProvider:
    return NNFBroadcastMarketDataProvider({123456: make_instrument()})


def _mbp(price: int, quantity: int, orders: int = 3) -> MbpInformation:
    return MbpInformation(
        quantity=quantity,
        price=price,
        number_of_orders=orders,
        bb_buy_sell_flag=1,
    )


class TestBroadcastLayout:
    def test_validate_bcast_layout_passes(self) -> None:
        validate_bcast_layout()

    def test_fixture_lengths(self) -> None:
        assert len(NNF_FIXTURES["bcast_mbo_mbp"]) == 410
        assert len(NNF_FIXTURES["bcast_only_mbp"]) == 470
        assert len(NNF_FIXTURES["bcast_ticker"]) == 484


class TestBcastMboMbp:
    def test_round_trip_fields(self) -> None:
        message = BcastMboMbpMessage(
            header=_HEADER,
            token=123456,
            book_type=1,
            trading_status=1,
            volume_traded_today=1000,
            last_traded_price=12000,
            last_trade_quantity=75,
            mbp_records=[
                MbpInfo(quantity=50, price=11900, no_of_orders=3),
                MbpInfo(quantity=40, price=12100, no_of_orders=4),
            ]
            + [MbpInfo() for _ in range(8)],
            mbo_records=[MboInfo(trader_id=1, quantity=10, price=12000, min_fill_qty=5)]
            + [MboInfo() for _ in range(9)],
            total_buy_quantity=500,
            total_sell_quantity=400,
            closing_price=11900,
            high_price=12100,
            low_price=11750,
        )
        raw = encode(message)
        assert len(raw) == 410
        header, decoded = decode_broadcast(raw)
        assert isinstance(decoded, BcastMboMbpMessage)
        assert header.transaction_code == 7200
        assert decoded.token == 123456
        assert decoded.volume_traded_today == 1000
        assert decoded.last_traded_price == 12000
        assert decoded.mbp_records[0].quantity == 50
        assert decoded.mbp_records[0].price == 11900
        assert decoded.mbo_records[0].trader_id == 1
        assert decoded.mbo_records[0].min_fill_qty == 5
        assert decoded.total_buy_quantity == 500
        assert decoded.high_price == 12100

    def test_default_empty_records_stay_zero(self) -> None:
        raw = encode(BcastMboMbpMessage(header=_HEADER, token=123456))
        assert len(raw) == 410
        _, decoded = decode_broadcast(raw)
        assert decoded.mbp_records == [MbpInfo()] * 10
        assert decoded.mbo_records == [MboInfo()] * 10


class TestBcastOnlyMbp:
    def test_round_trip_with_flags(self) -> None:
        bids = [_mbp(11900 - i * 5, 50) for i in range(5)]
        asks = [_mbp(12100 + i * 5, 40, orders=4) for i in range(5)]
        for level in asks:
            level.bb_buy_sell_flag = 2
        message = BcastOnlyMbpMessage(
            header=BCAST_HEADER(transaction_code=7208, message_length=470),
            no_of_records=1,
            records=[
                OnlyMbpData(
                    token=123456,
                    book_type=1,
                    last_traded_price=12000,
                    mbp_information=bids + asks,
                    total_buy_quantity=500,
                    total_sell_quantity=400,
                )
            ],
        )
        raw = encode(message)
        assert len(raw) == 470
        header, decoded = decode_broadcast(raw)
        assert isinstance(decoded, BcastOnlyMbpMessage)
        assert header.transaction_code == 7208
        assert decoded.no_of_records == 1
        levels = decoded.records[0].mbp_information
        assert levels[0].bb_buy_sell_flag == 1
        assert levels[5].bb_buy_sell_flag == 2
        assert levels[0].quantity == 50
        assert levels[5].price == 12100


class TestBcastTicker:
    def test_round_trip_records(self) -> None:
        message = BcastTickerMessage(
            header=BCAST_HEADER(transaction_code=7202, message_length=484),
            number_of_records=2,
            records=[
                TickerIndexInfo(token=123456, market_type=1, fill_price=12000, fill_volume=75),
                TickerIndexInfo(token=2885, market_type=1, fill_price=256000, fill_volume=10),
            ],
        )
        raw = encode(message)
        assert len(raw) == 484
        header, decoded = decode_broadcast(raw)
        assert isinstance(decoded, BcastTickerMessage)
        assert header.transaction_code == 7202
        assert decoded.number_of_records == 2
        assert decoded.records[0].fill_volume == 75
        assert decoded.records[1].fill_price == 256000


class TestBroadcastEnvelope:
    def test_pack_unpack_single_packet(self) -> None:
        raw = NNF_FIXTURES["bcast_mbo_mbp"]
        envelope = pack_broadcast_envelope([raw], net_id="2")
        assert len(envelope) == 516
        net_id, packets = unpack_broadcast_envelope(envelope)
        assert net_id == "2 "
        assert len(packets) == 1
        assert packets[0] == raw

    def test_uncompressed_record_uses_message_length_boundary(self) -> None:
        import struct

        def fake_bcast(tcode: int, length: int = 40) -> bytes:
            # Minimal BCAST_HEADER: TransactionCode SHORT @10, MessageLength SHORT @38.
            hdr = bytearray(b"\x00" * 40)
            struct.pack_into(">h", hdr, 10, tcode)
            struct.pack_into(">h", hdr, 38, length)
            return bytes(hdr)

        first = fake_bcast(7200)
        second = fake_bcast(7202)
        # Each 40-byte packet is wrapped in 2 (compression) + 8 (market
        # info) + 40 = 50 bytes; two fit inside the 512-byte buffer.
        envelope = pack_broadcast_envelope([first, second], net_id="2")
        net_id, packets = unpack_broadcast_envelope(envelope)
        assert len(packets) == 2
        assert packets[0] == first
        assert packets[1] == second

    def test_too_many_packets_rejected(self) -> None:
        with pytest.raises(BroadcastUnpackError):
            pack_broadcast_envelope([NNF_FIXTURES["bcast_mbo_mbp"]] * 3, net_id="2")

    def test_compressed_record_without_decompressor_raises(self) -> None:
        envelope = bytearray(b"\x00" * 516)
        envelope[0:2] = b"2 "
        envelope[2:4] = (1).to_bytes(2, "big")  # one packet
        envelope[4:6] = (3).to_bytes(2, "big")  # compressed length 3
        envelope[6:9] = b"\x01\x02\x03"
        with pytest.raises(BroadcastUnpackError, match="LZO"):
            unpack_broadcast_envelope(bytes(envelope))

    def test_compressed_record_with_decompressor(self) -> None:
        raw = NNF_FIXTURES["bcast_mbo_mbp"]
        # "Compressed" bytes are the market-info prefix + full packet.
        payload = b"2" + b"\x00" * 7 + raw
        envelope = bytearray(b"\x00" * 516)
        envelope[0:2] = b"2 "
        envelope[2:4] = (1).to_bytes(2, "big")
        envelope[4:6] = len(payload).to_bytes(2, "big")
        envelope[6 : 6 + len(payload)] = payload

        net_id, packets = unpack_broadcast_envelope(
            bytes(envelope), decompress=lambda blob: payload
        )
        assert net_id == "2 "
        assert len(packets) == 1
        assert packets[0] == raw

    def test_truncated_envelope_raises(self) -> None:
        with pytest.raises(BroadcastUnpackError):
            unpack_broadcast_envelope(b"\x00\x00")


class TestNNFBroadcastMarketDataProvider:
    def test_ingest_mbo_mbp_produces_events_and_state(self) -> None:
        provider = make_provider()
        instrument = make_instrument()

        async def run() -> None:
            events = provider.ingest(NNF_FIXTURES_DECODED_MBO)
            assert len(events) == 4
            types = {e.event_type for e in events}
            assert {
                "QuoteUpdated",
                "MarketTradeReceived",
                "MarketSnapshotUpdated",
                "OrderBookUpdated",
            } == types
            snapshot = await provider.get_snapshot(instrument)
            assert snapshot is not None
            assert snapshot.last_price == Decimal("120.00")
            assert snapshot.bid_price == Decimal("119.00")
            assert snapshot.ask_price == Decimal("121.00")
            assert snapshot.volume == 1000
            book = await provider.get_book(instrument)
            assert book is not None
            assert book.bids[0].price == Decimal("119.00")
            assert book.bids[0].quantity == 50
            assert book.asks[0].price == Decimal("121.00")

        asyncio.run(run())

    def test_only_mbp_produces_quote_trade_snapshot_book(self) -> None:
        provider = make_provider()
        instrument = make_instrument()

        async def run() -> None:
            events = provider.ingest(NNF_FIXTURES_DECODED_ONLY_MBP)
            types = {e.event_type for e in events}
            assert {
                "QuoteUpdated",
                "MarketSnapshotUpdated",
                "OrderBookUpdated",
            } <= types
            book = await provider.get_book(instrument)
            assert book is not None
            assert len(book.bids) == 5
            assert len(book.asks) == 5
            assert book.bids[0].price == Decimal("119.00")
            assert book.asks[0].price == Decimal("121.00")

        asyncio.run(run())

    def test_ticker_ingest_emits_trade_event(self) -> None:
        provider = make_provider()
        instrument = make_instrument()

        async def run() -> None:
            events = provider.ingest(NNF_FIXTURES_DECODED_TICKER)
            trades = [e for e in events if isinstance(e, MarketTradeReceived)]
            assert len(trades) == 1
            assert trades[0].quantity == 75
            last = await provider.get_last_price(instrument)
            assert last == Decimal("120.00")

        asyncio.run(run())

    def test_unknown_token_ignored(self) -> None:
        provider = make_provider()
        message = BcastTickerMessage(
            header=BCAST_HEADER(transaction_code=7202, message_length=484),
            number_of_records=1,
            records=[TickerIndexInfo(token=999, market_type=1, fill_price=1, fill_volume=1)],
        )
        assert provider.ingest(message) == []

    def test_events_recorded_for_observability(self) -> None:
        provider = make_provider()
        provider.ingest(NNF_FIXTURES_DECODED_MBO)
        assert len(provider.events) == 4

    def test_get_book_for_symbol(self) -> None:
        provider = make_provider()
        provider.ingest(NNF_FIXTURES_DECODED_MBO)

        async def run() -> None:
            event = await provider.get_book_for_symbol("nifty")
            assert event is not None and event.event_type == "OrderBookUpdated"
            assert event.symbol == "NIFTY"
            assert event.bids[0]["price"] == 119.0
            assert event.asks[0]["price"] == 121.0

        asyncio.run(run())


# Decoded fixtures reused by the provider tests.
_, NNF_FIXTURES_DECODED_MBO = decode_broadcast(NNF_FIXTURES["bcast_mbo_mbp"])
_, NNF_FIXTURES_DECODED_ONLY_MBP = decode_broadcast(NNF_FIXTURES["bcast_only_mbp"])
_, NNF_FIXTURES_DECODED_TICKER = decode_broadcast(NNF_FIXTURES["bcast_ticker"])
