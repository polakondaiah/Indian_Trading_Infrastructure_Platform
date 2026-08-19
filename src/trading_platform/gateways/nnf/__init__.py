"""NSE NNF protocol layer (offline, spec-based).

This package implements the parts of the NSE NNF v9.49 protocol needed for a
clean, testable foundation: the common message header, sign-on/sign-off,
order entry/modification/cancellation requests and their confirmations and
errors, price modification, message download, heartbeat and error responses.
Encoding/decoding follows the specification exactly:

- big-endian wire format (values are twiddled on little-endian hosts)
- prices are transmitted in paise (value * 100)
- time is seconds since 1980-01-01
- character fields are uppercase, blank-padded, not NULL-terminated

An :class:`NNFAdapter` implements :class:`ExecutionGateway` over either an
:class:`OfflineTransport` (packet capture, no network) or a loopback TCP
session against :class:`FakeExchangeServer` on 127.0.0.1. No live NSE
connectivity is implemented; the loopback exchange validates protocol and
transport integration only and is not a substitute for NSE compatibility.
"""

from __future__ import annotations

from trading_platform.gateways.nnf.adapter import NNFAdapter, OfflineTransport
from trading_platform.gateways.nnf.fixtures import NNF_FIXTURES
from trading_platform.gateways.nnf.live import LiveNnfAdapter, LiveNnfConfig
from trading_platform.gateways.nnf.loopback import (
    BroadcastInstrumentConfig,
    FakeBroadcastServer,
    FakeExchangeServer,
    LoopbackBroadcastTransport,
    LoopbackTransport,
)
from trading_platform.gateways.nnf.protocol.codec import NNFCodec, decode, encode
from trading_platform.gateways.nnf.protocol.framing import (
    DIRECT_FRAME_HEADER_SIZE,
    FrameChecksumError,
    build_direct_frame,
    compute_checksum,
    parse_direct_frame,
)
from trading_platform.gateways.nnf.protocol.messages import (
    OrderEntryMessage,
    SignOnMessage,
    TradeConfirmationMessage,
)
from trading_platform.gateways.nnf.transport import TcpTransport

__all__ = [
    "SignOnMessage",
    "OrderEntryMessage",
    "TradeConfirmationMessage",
    "NNFCodec",
    "encode",
    "decode",
    "NNF_FIXTURES",
    "NNFAdapter",
    "OfflineTransport",
    "LiveNnfAdapter",
    "LiveNnfConfig",
    "FakeExchangeServer",
    "LoopbackTransport",
    "TcpTransport",
    "BroadcastInstrumentConfig",
    "FakeBroadcastServer",
    "LoopbackBroadcastTransport",
    "DIRECT_FRAME_HEADER_SIZE",
    "FrameChecksumError",
    "build_direct_frame",
    "compute_checksum",
    "parse_direct_frame",
]
