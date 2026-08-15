"""NNF broadcast envelope unpacking.

Broadcast market data arrives from the exchange packed into a fixed-size
envelope (spec Chapter 9):

    BcastPackData { CHAR cNetId[2]; SHORT iNoPackets; CHAR cPackData[512] }

``cPackData`` holds ``iNoPackets`` sequentially-packed records, each shaped as

    COMPRESSION_BROADCAST_DATA { SHORT CompressionLen; CHAR BroadcastData[] }

``CompressionLen`` is the length of the *compressed* payload. Zero means the
payload is not compressed (the common offline/simulated case). Non-zero
payloads must be decompressed with LZO (``lzo1z_decompress``); this module
accepts a pluggable decompressor because a pure-Python LZO is not bundled.

Inside each record's payload the first 8 bytes precede the BCAST_HEADER: byte
0 is the market type ('2' = Futures & Options) and the remaining 7 bytes are
ignored. The BCAST message starts at byte 9, i.e. offset 8.

This module implements the envelope/framing layer only. It returns full raw
broadcast packets (BCAST_HEADER + body) for the broadcast codec to decode.
"""

from __future__ import annotations

import struct
from collections.abc import Callable

#: Total size of the fixed BcastPackData envelope.
_BCAST_ENVELOPE_SIZE = 2 + 2 + 512  # cNetId + iNoPackets + cPackData

#: The 8-byte market-info prefix that precedes the BCAST_HEADER in each record.
MARKET_INFO_PREFIX_LENGTH = 8


class BroadcastUnpackError(Exception):
    """Raised when a broadcast envelope cannot be unpacked."""


def pack_broadcast_envelope(records: list[bytes], *, net_id: str = "02") -> bytes:
    """Build a BcastPackData envelope from raw broadcast packets.

    Each entry in ``records`` is a full broadcast packet (BCAST_HEADER +
    body). The packets are wrapped with a zero CompressionLen header and the
    8-byte market-info prefix (market type in the first byte), then packed
    sequentially into a 512-byte ``cPackData`` buffer.

    ``net_id`` identifies the broadcast machine (spec: Equity 4, F&O 2,
    Currency 6); it is blank-padded to two characters.
    """
    net_id_bytes = net_id.encode("ascii").ljust(2, b" ")[:2]
    pack_data = bytearray(b"\x00" * 512)
    offset = 0
    for packet in records:
        record = b"\x00\x00" + b"2" + b"\x00" * 7 + packet
        end = offset + len(record)
        if end > 512:
            raise BroadcastUnpackError("broadcast records exceed 512-byte buffer")
        pack_data[offset:end] = record
        offset = end
    header = net_id_bytes + struct.pack(">h", len(records))
    return header + bytes(pack_data)


def unpack_broadcast_envelope(
    raw: bytes,
    *,
    decompress: Callable[[bytes], bytes] | None = None,
) -> tuple[str, list[bytes]]:
    """Unpack a BcastPackData envelope into raw broadcast packets.

    Returns ``(net_id, packets)`` where each packet is a full broadcast packet
    (BCAST_HEADER + body) ready for :func:`NNFCodec.decode_broadcast`.

    ``decompress`` is invoked for records with a non-zero CompressionLen and
    must return the decompressed payload. When ``None`` and a compressed
    record is encountered a :class:`BroadcastUnpackError` is raised (real NSE
    traffic uses LZO, which is not bundled here).
    """
    if len(raw) < 4:
        raise BroadcastUnpackError(f"broadcast envelope too short: {len(raw)}")
    net_id = raw[0:2].decode("ascii", errors="replace")
    no_packets = struct.unpack_from(">h", raw, 2)[0]
    if no_packets < 0:
        raise BroadcastUnpackError(f"negative packet count: {no_packets}")
    pack_data = raw[4:]

    packets: list[bytes] = []
    offset = 0
    for _ in range(no_packets):
        if offset + 2 > len(pack_data):
            raise BroadcastUnpackError(
                f"packet {len(packets)} truncated at offset {offset}"
            )
        (compression_len,) = struct.unpack_from(">h", pack_data, offset)
        offset += 2
        if compression_len == 0:
            payload, consumed = _read_uncompressed_record(pack_data, offset)
            offset += consumed
        else:
            if decompress is None:
                raise BroadcastUnpackError(
                    "compressed broadcast record requires an LZO decompressor"
                )
            if offset + compression_len > len(pack_data):
                raise BroadcastUnpackError(
                    f"compressed payload truncated at offset {offset}"
                )
            payload = decompress(pack_data[offset : offset + compression_len])
            offset += compression_len
        if len(payload) < MARKET_INFO_PREFIX_LENGTH:
            raise BroadcastUnpackError(
                f"broadcast payload too short to carry market info: {len(payload)}"
            )
        # Skip the 8-byte market-info prefix; the BCAST_HEADER starts at the
        # 9th byte of the record.
        packets.append(payload[MARKET_INFO_PREFIX_LENGTH:])
    return net_id, packets


def _read_uncompressed_record(pack_data: bytes, offset: int) -> tuple[bytes, int]:
    """Read one uncompressed broadcast record.

    The record length is determined by the BCAST_HEADER ``message_length``
    field: the header sits at offset 8 within the payload and its length field
    is a SHORT at header offset 38 (payload offset 8 + 38 = 46). The full
    record is the 8-byte market prefix plus ``message_length`` bytes.
    """
    header_length_offset = offset + 8 + 38
    if header_length_offset + 2 > len(pack_data):
        raise BroadcastUnpackError(
            f"uncompressed record truncated at offset {offset}"
        )
    (message_length,) = struct.unpack_from(">h", pack_data, header_length_offset)
    if message_length < 40:
        raise BroadcastUnpackError(
            f"implausible BCAST message length: {message_length}"
        )
    record_length = MARKET_INFO_PREFIX_LENGTH + message_length
    if offset + record_length > len(pack_data):
        raise BroadcastUnpackError(
            f"uncompressed record extends past buffer at offset {offset}"
        )
    payload = pack_data[offset : offset + record_length]
    return payload, record_length
