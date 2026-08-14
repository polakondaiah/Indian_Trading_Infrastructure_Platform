"""Spec-derived synthetic NNF fixtures.

These fixtures are SYNTHETIC, derived from the field tables in the NSE NNF
v9.49 specification. They are NOT recorded NSE traffic. They are used to test
the codec, session and adapter offline.
"""

from __future__ import annotations

from trading_platform.gateways.nnf.protocol.codec import encode
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    ErrorResponseMessage,
    HeartbeatMessage,
    MessageDownloadRequest,
    OrderCancellationMessage,
    OrderConfirmationMessage,
    OrderEntryMessage,
    OrderErrorMessage,
    OrderModificationMessage,
    PriceModificationMessage,
    SignOffMessage,
    SignOnMessage,
    TradeConfirmationMessage,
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


def build_order_confirmation() -> OrderConfirmationMessage:
    """A synthetic order confirmation per ORDER_CONFIRMATION (2073)."""
    return OrderConfirmationMessage(
        header=MESSAGE_HEADER(
            transaction_code=2073,
            alpha_char="NI",
            message_length=316,
        ),
        order_number=1,
        token_no=123456,
        order_type=2,
        buy_sell_indicator=1,
        volume=100,
        total_volume_remaining=100,
        price=12000,
        entry_date_time=1,
        last_modified=2,
    )


def build_order_modification() -> OrderModificationMessage:
    """A synthetic order modification request per ORDER_MOD_IN (2040)."""
    return OrderModificationMessage(
        header=MESSAGE_HEADER(
            transaction_code=2040,
            alpha_char="NI",
            message_length=316,
        ),
        order_number=1,
        modified_cancelled_by="T",
        token_no=123456,
        order_type=2,
        buy_sell_indicator=1,
        volume=50,
        price=12100,
    )


def build_order_cancellation() -> OrderCancellationMessage:
    """A synthetic order cancellation request per ORDER_CANCEL_IN (2070)."""
    return OrderCancellationMessage(
        header=MESSAGE_HEADER(
            transaction_code=2070,
            alpha_char="NI",
            message_length=316,
        ),
        order_number=1,
        modified_cancelled_by="T",
        token_no=123456,
        order_type=2,
        buy_sell_indicator=1,
    )


def build_order_error() -> OrderErrorMessage:
    """A synthetic order error response per ORDER_ERROR (2231)."""
    return OrderErrorMessage(
        header=MESSAGE_HEADER(
            transaction_code=2231,
            alpha_char="NI",
            message_length=316,
            error_code=9,
        ),
        order_number=1,
        reason_code=1,
    )


def build_price_modification() -> PriceModificationMessage:
    """A synthetic price modification request per PRICE_MOD (2013)."""
    return PriceModificationMessage(
        header=MESSAGE_HEADER(
            transaction_code=2013,
            alpha_char="NI",
            message_length=106,
        ),
        token_no=123456,
        order_number=1,
        buy_sell_indicator=1,
        price=12100,
        volume=100,
    )


def build_error_response() -> ErrorResponseMessage:
    """A synthetic general error response per ERROR_RESPONSE_OUT (2302)."""
    return ErrorResponseMessage(
        header=MESSAGE_HEADER(
            transaction_code=2302,
            alpha_char="  ",
            message_length=182,
        ),
        key="123456",
        error_message="ERR_INVALID_MSG_LENGTH",
    )


def build_signoff_request() -> SignOffMessage:
    """A synthetic logoff request per SIGN_OFF_REQUEST_IN (2320)."""
    return SignOffMessage(
        header=MESSAGE_HEADER(
            transaction_code=2320,
            alpha_char="  ",
            message_length=40,
        )
    )


def build_heartbeat() -> HeartbeatMessage:
    """A synthetic heartbeat per HEARTBEAT (23506)."""
    return HeartbeatMessage(
        header=MESSAGE_HEADER(
            transaction_code=23506,
            message_length=40,
        )
    )


def build_download_request() -> MessageDownloadRequest:
    """A synthetic message download request per DOWNLOAD_REQUEST (7000)."""
    return MessageDownloadRequest(
        header=MESSAGE_HEADER(
            transaction_code=7000,
            alpha_char="\x01",
            message_length=48,
        ),
        sequence_number=0,
    )


def build_trade_confirmation() -> TradeConfirmationMessage:
    """A synthetic unsolicited trade confirmation per TRADE_CONFIRMATION (2222).

    Matches the ``order_confirmation`` fixture: order 1 buys 100 NIFTY at
    120.00 INR; 75 units trade at 120.00, leaving 25 remaining.
    """
    return TradeConfirmationMessage(
        header=MESSAGE_HEADER(
            transaction_code=2222,
            alpha_char="NI",
            message_length=296,
        ),
        response_order_number=1,
        broker_id="BR001",
        trader_number=0,
        buy_sell_indicator=1,  # BUY
        original_volume=100,
        disclosed_volume=100,
        remaining_volume=25,
        disclosed_volume_remaining=25,
        price=12000,
        fill_number=1,
        fill_quantity=75,
        fill_price=12000,
        volume_filled_today=75,
        activity_type="B",
        token_no=123456,
    )


#: Canonical encoded fixtures keyed by a descriptive name.
NNF_FIXTURES: dict[str, bytes] = {
    "signon_request": encode(build_signon_request()),
    "order_entry_request": encode(build_order_entry()),
    "order_confirmation": encode(build_order_confirmation()),
    "order_modification_request": encode(build_order_modification()),
    "order_cancellation_request": encode(build_order_cancellation()),
    "order_error": encode(build_order_error()),
    "price_modification_request": encode(build_price_modification()),
    "error_response": encode(build_error_response()),
    "signoff_request": encode(build_signoff_request()),
    "heartbeat": encode(build_heartbeat()),
    "download_request": encode(build_download_request()),
    "trade_confirmation": encode(build_trade_confirmation()),
}