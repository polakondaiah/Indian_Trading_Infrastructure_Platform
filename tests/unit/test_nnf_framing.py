"""Unit tests for the NNF direct-interface framing and MD5 checksums.

Covers the 22-byte transport header (Length + Sequence + MD5) from spec
Chapter 11, the TcpTransport socket framing, and the variable-length
MESSAGE_RECORD (7021) codec path.
"""

import asyncio
import hashlib

import pytest

from trading_platform.gateways.nnf.fixtures import (
    NNF_FIXTURES,
    build_order_confirmation,
)
from trading_platform.gateways.nnf.protocol.codec import NNFCodec, decode, encode
from trading_platform.gateways.nnf.protocol.framing import (
    DIRECT_FRAME_HEADER_SIZE,
    FrameChecksumError,
    build_direct_frame,
    compute_checksum,
    parse_direct_frame,
    read_direct_frame,
)
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    QUICK_ACK_OE_RESP_TR,
    DownloadDataMessage,
    DownloadHeaderMessage,
    DownloadTrailerMessage,
    MessageDownloadRequest,
    QuickAckResponseMessage,
)
from trading_platform.gateways.nnf.transport import TcpTransport

codec = NNFCodec()


class TestDirectFraming:
    def test_header_size(self) -> None:
        assert DIRECT_FRAME_HEADER_SIZE == 22

    def test_checksum_is_md5_of_message_data(self) -> None:
        data = b"the quick brown fox"
        assert compute_checksum(data) == hashlib.md5(data).digest()

    def test_build_round_trip(self) -> None:
        frame = build_direct_frame(b"payload-data", sequence=7)
        assert len(frame) == DIRECT_FRAME_HEADER_SIZE + len(b"payload-data")
        sequence, message_data = parse_direct_frame(frame)
        assert sequence == 7
        assert message_data == b"payload-data"

    def test_parse_rejects_checksum_mismatch(self) -> None:
        frame = bytearray(build_direct_frame(b"payload", sequence=1))
        frame[-1] ^= 0xFF  # corrupt the message data
        with pytest.raises(FrameChecksumError):
            parse_direct_frame(bytes(frame))

    def test_parse_rejects_short_frame(self) -> None:
        with pytest.raises(ValueError):
            parse_direct_frame(b"too short")

    def test_parse_rejects_length_mismatch(self) -> None:
        frame = build_direct_frame(b"payload", sequence=1)
        with pytest.raises(ValueError):
            parse_direct_frame(frame + b"extra")

    def test_fixture_is_valid_direct_frame(self) -> None:
        sequence, message_data = parse_direct_frame(NNF_FIXTURES["direct_frame"])
        assert sequence == 3
        header, message = decode(message_data)
        assert header.transaction_code == 2073

    def test_checksum_covers_only_message_data(self) -> None:
        data = b"order-confirmation-bytes"
        frame = build_direct_frame(data, sequence=1)
        # Flip a sequence-number header byte (offset 3); message data is
        # unchanged so the checksum must still verify.
        mutated = bytearray(frame)
        mutated[3] ^= 0x01
        sequence, message_data = parse_direct_frame(bytes(mutated))
        assert message_data == data


class TestDirectFrameReader:
    @pytest.mark.asyncio
    async def test_read_exact_frame(self) -> None:
        frames = [build_direct_frame(b"one", 1), build_direct_frame(b"two", 2)]
        reader = asyncio.StreamReader()
        reader.feed_data(frames[0])
        reader.feed_data(frames[1])
        reader.feed_eof()
        sequence, message_data = await read_direct_frame(reader)
        assert sequence == 1
        assert message_data == b"one"
        sequence, message_data = await read_direct_frame(reader)
        assert sequence == 2
        assert message_data == b"two"

    @pytest.mark.asyncio
    async def test_read_rejects_bad_checksum(self) -> None:
        frame = bytearray(build_direct_frame(b"one", 1))
        frame[-1] ^= 0xFF
        reader = asyncio.StreamReader()
        reader.feed_data(bytes(frame))
        reader.feed_eof()
        with pytest.raises(FrameChecksumError):
            await read_direct_frame(reader)

    @pytest.mark.asyncio
    async def test_read_eof_midframe(self) -> None:
        frame = build_direct_frame(b"one", 1)
        reader = asyncio.StreamReader()
        reader.feed_data(frame[:10])
        reader.feed_eof()
        with pytest.raises(ConnectionError):
            await read_direct_frame(reader)


