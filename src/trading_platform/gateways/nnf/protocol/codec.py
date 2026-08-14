"""NNF binary codec.

Encodes and decodes NNF packets following the field tables in the NSE NNF
v9.49 specification. The wire format is big-endian; multi-byte numeric fields
are twiddled by ``struct``'s big-endian format codes on little-endian hosts.
Only the subset of fields modelled in :mod:`messages` is (de)serialised; the
remaining bytes of each fixed-length packet are zero/blank padded.
"""

from __future__ import annotations

import struct
from typing import Any

from pydantic import BaseModel

from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    OrderEntryMessage,
    SignOnMessage,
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

    __slots__ = ("name", "fmt", "size")

    def __init__(self, name: str, fmt: str, size: int) -> None:
        self.name = name
        self.fmt = fmt
        self.size = size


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
# MS_SIGNON encoding (subset of spec Table 6)
# ---------------------------------------------------------------------------

#: (model attr, struct fmt, byte size, wire offset)
_SIGNON_FIELDS = [
    ("user_id", "i", 4, 40),
    ("password", "8s", 8, 52),
    ("trader_name", "26s", 26, 76),
    ("broker_id", "5s", 5, 106),
    ("branch_id", "h", 2, 112),
    ("version_number", "i", 4, 114),
    ("user_type", "h", 2, 174),
    ("sequence_number", "d", 8, 176),
]


def encode_signon(message: SignOnMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for name, fmt, size, offset in _SIGNON_FIELDS:
        value = getattr(message, name)
        packed = _pad_ascii(value, size) if isinstance(value, str) else struct.pack(fmt, value)
        buffer[offset : offset + size] = packed
    return bytes(buffer)


def decode_signon(raw: bytes, header: MESSAGE_HEADER) -> SignOnMessage:
    if len(raw) < 278:
        raise ValueError(f"signon packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for name, fmt, size, offset in _SIGNON_FIELDS:
        chunk = raw[offset : offset + size]
        if _is_string_field(SignOnMessage, name):
            kwargs[name] = _unpad_ascii(chunk)
        else:
            kwargs[name] = struct.unpack(fmt, chunk)[0]
    return SignOnMessage(**kwargs)


# ---------------------------------------------------------------------------
# MS_OE_REQUEST encoding (subset of spec Table 26)
# ---------------------------------------------------------------------------

#: (model attr, struct fmt, byte size, wire offset)
_OE_FIELDS = [
    ("token_no", "i", 4, 54),
    ("order_type", "h", 2, 96),
    ("order_number", "d", 8, 98),
    ("account_number", "10s", 10, 106),
    ("book_type", "h", 2, 116),
    ("buy_sell_indicator", "h", 2, 118),
    ("disclosed_volume", "i", 4, 120),
    ("volume", "i", 4, 132),
    ("price", "i", 4, 140),
    ("trigger_price", "i", 4, 144),
    ("broker_id", "5s", 5, 172),
    ("pan", "10s", 10, 240),
    ("algo_id", "i", 4, 250),
]


def encode_order_entry(message: OrderEntryMessage) -> bytes:
    buffer = bytearray(b"\x00" * message.packet_length)
    buffer[:_HEADER_SIZE] = encode_header(message.build_header())
    for name, fmt, size, offset in _OE_FIELDS:
        value = getattr(message, name)
        packed = _pad_ascii(value, size) if isinstance(value, str) else struct.pack(fmt, value)
        buffer[offset : offset + size] = packed
    return bytes(buffer)


def decode_order_entry(raw: bytes, header: MESSAGE_HEADER) -> OrderEntryMessage:
    if len(raw) < 316:
        raise ValueError(f"order entry packet too short: {len(raw)}")
    kwargs: dict[str, Any] = {"header": header}
    for name, fmt, size, offset in _OE_FIELDS:
        chunk = raw[offset : offset + size]
        if _is_string_field(OrderEntryMessage, name):
            kwargs[name] = _unpad_ascii(chunk)
        else:
            kwargs[name] = struct.unpack(fmt, chunk)[0]
    return OrderEntryMessage(**kwargs)


class NNFCodec:
    """Stateless codec dispatching on the header transaction code."""

    def encode(self, message: object) -> bytes:
        if isinstance(message, SignOnMessage):
            return encode_signon(message)
        if isinstance(message, OrderEntryMessage):
            return encode_order_entry(message)
        raise ValueError(f"unsupported message type: {type(message).__name__}")

    def decode(self, raw: bytes) -> tuple[MESSAGE_HEADER, object]:
        header = decode_header(raw)
        if header.transaction_code in (2300, 2301):
            return header, decode_signon(raw, header)
        if header.transaction_code == 2000:
            return header, decode_order_entry(raw, header)
        raise ValueError(
            f"unsupported transaction code: {header.transaction_code}"
        )


#: Convenience module-level functions mirroring the older API shape.
def encode(message: object) -> bytes:
    return NNFCodec().encode(message)


def decode(raw: bytes) -> tuple[MESSAGE_HEADER, object]:
    return NNFCodec().decode(raw)