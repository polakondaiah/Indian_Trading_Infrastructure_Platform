"""Spec-derived synthetic NNF fixtures.

These fixtures are SYNTHETIC, derived from the field tables in the NSE NNF
v9.49 specification. They are NOT recorded NSE traffic. They are used to test
the codec, session and adapter offline.
"""

from __future__ import annotations

from trading_platform.gateways.nnf.protocol.codec import encode
from trading_platform.gateways.nnf.protocol.messages import (
    BCAST_HEADER,
    MESSAGE_HEADER,
    BcastMboMbpMessage,
    BcastOnlyMbpMessage,
    BcastTickerMessage,
    ErrorResponseMessage,
    HeartbeatMessage,
    MboInfo,
    MbpInfo,
    MbpInformation,
    MessageDownloadRequest,
    OnlyMbpData,
    OrderCancellationMessage,
    OrderConfirmationMessage,
    OrderEntryMessage,
    OrderErrorMessage,
    OrderModificationMessage,
    PriceModificationMessage,
    SignOffMessage,
    SignOnMessage,
    TickerIndexInfo,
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


def build_bcast_mbo_mbp() -> BcastMboMbpMessage:
    """A synthetic BCAST_MBO_MBP per MS_BCAST_MBO_MBP (7200, 410 bytes)."""
    bids = [
        MbpInfo(quantity=50, price=11900 - i * 5, no_of_orders=3) for i in range(5)
    ]
    asks = [
        MbpInfo(quantity=40, price=12100 + i * 5, no_of_orders=4) for i in range(5)
    ]
    mbo = [
        MboInfo(trader_id=i + 1, quantity=10, price=12000, min_fill_qty=5)
        for i in range(5)
    ]
    return BcastMboMbpMessage(
        header=BCAST_HEADER(
            transaction_code=7200,
            message_length=410,
            bc_seq_no=1,
            timestamp2="20260101",
        ),
        token=123456,
        book_type=1,
        trading_status=1,
        volume_traded_today=1000,
        last_traded_price=12000,
        last_trade_quantity=75,
        last_trade_time=100,
        average_trade_price=11999,
        mbp_records=bids + asks,
        mbo_records=mbo,
        total_buy_quantity=500,
        total_sell_quantity=400,
        closing_price=11900,
        open_price=11850,
        high_price=12100,
        low_price=11750,
    )


def build_bcast_only_mbp() -> BcastOnlyMbpMessage:
    """A synthetic BCAST_ONLY_MBP per MS_BCAST_ONLY_MBP (7208, 470 bytes)."""
    bids = [
        MbpInformation(
            quantity=50, price=11900 - i * 5, number_of_orders=3, bb_buy_sell_flag=1
        )
        for i in range(5)
    ]
    asks = [
        MbpInformation(
            quantity=40, price=12100 + i * 5, number_of_orders=4, bb_buy_sell_flag=2
        )
        for i in range(5)
    ]
    return BcastOnlyMbpMessage(
        header=BCAST_HEADER(transaction_code=7208, message_length=470, bc_seq_no=2),
        no_of_records=1,
        records=[
            OnlyMbpData(
                token=123456,
                book_type=1,
                trading_status=1,
                volume_traded_today=1000,
                last_traded_price=12000,
                mbp_information=bids + asks,
                total_buy_quantity=500,
                total_sell_quantity=400,
                closing_price=11900,
            )
        ],
    )


def build_bcast_ticker() -> BcastTickerMessage:
    """A synthetic BCAST_TICKER per MS_TICKER_TRADE_DATA (7202, 484 bytes)."""
    return BcastTickerMessage(
        header=BCAST_HEADER(transaction_code=7202, message_length=484, bc_seq_no=3),
        number_of_records=2,
        records=[
            TickerIndexInfo(
                token=123456,
                market_type=1,
                fill_price=12000,
                fill_volume=75,
                open_interest=10000,
                day_hi_oi=12000,
                day_lo_oi=8000,
            ),
            TickerIndexInfo(
                token=2885,
                market_type=1,
                fill_price=256000,
                fill_volume=10,
                open_interest=0,
            ),
        ],
    )


NNF_FIXTURES.update(
    {
        "bcast_mbo_mbp": encode(build_bcast_mbo_mbp()),
        "bcast_only_mbp": encode(build_bcast_only_mbp()),
        "bcast_ticker": encode(build_bcast_ticker()),
    }
)