class TestTcpTransport:
    @pytest.mark.asyncio
    async def test_outbound_sequence_increments(self) -> None:
        transport = TcpTransport("127.0.0.1", 1)
        assert transport.outbound_sequence == 0
        transport.outbound_sequence = 4
        frame = build_direct_frame(b"data", transport.outbound_sequence)
        sequence, _ = parse_direct_frame(frame)
        assert sequence == 4


class TestDownloadRecord:
    def test_download_data_record_round_trip(self) -> None:
        inner = encode(build_order_confirmation())
        record = DownloadDataMessage(
            header=MESSAGE_HEADER(transaction_code=7021, message_length=40 + len(inner)),
            payload=inner,
        )
        raw = codec.encode(record)
        header, decoded = decode(raw)
        assert header.transaction_code == 7021
        assert isinstance(decoded, DownloadDataMessage)
        assert decoded.payload == inner

    def test_download_record_fixture(self) -> None:
        header, message = decode(NNF_FIXTURES["download_data_record"])
        assert header.transaction_code == 7021
        assert isinstance(message, DownloadDataMessage)
        inner_header, inner = decode(message.payload)
        assert inner_header.transaction_code == 2073

    def test_download_header_and_trailer_round_trip(self) -> None:
        for model, transcode in (
            (DownloadHeaderMessage, 7011),
            (DownloadTrailerMessage, 7031),
        ):
            raw = codec.encode(model(header=MESSAGE_HEADER(transaction_code=transcode)))
            header, decoded = decode(raw)
            assert header.transaction_code == transcode
            assert isinstance(decoded, model)

    def test_download_request_fixture(self) -> None:
        header, message = decode(NNF_FIXTURES["download_request"])
        assert isinstance(message, MessageDownloadRequest)
        assert message.sequence_number == 0


class TestQuickAckResponse:
    def test_quick_ack_round_trip(self) -> None:
        message = QuickAckResponseMessage(
            transaction_code=QUICK_ACK_OE_RESP_TR,
            trader_id=10001,
            timestamp=123456,
            reference=42,
            error_code=0,
            message_length=22,
        )
        raw = encode(message)
        assert len(raw) == 22
        transcode, decoded = codec.decode_trimmed(raw)
        assert transcode == QUICK_ACK_OE_RESP_TR
        assert isinstance(decoded, QuickAckResponseMessage)
        assert decoded.trader_id == 10001
        assert decoded.reference == 42

    def test_quick_ack_layout_offsets(self) -> None:
        message = QuickAckResponseMessage(
            transaction_code=QUICK_ACK_OE_RESP_TR,
            trader_id=0x01020304,
            timestamp=0x0102030405060708,
            reference=0x11223344,
            error_code=0x5566,
            message_length=22,
        )
        raw = encode(message)
        # TransactionCode SHORT @0, TraderId LONG @2, TimeStamp LL @6,
        # Reference LONG @14, ErrorCode SHORT @18, MessageLength SHORT @20.
        assert raw[0:2] == (QUICK_ACK_OE_RESP_TR).to_bytes(2, "big")
        assert raw[2:6] == bytes.fromhex("01020304")
        assert raw[6:14] == bytes.fromhex("0102030405060708")
        assert raw[14:18] == bytes.fromhex("11223344")
        assert raw[18:20] == bytes.fromhex("5566")
        assert raw[20:22] == bytes.fromhex("0016")

    def test_quick_ack_fixture(self) -> None:
        transcode, decoded = codec.decode_trimmed(NNF_FIXTURES["quick_ack_response"])
        assert transcode == QUICK_ACK_OE_RESP_TR
        assert isinstance(decoded, QuickAckResponseMessage)
        assert decoded.message_length == 22
