"""Spec-derived synthetic NNF fixtures.

These fixtures are SYNTHETIC, derived from the field tables in the NSE NNF
v9.49 specification. They are NOT recorded NSE traffic. They are used to test
the codec, session and adapter offline.
"""

from __future__ import annotations

from trading_platform.gateways.nnf.protocol.codec import encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    OrderEntryMessage,
    SignOnMessage,
)

#: Label clarifying the provenance of these fixtures.
FIXTURE_PROVENANCE = "SPEC_DERIVED_SYNTHETIC"


def build_signon_request() -> SignOnMessage:
    """A synthetic logon request per MS_SIGNON (transcode 2300)."""
    return SignOnMessage(
        header=MESSAGE_HEADER(
            transaction_code=2300,
            alpha_char="  ",
            message_length=278,
        ),
        user_id=10001,
        password="Neat@FO1",
        broker_id="BR001",
        branch_id=101,
        version_number=70200,
        user_type=0,
        sequence_number=0,
    )


def build_order_entry() -> OrderEntryMessage:
    """A synthetic order entry request per MS_OE_REQUEST (transcode 2000)."""
    return OrderEntryMessage(
        header=MESSAGE_HEADER(
            transaction_code=2000,
            alpha_char="NI",
            message_length=316,
        ),
        token_no=123456,
        order_type=2,  # LIMIT
        buy_sell_indicator=1,  # BUY
        volume=100,
        price=12000,  # 120.00 INR in paise
        disclosed_volume=100,
        broker_id="BR001",
        pan="PAN12345",
        algo_id=0,
    )


#: Canonical encoded fixtures keyed by a descriptive name.
NNF_FIXTURES: dict[str, bytes] = {
    "signon_request": encode(build_signon_request()),
    "order_entry_request": encode(build_order_entry()),
}