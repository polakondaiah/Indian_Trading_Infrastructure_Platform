"""NSE NNF protocol foundation (offline, spec-based).

This package implements the parts of the NSE NNF v9.49 protocol needed to
establish a clean, testable foundation: the common message header, the sign-on
(logon) message, and the order-entry request. Encoding/decoding follows the
specification exactly:

- big-endian wire format (values are twiddled on little-endian hosts)
- prices are transmitted in paise (value * 100)
- time is seconds since 1980-01-01
- character fields are uppercase, blank-padded, not NULL-terminated

No live NSE connectivity is implemented. This layer is exercised offline via
spec-derived synthetic fixtures.
"""

from __future__ import annotations

from trading_platform.gateways.nnf.adapter import NNFAdapter
from trading_platform.gateways.nnf.fixtures import NNF_FIXTURES
from trading_platform.gateways.nnf.protocol.codec import NNFCodec, decode, encode
from trading_platform.gateways.nnf.protocol.messages import (
    OrderEntryMessage,
    SignOnMessage,
)

__all__ = [
    "SignOnMessage",
    "OrderEntryMessage",
    "NNFCodec",
    "encode",
    "decode",
    "NNF_FIXTURES",
    "NNFAdapter",
]