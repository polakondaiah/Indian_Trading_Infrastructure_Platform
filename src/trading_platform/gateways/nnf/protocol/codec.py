"""NNF binary codec.

Encodes and decodes NNF packets following the field tables in the NSE NNF
v9.49 specification. The wire format is big-endian; multi-byte numeric fields
are twiddled by ``struct``'s big-endian format codes on little-endian hosts.

Field layouts are declared as ``(model attr, struct fmt, byte size, wire
offset)`` tuples transcribed from the specification tables. Reserved/filler
regions are never decoded and never assigned semantics; they stay zero/blank
on the wire. Invariants in :func:`validate_oe_layout` assert that defined
fields occupy exactly their assigned byte ranges within the 316-byte packet.
"""

from __future__ import annotations

import struct
from typing import Any

from pydantic import BaseModel

from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    SUPPORTED_TRANSCODES,
    DownloadHeaderMessage,
    DownloadTrailerMessage,
    ErrorResponseMessage,
    HeartbeatMessage,
    InvalidMessageLengthResponseMessage,
    MessageDownloadRequest,
    MessagePacket,
    OrderEntryMessage,
    PriceModificationMessage,
    SignOffMessage,
    SignOffOutMessage,
    SignOnMessage,
    TradeConfirmationMessage,
)


def _is_string_field(model: type[BaseModel], name: str) -> bool:
    annotation = model.model_fields[name].annotation
    return annotation is str or (isinstance(annotation, type) and issubclass(annotation, str))


#: struct format for the 40-byte MESSAGE_HEADER (spec Table 1).
_HEADER_FORMAT = struct.Struct(">hi2sihq8s8sh")
_HEADER_SIZE = 40


def _pad_ascii(value: str, length: int) -> bytes:
    """Uppercase, blank-padded, not NULL-terminated (spec §Guidelines)."""
    raw = value.upper().encode("ascii")
    if len(raw) > length:
        raise ValueError(f"value {value!r} exceeds field length {length}")
    return raw.ljust(length, b" ")


def _unpad_ascii(raw: bytes) -> str:
    return raw.decode("ascii").rstrip(" ")


class _Field:
    """Declarative description of one wire field within a packet."""

    __slots__ = ("name", "fmt", "size", "offset")

    def __init__(self, name: str, fmt: str, size: int, offset: int) -> None:
        self.name = name
        self.fmt = fmt
        self.size = size
        self.offset = offset


def encode_header(header: MESSAGE_HEADER) -> bytes:
    values = [
        header.transaction_code,
        header.log_time,
        _pad_ascii(header.alpha_char, 2),
        header.trader_id,
        header.error_code,
        header.timestamp,
        _pad_ascii(header.timestamp1, 8),
        _pad_ascii(header.timestamp2, 8),
        header.message_length,
    ]
    return _HEADER_FORMAT.pack(*values)


def decode_header(raw: bytes) -> MESSAGE_HEADER:
    if len(raw) < _HEADER_SIZE:
        raise ValueError(f"header too short: {len(raw)} < {_HEADER_SIZE}")
    values = struct.unpack(_HEADER_FORMAT.format, raw[:_HEADER_SIZE])
    (
        transaction_code,
        log_time,
        alpha_char,
        trader_id,
        error_code,
        timestamp,
        timestamp1,
        timestamp2,
        message_length,
    ) = values
    return MESSAGE_HEADER(
        transaction_code=transaction_code,
        log_time=log_time,
        alpha_char=_unpad_ascii(alpha_char),
        trader_id=trader_id,
        error_code=error_code,
        timestamp=timestamp,
        timestamp1=_unpad_ascii(timestamp1),
        timestamp2=_unpad_ascii(timestamp2),
        message_length=message_length,
    )


# ---------------------------------------------------------------------------
# MS_SIGNON encoding (spec Table 6)
# ---------------------------------------------------------------------------

#: (model attr, struct fmt, byte size, wire offset)
_SIGNON_FIELDS = [
    _Field("user_id", ">i", 4, 40),
    _Field("password", "8s", 8, 52),
    _Field("trader_name", "26s", 26, 76),
    _Field("broker_id", "5s", 5, 106),
    _Field("branch_id", ">h", 2, 112),
    _Field("version_number", ">i", 4, 114),
    _Field("user_type", ">h", 2, 174),
    _Field("sequence_number", ">d", 8, 176),
]


