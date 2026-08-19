"""Real TCP transport for the NNF direct interface.

The exchange exposes the direct interface (spec Chapter 11) as a plain TCP
connection. Every frame on that connection is wrapped in the 22-byte
direct-interface transport header (:mod:`~.framing`) that carries the packet
length, an incrementing sequence number and an MD5 checksum of the message
data.

:class:`TcpTransport` is the ``transport`` object used by
:class:`~.NNFAdapter`: it exposes the same ``connect``/``send``/``receive``/
``close``/``clear`` surface as the loopback transport, so swapping the
transport is the only change needed to move from the simulated exchange to a
real gateway. Unlike the loopback transport the transport header carries a
sequence number, which the adapter uses to detect gaps and request
retransmission.
"""

from __future__ import annotations

import asyncio
import ssl
from contextlib import suppress
from dataclasses import dataclass, field

from trading_platform.gateways.nnf.protocol.framing import (
    FrameTransform,
    build_direct_frame,
    read_direct_frame,
)


@dataclass
class TcpTransport:
    """Real TCP client transport speaking the direct-interface framing.

    Frames are wrapped in the 22-byte direct-interface transport header with
    an incrementing outbound sequence number. Inbound frames are unwrapped and
    authenticated (MD5 checksum by default, or the Chapter 10 AES-GCM
    transform when ``transform`` is set); the received sequence number is
    tracked so the adapter can detect a gap and request retransmission.

    ``ssl`` attaches a TLS context to the socket (spec Chapter 11 uses TLS 1.3
    on the gateway-router connection), so the same transport serves both the
    plain gateway socket and the TLS-protected GR connection.
    """

    host: str
    port: int
    transform: FrameTransform | None = None
    ssl: ssl.SSLContext | None = None
    _reader: asyncio.StreamReader | None = field(default=None, repr=False)
    _writer: asyncio.StreamWriter | None = field(default=None, repr=False)
    sent: list[bytes] = field(default_factory=list, repr=False)
    #: Sequence number to use for the next outbound frame.
    outbound_sequence: int = field(default=0, repr=False)
    #: Sequence number of the most recently received frame.
    last_received_sequence: int | None = field(default=None, repr=False)

    async def connect(self) -> None:
        self._reader, self._writer = await asyncio.open_connection(
            self.host, self.port, ssl=self.ssl
        )

    async def send(self, packet: bytes) -> None:
        if self._writer is None:
            raise RuntimeError("tcp transport not connected")
        frame = build_direct_frame(packet, self.outbound_sequence, transform=self.transform)
        self.sent.append(frame)
        self.outbound_sequence += 1
        self._writer.write(frame)
        await self._writer.drain()

    async def receive(self) -> bytes:
        if self._reader is None:
            raise RuntimeError("tcp transport not connected")
        sequence, message_data = await read_direct_frame(
            self._reader, transform=self.transform
        )
        self.last_received_sequence = sequence
        return message_data

    async def close(self) -> None:
        if self._writer is not None:
            self._writer.close()
            with suppress(ConnectionError, RuntimeError):
                await self._writer.wait_closed()
            self._writer = None
            self._reader = None

    def clear(self) -> None:
        self.sent.clear()
        self.outbound_sequence = 0
        self.last_received_sequence = None
