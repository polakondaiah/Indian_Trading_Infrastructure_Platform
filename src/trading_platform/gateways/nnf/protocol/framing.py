"""Direct-interface framing for NNF (spec Chapter 11).

Members that connect directly to the exchange wrap every packet in a small
transport header that carries the packet length, a sequence number and an
MD5 checksum of the message data:

    Length (2 bytes) | Sequence number (4 bytes) | MD5 checksum (16 bytes) | Message data

The ``Length`` field covers the whole frame (22-byte header plus message
data). The MD5 checksum is computed over the message data field only, never
over the transport header itself. Per the spec a checksum mismatch is fatal:
the exchange disconnects the box (typically after a sign-off with error code
19031).

This module provides pure framing helpers plus an asynchronous reader so the
same wire format is used by the real :class:`~.TcpTransport` and the loopback
server in direct-interface mode.
"""

from __future__ import annotations

import asyncio
import hashlib
import struct

#: Size of the direct-interface transport header in bytes.
DIRECT_FRAME_HEADER_SIZE = 22

#: struct format for the direct-interface transport header: length SHORT,
#: sequence number LONG, MD5 checksum CHAR[16].
_DIRECT_HEADER_FORMAT = struct.Struct(">hi16s")


class FrameChecksumError(Exception):
    """Raised when the MD5 checksum of a direct-interface frame is invalid."""


def compute_checksum(message_data: bytes) -> bytes:
    """Return the 16-byte MD5 digest of ``message_data`` (spec Chapter 11)."""
    return hashlib.md5(message_data).digest()


def build_direct_frame(message_data: bytes, sequence: int) -> bytes:
    """Wrap ``message_data`` in a direct-interface transport header.

    ``sequence`` is echoed back by the exchange for interactive messages
    (spec Chapter 11). The checksum covers ``message_data`` only.
    """
    length = DIRECT_FRAME_HEADER_SIZE + len(message_data)
    header = _DIRECT_HEADER_FORMAT.pack(length, sequence, compute_checksum(message_data))
    return header + message_data


def parse_direct_frame(raw: bytes) -> tuple[int, bytes]:
    """Unwrap a direct-interface frame.

    Returns ``(sequence, message_data)`` after verifying the length field and
    the MD5 checksum. Raises :class:`FrameChecksumError` when the checksum does
    not match and :class:`ValueError` for structural problems.
    """
    if len(raw) < DIRECT_FRAME_HEADER_SIZE:
        raise ValueError(
            f"direct frame too short: {len(raw)} < {DIRECT_FRAME_HEADER_SIZE}"
        )
    declared_length, sequence, checksum = _DIRECT_HEADER_FORMAT.unpack_from(
        raw, 0
    )
    if declared_length != len(raw):
        raise ValueError(
            f"direct frame length mismatch: declared {declared_length}, "
            f"actual {len(raw)}"
        )
    message_data = raw[DIRECT_FRAME_HEADER_SIZE:]
    if compute_checksum(message_data) != checksum:
        raise FrameChecksumError("direct frame MD5 checksum mismatch")
    return sequence, message_data


async def _read_exact(
    reader: asyncio.StreamReader, count: int
) -> bytes:
    data = b""
    while len(data) < count:
        chunk = await reader.read(count - len(data))
        if not chunk:
            raise ConnectionError("NNF direct connection closed")
        data += chunk
    return data


async def read_direct_frame(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    """Read and unwrap one direct-interface frame from ``reader``.

    Returns ``(sequence, message_data)``. The frame length is read from the
    transport header (it already includes the 22-byte header itself), so the
    message body is read to exactly ``declared_length - 22`` bytes and the
    MD5 checksum is verified.
    """
    header_bytes = await _read_exact(reader, DIRECT_FRAME_HEADER_SIZE)
    declared_length, _sequence, _checksum = _DIRECT_HEADER_FORMAT.unpack_from(
        header_bytes, 0
    )
    if declared_length < DIRECT_FRAME_HEADER_SIZE:
        raise ValueError(
            f"direct frame length too small: {declared_length}"
        )
    body = await _read_exact(reader, declared_length - DIRECT_FRAME_HEADER_SIZE)
    return parse_direct_frame(header_bytes + body)