def encode_signon(message: SignOnMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _SIGNON_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_signon(raw: bytes, header: MESSAGE_HEADER) -> SignOnMessage:
    if len(raw) < 278:
        raise ValueError(f"signon packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _SIGNON_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(SignOnMessage, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return SignOnMessage(**kwargs)


# ---------------------------------------------------------------------------
# MS_OE_REQUEST encoding (spec Table 26) — full field map
# ---------------------------------------------------------------------------

#: (model attr, struct fmt, byte size, wire offset) transcribed from Table 26.
_OE_FIELDS = [
    _Field("participant_type", "s", 1, 40),
    _Field("competitor_period", ">h", 2, 42),
    _Field("solicitor_period", ">h", 2, 44),
    _Field("modified_cancelled_by", "s", 1, 46),
    _Field("reason_code", ">h", 2, 48),
    _Field("token_no", ">i", 4, 54),
    # CONTRACT_DESC (Table 27) begins at offset 58.
    _Field("instrument_name", "6s", 6, 58),
    _Field("symbol", "10s", 10, 64),
    _Field("expiry_date", ">i", 4, 74),
    _Field("strike_price", ">i", 4, 78),
    _Field("option_type", "2s", 2, 82),
    _Field("ca_level", ">h", 2, 84),
    _Field("counter_party_broker_id", "5s", 5, 86),
    _Field("closeout_flag", "s", 1, 94),
    _Field("order_type", ">h", 2, 96),
    _Field("order_number", ">d", 8, 98),
    _Field("account_number", "10s", 10, 106),
    _Field("book_type", ">h", 2, 116),
    _Field("buy_sell_indicator", ">h", 2, 118),
    _Field("disclosed_volume", ">i", 4, 120),
    _Field("disclosed_volume_remaining", ">i", 4, 124),
    _Field("total_volume_remaining", ">i", 4, 128),
    _Field("volume", ">i", 4, 132),
    _Field("volume_filled_today", ">i", 4, 136),
    _Field("price", ">i", 4, 140),
    _Field("trigger_price", ">i", 4, 144),
    _Field("good_till_date", ">i", 4, 148),
    _Field("entry_date_time", ">i", 4, 152),
    _Field("minimum_fill", ">i", 4, 156),
    _Field("last_modified", ">i", 4, 160),
    # ST_ORDER_FLAGS (2 bytes at 164) is a bit structure; left reserved.
    _Field("branch_id", ">h", 2, 166),
    _Field("trader_id", ">i", 4, 168),
    _Field("broker_id", "5s", 5, 172),
    # cOrdFiller (24 bytes at 177) left reserved.
    _Field("open_close", "s", 1, 201),
    _Field("settlor", "12s", 12, 202),
    _Field("pro_client_indicator", ">h", 2, 214),
    _Field("settlement_period", ">h", 2, 216),
    # ADDITIONAL_ORDER_FLAGS (1 byte at 218) is a bit structure; reserved.
    # Filler bytes 219..223 left reserved.
    _Field("nnf_field", ">d", 8, 224),
    _Field("mkt_replay", ">q", 8, 232),
    _Field("pan", "10s", 10, 240),
    _Field("algo_id", ">i", 4, 250),
    _Field("last_activity_reference", ">q", 8, 256),
    # Reserved CHAR 52 at 264 .. 315 completes the 316-byte packet.
]

#: Byte ranges that must remain untouched (reserved / bit-structures / filler).
_OE_RESERVED_RANGES = [
    (41, 1),   # Reserved CHAR
    (47, 1),   # Reserved CHAR
    (50, 4),   # Reserved CHAR
    (91, 1),   # Reserved CHAR
    (92, 2),   # Reserved CHAR
    (95, 1),   # Reserved CHAR
    (164, 2),  # ST_ORDER_FLAGS bit structure
    (177, 24),  # cOrdFiller
    (218, 1),  # ADDITIONAL_ORDER_FLAGS bit structure
    (219, 5),  # Filler1..18 bits (bytes 219..223)
    (254, 2),  # Reserved SHORT
    (264, 52),  # Reserved CHAR
]


def validate_oe_layout() -> None:
    """Assert MS_OE_REQUEST invariants (spec Table 26).

    - The packet is exactly 316 bytes.
    - Defined fields occupy only their assigned byte ranges (no overlaps,
      no fields beyond the 316-byte boundary).
    - Reserved/filler regions are disjoint from every defined field.
    """
    total = 316
    occupied: list[tuple[int, int]] = []
    for field in _OE_FIELDS:
        assert field.offset >= _HEADER_SIZE, f"{field.name} overlaps header"
        assert field.offset + field.size <= total, (
            f"{field.name} exceeds {total} bytes"
        )
        occupied.append((field.offset, field.offset + field.size))

    occupied.sort()
    for (_, prev_end), (start, _end) in zip(occupied, occupied[1:], strict=False):
        assert start >= prev_end, f"fields overlap at offset {start}"

    for start, size in _OE_RESERVED_RANGES:
        reserved_end = start + size
        assert reserved_end <= total, "reserved range exceeds packet"
        for field_start, field_end in occupied:
            assert field_end <= start or field_start >= reserved_end, (
                f"defined field overlaps reserved range at {start}"
            )

    assert _OE_FIELDS[-1].offset + _OE_FIELDS[-1].size <= total
    # The last defined field is at 256 (last_activity_reference, 8 bytes).
    # Bytes 264..315 are reserved, so no defined field may occupy them.


def encode_order_entry(message: OrderEntryMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _OE_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_order_entry(
    raw: bytes, header: MESSAGE_HEADER, model: type[OrderEntryMessage] = OrderEntryMessage
) -> OrderEntryMessage:
    if len(raw) < 316:
        raise ValueError(f"order entry packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _OE_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# MS_TRADE_CONFIRM encoding (spec Table 37, 296 bytes, transcode 2222)
# ---------------------------------------------------------------------------

#: (model attr, struct fmt, byte size, wire offset) transcribed from Table 37.
_TRADE_CONFIRM_FIELDS = [
    _Field("response_order_number", ">d", 8, 40),
    _Field("broker_id", "5s", 5, 48),
    # Reserved CHAR 1 at 53.
    _Field("trader_number", ">i", 4, 54),
    _Field("account_number", "10s", 10, 58),
    _Field("buy_sell_indicator", ">h", 2, 68),
    _Field("original_volume", ">i", 4, 70),
    _Field("disclosed_volume", ">i", 4, 74),
    _Field("remaining_volume", ">i", 4, 78),
    _Field("disclosed_volume_remaining", ">i", 4, 82),
    _Field("price", ">i", 4, 86),
    # ST_ORDER_FLAGS (2 bytes at 90) is a bit structure; left reserved.
    _Field("good_till_date", ">i", 4, 92),
    _Field("fill_number", ">i", 4, 96),
    _Field("fill_quantity", ">i", 4, 100),
    _Field("fill_price", ">i", 4, 104),
    _Field("volume_filled_today", ">i", 4, 108),
    _Field("activity_type", "2s", 2, 112),
    _Field("activity_time", ">i", 4, 114),
    _Field("counter_trader_order_number", ">d", 8, 118),
    _Field("counter_broker_id", "5s", 5, 126),
    _Field("token_no", ">i", 4, 132),
    # CONTRACT_DESC (Table 27) begins at offset 136.
    _Field("instrument_name", "6s", 6, 136),
    _Field("symbol", "10s", 10, 142),
    _Field("expiry_date", ">i", 4, 152),
    _Field("strike_price", ">i", 4, 156),
    _Field("option_type", "2s", 2, 160),
    _Field("ca_level", ">h", 2, 162),
    _Field("open_close", "s", 1, 164),
    _Field("old_open_close", "s", 1, 165),
    _Field("book_type", "s", 1, 166),
    # Reserved LONG 4 at 168.
    _Field("old_account_number", "10s", 10, 172),
    _Field("participant", "12s", 12, 182),
    _Field("old_participant", "12s", 12, 194),
    # ADDITIONAL_ORDER_FLAGS (1 byte at 206) + reserved/filler 207..209.
    _Field("pan", "10s", 10, 210),
    _Field("old_pan", "10s", 10, 220),
    _Field("algo_id", ">i", 4, 230),
    # Reserved SHORT 2 at 234.
    _Field("last_activity_reference", ">q", 8, 236),
    # Reserved CHAR 52 at 244 completes the 296-byte packet.
]

#: Byte ranges that must remain untouched (reserved / bit-structures / filler).
_TRADE_CONFIRM_RESERVED_RANGES = [
    (53, 1),    # Reserved CHAR
    (90, 2),    # ST_ORDER_FLAGS bit structure
    (168, 4),   # Reserved LONG
    (206, 4),   # ADDITIONAL_ORDER_FLAGS + Reserved CHAR + ReservedFiller2
    (234, 2),   # Reserved SHORT
    (244, 52),  # Reserved CHAR
]


def validate_trade_confirm_layout() -> None:
    """Assert MS_TRADE_CONFIRM invariants (spec Table 37).

    - The packet is exactly 296 bytes.
    - Defined fields occupy only their assigned byte ranges.
    - Reserved/filler regions are disjoint from every defined field.
    """
    total = 296
    occupied: list[tuple[int, int]] = []
    for field in _TRADE_CONFIRM_FIELDS:
        assert field.offset >= _HEADER_SIZE, f"{field.name} overlaps header"
        assert field.offset + field.size <= total, (
            f"{field.name} exceeds {total} bytes"
        )
        occupied.append((field.offset, field.offset + field.size))

    occupied.sort()
    for (_, prev_end), (start, _end) in zip(occupied, occupied[1:], strict=False):
        assert start >= prev_end, f"fields overlap at offset {start}"

    for start, size in _TRADE_CONFIRM_RESERVED_RANGES:
        reserved_end = start + size
        assert reserved_end <= total, "reserved range exceeds packet"
        for field_start, field_end in occupied:
            assert field_end <= start or field_start >= reserved_end, (
                f"defined field overlaps reserved range at {start}"
            )


def encode_trade_confirmation(message: TradeConfirmationMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _TRADE_CONFIRM_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_trade_confirmation(
    raw: bytes,
    header: MESSAGE_HEADER,
    model: type[TradeConfirmationMessage] = TradeConfirmationMessage,
) -> TradeConfirmationMessage:
    if len(raw) < 296:
        raise ValueError(f"trade confirmation packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _TRADE_CONFIRM_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# PRICE_MOD encoding (spec Table 30, 106 bytes)
# ---------------------------------------------------------------------------

_PRICE_MOD_FIELDS = [
    _Field("token_no", ">i", 4, 40),
    _Field("trader_id", ">i", 4, 44),
    _Field("order_number", ">d", 8, 48),
    _Field("buy_sell_indicator", ">h", 2, 56),
    _Field("price", ">i", 4, 58),
    _Field("volume", ">i", 4, 62),
    _Field("last_modified", ">i", 4, 66),
    _Field("reference", "4s", 4, 70),
    _Field("last_activity_reference", ">q", 8, 74),
    # Reserved CHAR 24 at 82 completes the 106-byte packet.
]


def encode_price_mod(message: PriceModificationMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _PRICE_MOD_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_price_mod(
    raw: bytes,
    header: MESSAGE_HEADER,
    model: type[PriceModificationMessage] = PriceModificationMessage,
) -> PriceModificationMessage:
    if len(raw) < 106:
        raise ValueError(f"price mod packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _PRICE_MOD_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# MS_ERROR_RESPONSE encoding (182 bytes)
# ---------------------------------------------------------------------------

_ERROR_RESPONSE_FIELDS = [
    _Field("key", "14s", 14, 40),
    _Field("error_message", "128s", 128, 54),
]


def encode_error_response(message: ErrorResponseMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _ERROR_RESPONSE_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_error_response(
    raw: bytes, header: MESSAGE_HEADER, model: type[ErrorResponseMessage] = ErrorResponseMessage
) -> ErrorResponseMessage:
    if len(raw) < 182:
        raise ValueError(f"error response packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _ERROR_RESPONSE_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# SIGNOFF_OUT encoding (190 bytes)
# ---------------------------------------------------------------------------

_SIGNOFF_OUT_FIELDS = [
    _Field("user_id", ">i", 4, 40),
    # Reserved CHAR 145 at offset 44 completes the packet per Table 25.
]


def encode_signoff_out(message: SignOffOutMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _SIGNOFF_OUT_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_signoff_out(
    raw: bytes, header: MESSAGE_HEADER, model: type[SignOffOutMessage] = SignOffOutMessage
) -> SignOffOutMessage:
    if len(raw) < 190:
        raise ValueError(f"signoff out packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _SIGNOFF_OUT_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# MS_MESSAGE_DOWNLOAD encoding (48 bytes)
# ---------------------------------------------------------------------------

_DOWNLOAD_FIELDS = [
    _Field("sequence_number", ">d", 8, 40),
]


def encode_download_request(message: MessageDownloadRequest) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for field in _DOWNLOAD_FIELDS:
        value = getattr(message, field.name)
        packed = (
            _pad_ascii(value, field.size)
            if isinstance(value, str)
            else struct.pack(field.fmt, value)
        )
        buffer[field.offset : field.offset + field.size] = packed
    return bytes(buffer)


def decode_download_request(
    raw: bytes, header: MESSAGE_HEADER, model: type[MessageDownloadRequest] = MessageDownloadRequest
) -> MessageDownloadRequest:
    if len(raw) < 48:
        raise ValueError(f"download request packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for field in _DOWNLOAD_FIELDS:
        chunk = raw[field.offset : field.offset + field.size]
        if _is_string_field(model, field.name):
            kwargs[field.name] = _unpad_ascii(chunk)
        else:
            kwargs[field.name] = struct.unpack(field.fmt, chunk)[0]
    return model(**kwargs)


# ---------------------------------------------------------------------------
# Header-only packets (SignOff, Heartbeat, Download records, invalid length)
# ---------------------------------------------------------------------------

_HEADER_ONLY_MODELS = (
    SignOffMessage,
    HeartbeatMessage,
    DownloadHeaderMessage,
    DownloadTrailerMessage,
    InvalidMessageLengthResponseMessage,
)


def _encode_header_only(message: MessagePacket) -> bytes:
    return encode_header(message.build_header())


def _decode_header_only(
    raw: bytes, header: MESSAGE_HEADER, model: type[MessagePacket]
) -> MessagePacket:
    return model(header=header)


class NNFCodec:
    """Stateless codec dispatching on the header transaction code."""

    def encode(self, message: object) -> bytes:
        if isinstance(message, SignOnMessage):
            return encode_signon(message)
        if isinstance(message, OrderEntryMessage):
            return encode_order_entry(message)
        if isinstance(message, TradeConfirmationMessage):
            return encode_trade_confirmation(message)
        if isinstance(message, PriceModificationMessage):
            return encode_price_mod(message)
        if isinstance(message, ErrorResponseMessage):
            return encode_error_response(message)
        if isinstance(message, SignOffOutMessage):
            return encode_signoff_out(message)
        if isinstance(message, MessageDownloadRequest):
            return encode_download_request(message)
        if isinstance(message, _HEADER_ONLY_MODELS):
            return _encode_header_only(message)
        raise ValueError(f"unsupported message type: {type(message).__name__}")

    def decode(self, raw: bytes) -> tuple[MESSAGE_HEADER, object]:
        header = decode_header(raw)
        model = SUPPORTED_TRANSCODES.get(header.transaction_code)
        if model is None:
            raise ValueError(
                f"unsupported transaction code: {header.transaction_code}"
            )
        if issubclass(model, OrderEntryMessage):
            return header, decode_order_entry(raw, header, model)
        if issubclass(model, TradeConfirmationMessage):
            return header, decode_trade_confirmation(raw, header, model)
        if model is SignOnMessage:
            return header, decode_signon(raw, header)
        if model is PriceModificationMessage:
            return header, decode_price_mod(raw, header, model)
        if model is ErrorResponseMessage:
            return header, decode_error_response(raw, header, model)
        if model is SignOffOutMessage:
            return header, decode_signoff_out(raw, header, model)
        if model is MessageDownloadRequest:
            return header, decode_download_request(raw, header, model)
        if issubclass(model, _HEADER_ONLY_MODELS):
            return header, _decode_header_only(raw, header, model)
        raise ValueError(
            f"unsupported transaction code: {header.transaction_code}"
        )


#: Convenience module-level functions mirroring the older API shape.
def encode(message: object) -> bytes:
    return NNFCodec().encode(message)


def decode(raw: bytes) -> tuple[MESSAGE_HEADER, object]:
    return NNFCodec().decode(raw)