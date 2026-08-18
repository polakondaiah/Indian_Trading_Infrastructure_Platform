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
from typing import Protocol

from trading_platform.gateways.nnf.protocol.encryption import DecryptionError

#: Size of the direct-interface transport header in bytes.
DIRECT_FRAME_HEADER_SIZE = 22

#: struct format for the direct-interface transport header: length SHORT,
#: sequence number LONG, MD5 checksum CHAR[16].
_DIRECT_HEADER_FORMAT = struct.Struct(">hi16s")


class FrameChecksumError(Exception):
    """Raised when a direct-interface frame fails authentication.

    Covers both a mismatched MD5 checksum (plain mode) and an invalid GCM
    authentication tag (Chapter 10 encrypted mode); the spec responds to both
    with a box sign-off carrying error code 19031.
    """


class FrameTransform(Protocol):
    """Optional per-message transform for the direct-interface frames.

    When a transform is attached to the framing helpers (spec Chapter 10) the
    checksum slot carries the authentication tag and the message-data slot
    carries the ciphertext instead of a plaintext MD5-protected body.
    """

    def encrypt(self, message_data: bytes) -> tuple[bytes, bytes]:
        """Return ``(ciphertext, tag)`` for ``message_data``."""

    def decrypt(self, ciphertext: bytes, tag: bytes) -> bytes:
        """Authenticate and decrypt ``ciphertext`` using ``tag``."""


def compute_checksum(message_data: bytes) -> bytes:
    """Return the 16-byte MD5 digest of ``message_data`` (spec Chapter 11)."""
    return hashlib.md5(message_data).digest()


def build_direct_frame(
    message_data: bytes, sequence: int, *, transform: FrameTransform | None = None
) -> bytes:
    """Wrap ``message_data`` in a direct-interface transport header.

    ``sequence`` is echoed back by the exchange for interactive messages
    (spec Chapter 11). Without ``transform`` the checksum is the MD5 digest of
    ``message_data``; with a transform the message is encrypted and the GCM
    authentication tag is written into the checksum slot.
    """
    if transform is None:
        body, checksum = message_data, compute_checksum(message_data)
    else:
        body, checksum = transform.encrypt(message_data)
    length = DIRECT_FRAME_HEADER_SIZE + len(body)
    header = _DIRECT_HEADER_FORMAT.pack(length, sequence, checksum)
    return header + body


def parse_direct_frame(
    raw: bytes, *, transform: FrameTransform | None = None
) -> tuple[int, bytes]:
    """Unwrap a direct-interface frame.

    Returns ``(sequence, message_data)`` after verifying the length field and
    authenticating the body. Without ``transform`` the MD5 checksum must
    match; with a transform the GCM tag must verify. Raises
    :class:`FrameChecksumError` on authentication failure and
    :class:`ValueError` for structural problems.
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
    if transform is None:
        if compute_checksum(message_data) != checksum:
            raise FrameChecksumError("direct frame MD5 checksum mismatch")
        return sequence, message_data
    try:
        return sequence, transform.decrypt(message_data, checksum)
    except DecryptionError as exc:
        raise FrameChecksumError("direct frame GCM authentication tag mismatch") from exc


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


async def read_direct_frame(
    reader: asyncio.StreamReader,
    *,
    transform: FrameTransform | None = None,
) -> tuple[int, bytes]:
    """Read and unwrap one direct-interface frame from ``reader``.

    Returns ``(sequence, message_data)``. The frame length is read from the
    transport header (it already includes the 22-byte header itself), so the
    message body is read to exactly ``declared_length - 22`` bytes and
    authenticated using ``transform`` (or the MD5 checksum when ``None``).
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
    return parse_direct_frame(header_bytes + body, transform=transform)
