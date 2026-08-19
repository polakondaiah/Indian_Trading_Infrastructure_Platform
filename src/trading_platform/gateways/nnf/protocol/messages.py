"""NNF protocol message structures.

These structures mirror the field layouts from the NSE NNF v9.49
specification (MESSAGE_HEADER, MS_SIGNON, MS_OE_REQUEST, PRICE_MOD,
MS_ERROR_RESPONSE, MS_MESSAGE_DOWNLOAD, SIGNOFF). Field offsets, types and
packet lengths are transcribed from the specification tables; no fields are
invented. Only the interactive request/response subset needed for the offline
adapter is modelled.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

#: Protocol epoch: seconds since midnight 1980-01-01 (spec §Guidelines).
NNF_EPOCH = datetime(1980, 1, 1, tzinfo=UTC)


def to_nnf_time(value: datetime) -> int:
    """Convert a UTC datetime to seconds since the NNF epoch."""
    return int((value.astimezone(UTC) - NNF_EPOCH).total_seconds())


def from_nnf_time(seconds: int) -> datetime:
    return NNF_EPOCH + timedelta(seconds=seconds)


def price_to_paise(value: Decimal) -> int:
    """Prices travel as paise (value * 100), rounded to nearest paise."""
    return int((value * 100).to_integral_value())


def paise_to_price(paise: int) -> Decimal:
    return Decimal(paise) / 100


# ---------------------------------------------------------------------------
# MESSAGE_HEADER (spec Table 1, 40 bytes)
# ---------------------------------------------------------------------------


class MESSAGE_HEADER(BaseModel):
    """Common 40-byte header prefixed to every NNF packet."""

    model_config = ConfigDict(validate_assignment=True)

    transaction_code: int
    log_time: int = 0
    alpha_char: str = "  "
    trader_id: int = 0
    error_code: int = 0
    timestamp: int = 0
    timestamp1: str = " " * 8
    timestamp2: str = " " * 8
    message_length: int = 40

    packet_length: ClassVar[int] = 40


# ---------------------------------------------------------------------------
# Message base
# ---------------------------------------------------------------------------


class MessagePacket(BaseModel):
    """Base for fixed-length NNF packets carrying a MESSAGE_HEADER."""

    model_config = ConfigDict(validate_assignment=True)

    header: MESSAGE_HEADER

    packet_length: ClassVar[int]
    transaction_code: ClassVar[int]

    def build_header(self, message_length: int | None = None) -> MESSAGE_HEADER:
        return self.header.model_copy(
            update={"message_length": message_length or self.packet_length}
        )


# ---------------------------------------------------------------------------
# MS_SIGNON (spec Table 6, 278 bytes, transcodes 2300/2301)
# ---------------------------------------------------------------------------


class SignOnMessage(MessagePacket):
    """Logon request/response. Only the core fields are modelled."""

    user_id: int = 0
    password: str = ""
    trader_name: str = ""
    broker_id: str = ""
    branch_id: int = 0
    version_number: int = 0
    user_type: int = 0
    sequence_number: int = 0

    packet_length: ClassVar[int] = 278
    transaction_code: ClassVar[int] = 2300


# ---------------------------------------------------------------------------
# MS_ERROR_RESPONSE (spec, 182 bytes, transcode ERROR_RESPONSE_OUT 2302)
# ---------------------------------------------------------------------------


class ErrorResponseMessage(MessagePacket):
    """General error response (header + Key + ErrorMessage)."""

    key: str = ""
    error_message: str = ""

    packet_length: ClassVar[int] = 182
    transaction_code: ClassVar[int] = 2302


# ---------------------------------------------------------------------------
# MS_OE_REQUEST (spec Table 26/27/28/29, 316 bytes, transcode 2000)
# ---------------------------------------------------------------------------
#: OrderType values from the spec (ORDER_TYPE section).
ORDER_TYPES = {
    1: "MARKET",
    2: "LIMIT",
}

#: Buy/SellIndicator values from the spec.
BUY_SELL_INDICATOR = {
    1: "BUY",
    2: "SELL",
}

#: Modified / CancelledBy values (spec MS_OM_REQUEST / order management).
MODIFIED_CANCELLED_BY = {
    "T": "TRADER",
    "B": "BRANCH_MANAGER",
    "M": "CORPORATE_MANAGER",
    "C": "EXCHANGE",
}

#: Open / Close indicator values (spec MS_OE_REQUEST).
OPEN_CLOSE_INDICATOR = {
    "O": "OPEN",
    "C": "CLOSE",
}

#: Pro / Client indicator values (spec MS_OE_REQUEST).
PRO_CLIENT_INDICATOR = {
    1: "CLIENT",
    2: "BROKER",
}


class OrderEntryMessage(MessagePacket):
    """Order entry request (BOARD_LOT_IN 2000) and its response variants.

    The full MS_OE_REQUEST field layout (spec Table 26) is modelled. Bit-flag
    structures (ST_ORDER_FLAGS, ADDITIONAL_ORDER_FLAGS, filler bits) and the
    reserved fields are intentionally not decoded; they occupy reserved byte
    ranges that remain untouched on the wire (see codec invariants).
    """

    participant_type: str = ""
    competitor_period: int = 0
    solicitor_period: int = 0
    modified_cancelled_by: str = ""
    reason_code: int = 0
    token_no: int = 0
    # CONTRACT_DESC (spec Table 27) sub-fields.
    instrument_name: str = ""
    symbol: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    ca_level: int = 0
    counter_party_broker_id: str = ""
    closeout_flag: str = ""
    order_type: int = 0
    order_number: int = 0
    account_number: str = ""
    book_type: int = 0
    buy_sell_indicator: int = 0
    disclosed_volume: int = 0
    disclosed_volume_remaining: int = 0
    total_volume_remaining: int = 0
    volume: int = 0
    volume_filled_today: int = 0
    price: int = 0
    trigger_price: int = 0
    good_till_date: int = 0
    entry_date_time: int = 0
    minimum_fill: int = 0
    last_modified: int = 0
    branch_id: int = 0
    trader_id: int = 0
    broker_id: str = ""
    open_close: str = ""
    settlor: str = ""
    pro_client_indicator: int = 0
    settlement_period: int = 0
    nnf_field: int = 0
    mkt_replay: int = 0
    pan: str = ""
    algo_id: int = 0
    last_activity_reference: int = 0

    packet_length: ClassVar[int] = 316
    transaction_code: ClassVar[int] = 2000


class OrderModificationMessage(OrderEntryMessage):
    """Order modification request (ORDER_MOD_IN 2040)."""

    transaction_code: ClassVar[int] = 2040


class OrderModificationRejectMessage(OrderEntryMessage):
    """Order modification rejection (ORDER_MOD_REJECT 2042)."""

    transaction_code: ClassVar[int] = 2042


class OrderCancellationMessage(OrderEntryMessage):
    """Order cancellation request (ORDER_CANCEL_IN 2070)."""

    transaction_code: ClassVar[int] = 2070


class OrderCancellationRejectMessage(OrderEntryMessage):
    """Order cancellation rejection (ORDER_CANCEL_REJECT 2072)."""

    transaction_code: ClassVar[int] = 2072


class OrderConfirmationMessage(OrderEntryMessage):
    """Order confirmation (ORDER_CONFIRMATION 2073)."""

    transaction_code: ClassVar[int] = 2073


class OrderModificationConfirmationMessage(OrderEntryMessage):
    """Order modification confirmation (ORDER_MOD_CONFIRMATION 2074)."""

    transaction_code: ClassVar[int] = 2074


class OrderCancellationConfirmationMessage(OrderEntryMessage):
    """Order cancellation confirmation (ORDER_CANCEL_CONFIRMATION 2075)."""

    transaction_code: ClassVar[int] = 2075


class PriceConfirmationMessage(OrderEntryMessage):
    """Price confirmation (PRICE_CONFIRMATION 2012)."""

    transaction_code: ClassVar[int] = 2012


class OrderErrorMessage(OrderEntryMessage):
    """Order error (ORDER_ERROR 2231)."""

    transaction_code: ClassVar[int] = 2231


class BatchOrderCancelMessage(OrderEntryMessage):
    """Batch order cancellation (BATCH_ORDER_CANCEL 9002).

    Uses the MS_OE_REQUEST layout (316 bytes) with the cancellation time in
    LastModifiedTime (spec Chapter 4, Batch Order Cancellation).
    """

    transaction_code: ClassVar[int] = 9002


class KillSwitchMessage(OrderEntryMessage):
    """Kill switch request (KILL_SWITCH_IN 2062).

    Uses the MS_OE_REQUEST layout (316 bytes). TraderId 0 signals a member
    level kill switch; a valid token targets one contract; -1 cancels all
    (spec Chapter 4 / Chapter 13).
    """

    transaction_code: ClassVar[int] = 2062


# ---------------------------------------------------------------------------
# MS_TRADE_CONFIRM (spec Table 37, 296 bytes, transcode 2222)
# ---------------------------------------------------------------------------
#: ActivityType values from the spec (MS_TRADE_CONFIRM).
TRADE_ACTIVITY_TYPES = {
    "B": "BUY",
    "S": "SELL",
}


class TradeConfirmationMessage(MessagePacket):
    """Trade/execution report (TRADE_CONFIRMATION 2222).

    Unsolicited message generated when an order of the trader trades completely
    or partially (spec Chapter 7). The 296-byte layout is shared with the
    trade-family messages that reuse MS_TRADE_CONFIRM.
    """

    response_order_number: int = 0
    broker_id: str = ""
    trader_number: int = 0
    account_number: str = ""
    buy_sell_indicator: int = 0
    original_volume: int = 0
    disclosed_volume: int = 0
    remaining_volume: int = 0
    disclosed_volume_remaining: int = 0
    price: int = 0
    good_till_date: int = 0
    fill_number: int = 0
    fill_quantity: int = 0
    fill_price: int = 0
    volume_filled_today: int = 0
    activity_type: str = ""
    activity_time: int = 0
    counter_trader_order_number: int = 0
    counter_broker_id: str = ""
    token_no: int = 0
    # CONTRACT_DESC (spec Table 27) sub-fields.
    instrument_name: str = ""
    symbol: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    ca_level: int = 0
    open_close: str = ""
    old_open_close: str = ""
    book_type: str = ""
    old_account_number: str = ""
    participant: str = ""
    old_participant: str = ""
    pan: str = ""
    old_pan: str = ""
    algo_id: int = 0
    last_activity_reference: int = 0

    packet_length: ClassVar[int] = 296
    transaction_code: ClassVar[int] = 2222


class OnStopNotificationMessage(TradeConfirmationMessage):
    """Stop-loss order triggering (ON_STOP_NOTIFICATION 2212)."""

    transaction_code: ClassVar[int] = 2212


class TradeCancellationConfirmationMessage(TradeConfirmationMessage):
    """Trade cancellation confirmation (TRADE_CANCEL_CONFIRM 2282)."""

    transaction_code: ClassVar[int] = 2282


class TradeCancellationRejectMessage(TradeConfirmationMessage):
    """Trade cancellation rejection (TRADE_CANCEL_REJECT 2286)."""

    transaction_code: ClassVar[int] = 2286


class TradeModificationConfirmationMessage(TradeConfirmationMessage):
    """Trade modification confirmation (TRADE_MODIFY_CONFIRM 2287)."""

    transaction_code: ClassVar[int] = 2287


class TradeModificationRejectMessage(TradeConfirmationMessage):
    """Trade modification rejection (TRADE_MODIFY_REJECT 2288)."""

    transaction_code: ClassVar[int] = 2288


class GiveUpResponseMessage(MessagePacket):
    """Give-up approve/reject confirmation (GIVEUP_RESPONSE 4506/4507, 122 bytes).

    Sent to the trading member's terminal when the Clearing Member approves
    (4506, ``giveup_flag`` ``'A'``) or rejects (4507, ``giveup_flag`` ``'R'``)
    a participant trade (spec Chapter 14). The 79-byte GIVEUP structure
    re-identifies the original order and fill.
    """

    reason_code: int = 0
    order_number: int = 0
    fill_number: int = 0
    instrument_name: str = ""
    symbol: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    ca_level: int = 0
    fill_volume: int = 0
    fill_price: int = 0
    broker_id: str = ""
    buy_sell: int = 0
    book_type: int = 0
    last_modified_date_time: int = 0
    initiated_by_control: str = ""
    open_close: str = ""
    participant: str = ""
    giveup_flag: str = ""
    deleted: str = ""

    packet_length: ClassVar[int] = 122
    transaction_code: ClassVar[int] = 4506


class GiveUpApproveConfirmationMessage(GiveUpResponseMessage):
    """Give-up approval confirmation (GIVEUP_APP_CONFIRM_TM 4506)."""

    transaction_code: ClassVar[int] = 4506


class GiveUpRejectConfirmationMessage(GiveUpResponseMessage):
    """Give-up rejection confirmation (GIVEUP_REJ_CONFIRM_TM 4507)."""

    transaction_code: ClassVar[int] = 4507


# ---------------------------------------------------------------------------
# Trimmed structures (pragma pack(2)) — spec Tables 136-140.
# ---------------------------------------------------------------------------

#: Trimmed order entry request / trimmed ack (Table 136).
TRIMMED_BOARD_LOT_IN_TR = 20000
TRIMMED_BOARD_LOT_ACK_IN_TR = 20400
#: Trimmed order mod / cxl / quick-cancel requests + acks (Table 138).
TRIMMED_ORDER_MOD_IN_TR = 20040
TRIMMED_ORDER_CANCEL_IN_TR = 20070
TRIMMED_ORDER_QUICK_CANCEL_IN_TR = 20060
TRIMMED_ORDER_MOD_ACK_IN_TR = 20402
TRIMMED_ORDER_CANCEL_ACK_IN_TR = 20404
#: Trimmed order responses (Table 139).
TRIMMED_ORDER_CONFIRMATION_TR = 20073
TRIMMED_ORDER_MOD_CONFIRMATION_TR = 20074
TRIMMED_ORDER_CXL_CONFIRMATION_TR = 20075
#: Trimmed trade confirmation (Table 140).
TRIMMED_TRADE_CONFIRMATION_TR = 20222
#: Immediate-ack response family (Table 102, MS_ACK_RESPONSE).
QUICK_ACK_OE_RESP_TR = 20401
QUICK_ACK_OM_RESP_TR = 20403
QUICK_ACK_OC_RESP_TR = 20405
QUICK_ACK_PM_RESP_TR = 20407
QUICK_ACK_SP_RESP_TR = 20409
QUICK_ACK_TWOL_RESP_TR = 20411
QUICK_ACK_THRL_RESP_TR = 20413
QUICK_ACK_SP_CANCEL_RESP_TR = 20415
QUICK_ACK_SP_MOD_RESP_TR = 20417


class TrimmedMessage(BaseModel):
    """Base for trimmed (pack(2)) NNF packets.

    Trimmed structures omit the 40-byte MESSAGE_HEADER and begin directly
    with a two-byte TransactionCode (spec §Trimmed Structures). Wire offsets
    are the C struct offsets; the codec writes the declared layout verbatim.
    """

    model_config = ConfigDict(validate_assignment=True)

    transaction_code: int = 0

    packet_length: ClassVar[int]


class TrimmedOrderEntryMessage(TrimmedMessage):
    """Trimmed order entry request/ack (MS_OE_REQUEST_TR, 158 bytes).

    Shared by BOARD_LOT_IN_TR (20000) and TRIMMED_BOARD_LOT_ACK_IN (20400).
    """

    user_id: int = 0
    reason_code: int = 0
    token_no: int = 0
    # CONTRACT_DESC_TR (Table 137, 26 bytes) sub-fields.
    instrument_name: str = ""
    symbol: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    account_number: str = ""
    book_type: int = 0
    buy_sell_indicator: int = 0
    disclosed_volume: int = 0
    volume: int = 0
    price: int = 0
    good_till_date: int = 0
    branch_id: int = 0
    trader_id: int = 0
    broker_id: str = ""
    open_close: str = ""
    settlor: str = ""
    pro_client_indicator: int = 0
    nnf_field: int = 0
    pan: str = ""
    algo_id: int = 0

    packet_length: ClassVar[int] = 158


class TrimmedModCxlMessage(TrimmedMessage):
    """Trimmed order mod/cxl/quick-cancel request + ack (MS_OM_REQUEST_TR).

    Shared by ORDER_MOD_IN_TR (20040), ORDER_CANCEL_IN_TR (20070),
    ORDER_QUICK_CANCEL_IN_TR (20060), TRIMMED_ORDER_MOD_ACK_IN (20402) and
    TRIMMED_ORDER_CANCEL_ACK_IN (20404).
    """

    user_id: int = 0
    modified_cancelled_by: str = ""
    token_no: int = 0
    # CONTRACT_DESC_TR (Table 137, 26 bytes) sub-fields.
    instrument_name: str = ""
    symbol: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    order_number: int = 0
    account_number: str = ""
    book_type: int = 0
    buy_sell_indicator: int = 0
    disclosed_volume: int = 0
    disclosed_volume_remaining: int = 0
    total_volume_remaining: int = 0
    volume: int = 0
    volume_filled_today: int = 0
    price: int = 0
    good_till_date: int = 0
    entry_date_time: int = 0
    last_modified: int = 0
    branch_id: int = 0
    trader_id: int = 0
    broker_id: str = ""
    open_close: str = ""
    settlor: str = ""
    pro_client_indicator: int = 0
    nnf_field: int = 0
    pan: str = ""
    algo_id: int = 0
    last_activity_reference: int = 0

    packet_length: ClassVar[int] = 186


class TrimmedOrderResponseMessage(TrimmedMessage):
    """Trimmed order confirmation (MS_OE_RESPONSE_TR, 240 bytes).

    Shared by ORDER_CONFIRMATION_TR (20073), ORDER_MOD_CONFIRMATION_TR
    (20074) and ORDER_CXL_CONFIRMATION_TR (20075).
    """

    log_time: int = 0
    user_id: int = 0
    error_code: int = 0
    timestamp: int = 0
    timestamp2: str = ""
    modified_cancelled_by: str = ""
    reason_code: int = 0
    token_no: int = 0
    # CONTRACT_DESC_TR (Table 137, 26 bytes) sub-fields.
    instrument_name: str = ""
    symbol: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    closeout_flag: str = ""
    timestamp_ns: int = 0
    order_number: int = 0
    account_number: str = ""
    book_type: int = 0
    buy_sell_indicator: int = 0
    disclosed_volume: int = 0
    disclosed_volume_remaining: int = 0
    total_volume_remaining: int = 0
    volume: int = 0
    volume_filled_today: int = 0
    price: int = 0
    good_till_date: int = 0
    entry_date_time: int = 0
    last_modified: int = 0
    branch_id: int = 0
    trader_id: int = 0
    broker_id: str = ""
    open_close: str = ""
    settlor: str = ""
    pro_client_indicator: int = 0
    nnf_field: int = 0
    pan: str = ""
    algo_id: int = 0
    last_activity_reference: int = 0

    packet_length: ClassVar[int] = 240


class TrimmedTradeConfirmationMessage(TrimmedMessage):
    """Trimmed trade confirmation (MS_TRADE_CONFIRM_TR, 230 bytes)."""

    log_time: int = 0
    trader_id: int = 0
    timestamp: int = 0
    timestamp1: int = 0
    timestamp2: int = 0
    response_order_number: int = 0
    broker_id: str = ""
    account_number: str = ""
    buy_sell_indicator: int = 0
    original_volume: int = 0
    disclosed_volume: int = 0
    remaining_volume: int = 0
    disclosed_volume_remaining: int = 0
    price: int = 0
    good_till_date: int = 0
    fill_number: int = 0
    fill_quantity: int = 0
    fill_price: int = 0
    volume_filled_today: int = 0
    activity_type: str = ""
    activity_time: int = 0
    token_no: int = 0
    # CONTRACT_DESC_TR (Table 137, 26 bytes) sub-fields.
    instrument_name: str = ""
    symbol: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    open_close: str = ""
    book_type: str = ""
    participant: str = ""
    pan: str = ""
    algo_id: int = 0
    last_activity_reference: int = 0

    packet_length: ClassVar[int] = 230


class QuickAckResponseMessage(TrimmedMessage):
    """Immediate-ack response (MS_ACK_RESPONSE, 22 bytes, spec Ch 15).

    Sent immediately when the exchange receives an order-related message on
    the immediate-ack channel, before the final confirmation/rejection. Field
    layout per Table 102: TransactionCode at 0, TraderId at 2, TimeStamp at 6,
    Reference at 14, ErrorCode at 18, MessageLength at 20.
    """

    trader_id: int = 0
    timestamp: int = 0
    reference: int = 0
    error_code: int = 0
    message_length: int = 0

    packet_length: ClassVar[int] = 22


# ---------------------------------------------------------------------------
# MS_TRADE_INQ_DATA (spec Table 31, 234 bytes, transcodes 5445/5440/5441/2223)
# ---------------------------------------------------------------------------

#: Trade modification request transcode.
TRADE_MOD_IN = 5445
#: Trade cancellation request transcode.
TRADE_CANCEL_IN = 5440
#: Trade cancellation response transcode.
TRADE_CANCEL_OUT = 5441
#: Trade modification/cancellation error response transcode.
TRADE_ERROR = 2223


class TradeInquiryMessage(MessagePacket):
    """Trade modification/cancellation request + response (MS_TRADE_INQ_DATA).

    Shared by TRADE_MOD_IN (5445), TRADE_CANCEL_IN (5440),
    TRADE_CANCEL_OUT (5441) and TRADE_ERROR (2223). Uses the standard 40-byte
    MESSAGE_HEADER followed by the 194-byte body.
    """

    token_no: int = 0
    # CONTRACT_DESC (Table 27, 28 bytes) sub-fields.
    instrument_name: str = ""
    symbol: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    ca_level: int = 0
    fill_number: int = 0
    fill_quantity: int = 0
    fill_price: int = 0
    mkt_type: str = ""
    buy_open_close: str = ""
    buy_broker_id: str = ""
    sell_broker_id: str = ""
    trader_id: int = 0
    requested_by: str = ""
    sell_open_close: str = ""
    buy_account_number: str = ""
    sell_account_number: str = ""
    buy_pan: str = ""
    sell_pan: str = ""

    packet_length: ClassVar[int] = 234
    transaction_code: ClassVar[int] = TRADE_MOD_IN


class TradeCancellationRequestMessage(TradeInquiryMessage):
    """Trade cancellation request (TRADE_CANCEL_IN 5440)."""

    transaction_code: ClassVar[int] = TRADE_CANCEL_IN


class TradeCancellationOutMessage(TradeInquiryMessage):
    """Trade cancellation response (TRADE_CANCEL_OUT 5441)."""

    transaction_code: ClassVar[int] = TRADE_CANCEL_OUT


class TradeErrorResponseMessage(TradeInquiryMessage):
    """Trade modification/cancellation error (TRADE_ERROR 2223)."""

    transaction_code: ClassVar[int] = TRADE_ERROR


# ---------------------------------------------------------------------------
# PRICE_MOD (spec Table 30, 106 bytes, transcodes 2013/20406)
# ---------------------------------------------------------------------------


class PriceModificationMessage(MessagePacket):
    """Price modification request/ack (PRICE_MOD_IN 2013 / PRICE_MOD_ACK_IN)."""

    token_no: int = 0
    trader_id: int = 0
    order_number: int = 0
    buy_sell_indicator: int = 0
    price: int = 0
    volume: int = 0
    last_modified: int = 0
    reference: str = ""
    last_activity_reference: int = 0

    packet_length: ClassVar[int] = 106
    transaction_code: ClassVar[int] = 2013


# ---------------------------------------------------------------------------
# Chapter 8 bhavcopy report family (1833/11833/1836/1837/1838/1862)
# ---------------------------------------------------------------------------


class ContractDescription(BaseModel):
    """CONTRACT_DESC (spec Table 27, 28 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    instrument_name: str = ""
    symbol: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    ca_level: int = 0


class MktStatsData(BaseModel):
    """MKT_STATS_DATA (spec Table 48, 86 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    contract_desc: ContractDescription = ContractDescription()
    market_type: int = 0
    open_price: int = 0
    high_price: int = 0
    low_price: int = 0
    closing_price: int = 0
    total_quantity_traded: int = 0
    total_value_traded: float = 0.0
    previous_close_price: int = 0
    open_interest: int = 0
    chg_open_interest: int = 0
    indicator: str = ""


class EnhncdMktStatsData(BaseModel):
    """ENHNCD_MKT_STATS_DATA (spec Table 48.A, 82 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    contract_desc: ContractDescription = ContractDescription()
    market_type: int = 0
    open_price: int = 0
    high_price: int = 0
    low_price: int = 0
    closing_price: int = 0
    total_quantity_traded: int = 0
    total_value_traded: float = 0.0
    previous_close_price: int = 0
    open_interest: int = 0
    chg_open_interest: int = 0
    indicator: str = ""


class ReportHeaderMessage(MessagePacket):
    """Bhavcopy report header (MS_RP_HDR, spec Table 46, 108 bytes).

    Shared by RPRT_MARKET_STATS_OUT_RPT (1833) and the enhanced variant
    (11833). MessageType identifies the trading session.
    """

    message_type: str = ""
    report_date: int = 0
    user_type: int = 0
    broker_id: str = ""
    firm_name: str = ""
    trader_number: int = 0
    trader_name: str = ""

    packet_length: ClassVar[int] = 108
    transaction_code: ClassVar[int] = 1833


class ReportMarketStatsMessage(MessagePacket):
    """Bhavcopy market statistics (MS_RP_MARKET_STATS, spec Table 47, 388 bytes)."""

    message_type: str = ""
    number_of_records: int = 0
    mkt_stats: list[MktStatsData] = []

    packet_length: ClassVar[int] = 388
    transaction_code: ClassVar[int] = 1833


class EnhncdReportMarketStatsMessage(MessagePacket):
    """Enhanced bhavcopy statistics (ENHNCD_MS_RP_MARKET_STATS, Table 47.A, 372 bytes)."""

    message_type: str = ""
    number_of_records: int = 0
    mkt_stats: list[EnhncdMktStatsData] = []

    packet_length: ClassVar[int] = 372
    transaction_code: ClassVar[int] = 11833


class ReportTrailerMessage(MessagePacket):
    """Bhavcopy trailer (MS_RP_TRAILER, spec Table 55, 46 bytes).

    Shared by transcodes 1833/11833.
    """

    message_type: str = ""
    number_of_packets: int = 0

    packet_length: ClassVar[int] = 46
    transaction_code: ClassVar[int] = 1833


class MktIndexReportMessage(MessagePacket):
    """Market index report (MKT_IDX_RPT_DATA, spec Tables 49/50, 66 bytes)."""

    message_type: str = ""
    index_name: str = ""
    opening: int = 0
    high: int = 0
    low: int = 0
    closing: int = 0
    start: int = 0

    packet_length: ClassVar[int] = 66
    transaction_code: ClassVar[int] = 1836


class IndustryIndexData(BaseModel):
    """INDUSTRY_INDEX (spec Table 52, 35 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    industry_name: str = ""
    opening: int = 0
    high: int = 0
    low: int = 0
    closing: int = 0
    start: int = 0


class IndustryIndexReportMessage(MessagePacket):
    """Industry index report (IND_IDX_RPT_DATA, spec Tables 51/52, 394 bytes)."""

    message_type: str = ""
    number_of_records: int = 0
    industries: list[IndustryIndexData] = []

    packet_length: ClassVar[int] = 394
    transaction_code: ClassVar[int] = 1837


class SectorIndexData(BaseModel):
    """INDEX_DATA (spec Table 54, 19 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    sector_name: str = ""
    index_value: int = 0


class SectorIndexReportMessage(MessagePacket):
    """Sector index report (SECT_IDX_RPT_DATA, spec Tables 53/54, 248 bytes)."""

    message_type: str = ""
    industry_name: str = ""
    number_of_records: int = 0
    sectors: list[SectorIndexData] = []

    packet_length: ClassVar[int] = 248
    transaction_code: ClassVar[int] = 1838


class SpdReportHeaderMessage(MessagePacket):
    """Spread bhavcopy header (RP_HDR via SPD_BC_JRNL_VCT_MSG, spec Table 56, 108 bytes)."""

    message_type: str = ""
    org_scope: str = ""
    report_date: int = 0
    user_type: int = 0
    broker_number: str = ""
    broker_name: str = ""
    trader_number: int = 0
    trader_name: str = ""

    packet_length: ClassVar[int] = 108
    transaction_code: ClassVar[int] = 1862


class SpdStatsData(BaseModel):
    """SPD_STATS_DATA (spec Table 58, 78 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    market_type: int = 0
    instrument_name1: str = ""
    symbol1: str = ""
    expiry_date1: int = 0
    strike_price1: int = 0
    option_type1: str = ""
    ca_level1: int = 0
    instrument_name2: str = ""
    symbol2: str = ""
    expiry_date2: int = 0
    strike_price2: int = 0
    option_type2: str = ""
    ca_level2: int = 0
    open_pd: int = 0
    high_pd: int = 0
    low_pd: int = 0
    last_traded_pd: int = 0
    no_of_contracts_traded: int = 0


class SpdReportMarketStatsMessage(MessagePacket):
    """Spread bhavcopy statistics (RP_SPD_MKT_STATS, spec Table 57, 278 bytes)."""

    message_type: str = ""
    number_of_records: int = 0
    records: list[SpdStatsData] = []

    packet_length: ClassVar[int] = 278
    transaction_code: ClassVar[int] = 1862


class SpdReportTrailerMessage(MessagePacket):
    """Spread bhavcopy trailer (RP_TRAILER via 1862, spec Table 59, 46 bytes)."""

    message_type: str = ""
    number_of_packets: int = 0

    packet_length: ClassVar[int] = 46
    transaction_code: ClassVar[int] = 1862


# ---------------------------------------------------------------------------
# MS_SIGNOFF / SIGNOFF_OUT (spec, transcodes 2320/2321)
# ---------------------------------------------------------------------------


class SignOffMessage(MessagePacket):
    """Logoff request (SIGN_OFF_REQUEST_IN 2320); header only per spec."""

    packet_length: ClassVar[int] = 40
    transaction_code: ClassVar[int] = 2320


class SignOffOutMessage(MessagePacket):
    """Logoff confirmation (SIGN_OFF_REQUEST_OUT 2321)."""

    user_id: int = 0

    packet_length: ClassVar[int] = 190
    transaction_code: ClassVar[int] = 2321


# ---------------------------------------------------------------------------
# HEARTBEAT (spec, 40 bytes, transcode 23506)
# ---------------------------------------------------------------------------


class HeartbeatMessage(MessagePacket):
    """Heartbeat exchange; carries only the message header."""

    packet_length: ClassVar[int] = 40
    transaction_code: ClassVar[int] = 23506


# ---------------------------------------------------------------------------
# MS_MESSAGE_DOWNLOAD (spec Table 24, 48 bytes, transcode 7000)
# ---------------------------------------------------------------------------


class MessageDownloadRequest(MessagePacket):
    """Message download request (DOWNLOAD_REQUEST 7000)."""

    sequence_number: int = 0

    packet_length: ClassVar[int] = 48
    transaction_code: ClassVar[int] = 7000


class DownloadHeaderMessage(MessagePacket):
    """Message download header record (HEADER_RECORD 7011); header only."""

    packet_length: ClassVar[int] = 40
    transaction_code: ClassVar[int] = 7011


class DownloadDataMessage(MessagePacket):
    """Message download data record (MESSAGE_RECORD 7021).

    Per spec the record wraps one trader-specific message: the outer
    MESSAGE_HEADER (7021) is followed by the inner packet (its own
    MESSAGE_HEADER plus body). ``payload`` holds those raw inner bytes.
    """

    payload: bytes = b""

    transaction_code: ClassVar[int] = 7021

    def build_header(self, message_length: int | None = None) -> MESSAGE_HEADER:
        return self.header.model_copy(
            update={
                "message_length": message_length
                or (40 + len(self.payload))
            }
        )


class DownloadTrailerMessage(MessagePacket):
    """Message download trailer record (TRAILER_RECORD 7031); header only."""

    packet_length: ClassVar[int] = 40
    transaction_code: ClassVar[int] = 7031


# ---------------------------------------------------------------------------
# INVALID_MSG_LENGTH_RESPONSE (spec, transcode 2322)
# ---------------------------------------------------------------------------


class InvalidMessageLengthResponseMessage(MessagePacket):
    """Invalid message length response; echoes the offending packet.

    The spec states the host returns the same incoming packet structure with
    the transcode set to 2322 and the error code ERR_INVALID_MSG_LENGTH. The
    body therefore mirrors whatever request was sent; only the header is
    modelled.
    """

    packet_length: ClassVar[int] = 40
    transaction_code: ClassVar[int] = 2322


# ---------------------------------------------------------------------------
# BCAST_HEADER (spec Table 3, 40 bytes)
# ---------------------------------------------------------------------------


class BCAST_HEADER(BaseModel):
    """Common 40-byte broadcast header prefixed to every BCAST packet."""

    model_config = ConfigDict(validate_assignment=True)

    log_time: int = 0
    alpha_char: str = "  "
    transaction_code: int = 0
    error_code: int = 0
    bc_seq_no: int = 0
    timestamp2: str = " " * 8
    message_length: int = 40

    packet_length: ClassVar[int] = 40


class BroadcastPacket(BaseModel):
    """Base for fixed-length broadcast packets carrying a BCAST_HEADER."""

    model_config = ConfigDict(validate_assignment=True)

    header: BCAST_HEADER

    packet_length: ClassVar[int]
    transaction_code: ClassVar[int]

    def build_header(self, message_length: int | None = None) -> BCAST_HEADER:
        return self.header.model_copy(
            update={"message_length": message_length or self.packet_length}
        )


# ---------------------------------------------------------------------------
# ST_MBO_INFO (spec Table 75, 18 bytes) — a single market-by-order entry.
# ---------------------------------------------------------------------------


class MboInfo(BaseModel):
    """One order in the market-by-order record buffer."""

    model_config = ConfigDict(validate_assignment=True)

    trader_id: int = 0
    quantity: int = 0
    price: int = 0
    min_fill_qty: int = 0


# ---------------------------------------------------------------------------
# ST_MBP_INFO (spec Table 76, 10 bytes) — a single market-by-price level.
# ---------------------------------------------------------------------------


class MbpInfo(BaseModel):
    """One aggregated price level in the MBO/MBP record buffer."""

    model_config = ConfigDict(validate_assignment=True)

    quantity: int = 0
    price: int = 0
    no_of_orders: int = 0


# ---------------------------------------------------------------------------
# ST_TICKER_INDEX_INFO (spec Table 72, 26 bytes).
# ---------------------------------------------------------------------------


class TickerIndexInfo(BaseModel):
    """One ticker/derivative index record."""

    model_config = ConfigDict(validate_assignment=True)

    token: int = 0
    market_type: int = 0
    fill_price: int = 0
    fill_volume: int = 0
    open_interest: int = 0
    day_hi_oi: int = 0
    day_lo_oi: int = 0


# ---------------------------------------------------------------------------
# MS_BCAST_MBO_MBP (spec Table 73, 410 bytes, transcode 7200)
# ---------------------------------------------------------------------------


class BcastMboMbpMessage(BroadcastPacket):
    """Market-by-order / market-by-price update (BCAST_MBO_MBP_UPDATE 7200).

    Carries the five best buy and five best sell prices of the order book
    (``mbp_records``), the same five levels expanded order-by-order
    (``mbo_records``), plus today's traded volume, last traded price and the
    day's OHLC. Prices are in paise.
    """

    # ST_INTERACTIVE_MBO_DATA (spec Table 74, 235 bytes) begins at offset 40.
    token: int = 0
    book_type: int = 0
    trading_status: int = 0
    volume_traded_today: int = 0
    last_traded_price: int = 0
    net_change_indicator: str = ""
    net_price_change_from_closing_price: int = 0
    last_trade_quantity: int = 0
    last_trade_time: int = 0
    average_trade_price: int = 0
    auction_number: int = 0
    auction_status: int = 0
    initiator_type: int = 0
    initiator_price: int = 0
    initiator_quantity: int = 0
    auction_price: int = 0
    auction_quantity: int = 0
    # 10 × ST_MBO_INFO at offset 95 (within ST_INTERACTIVE_MBO_DATA).
    mbo_records: list[MboInfo] = Field(default_factory=list)
    # 10 × ST_MBP_INFO at offset 275.
    mbp_records: list[MbpInfo] = Field(default_factory=list)
    total_buy_quantity: int = 0
    total_sell_quantity: int = 0
    closing_price: int = 0
    open_price: int = 0
    high_price: int = 0
    low_price: int = 0

    packet_length: ClassVar[int] = 410
    transaction_code: ClassVar[int] = 7200


# ---------------------------------------------------------------------------
# MBP_INFORMATION (spec Table 81, 12 bytes) — Only-MBP price level.
# ---------------------------------------------------------------------------


class MbpInformation(BaseModel):
    """One price level in the Only-MBP record buffer.

    ``bb_buy_sell_flag`` distinguishes buy (1) from sell (2) levels so the
    depth book can be split into bids and asks without positional guessing.
    """

    model_config = ConfigDict(validate_assignment=True)

    quantity: int = 0
    price: int = 0
    number_of_orders: int = 0
    bb_buy_sell_flag: int = 0


# ---------------------------------------------------------------------------
# INTERACTIVE_ONLY_MBP_DATA (spec Table 80, 214 bytes)
# ---------------------------------------------------------------------------


class OnlyMbpData(BaseModel):
    """One security's only-MBP depth snapshot (10 levels with buy/sell flags)."""

    model_config = ConfigDict(validate_assignment=True)

    token: int = 0
    book_type: int = 0
    trading_status: int = 0
    volume_traded_today: int = 0
    last_traded_price: int = 0
    net_change_indicator: str = ""
    vol_trd_today_excd_indc: str = ""
    net_price_change_from_closing_price: int = 0
    last_trade_quantity: int = 0
    last_trade_time: int = 0
    average_trade_price: int = 0
    auction_number: int = 0
    auction_status: int = 0
    initiator_type: int = 0
    initiator_price: int = 0
    initiator_quantity: int = 0
    auction_price: int = 0
    auction_quantity: int = 0
    # 10 × MBP_INFORMATION at offset 56.
    mbp_information: list[MbpInformation] = Field(default_factory=list)
    bb_total_buy_flag: int = 0
    bb_total_sell_flag: int = 0
    total_buy_quantity: int = 0
    total_sell_quantity: int = 0
    closing_price: int = 0
    open_price: int = 0
    high_price: int = 0
    low_price: int = 0


# ---------------------------------------------------------------------------
# MS_BCAST_ONLY_MBP (spec Table 79, 470 bytes, transcode 7208)
# ---------------------------------------------------------------------------


class BcastOnlyMbpMessage(BroadcastPacket):
    """Only market-by-price update (BCAST_ONLY_MBP 7208).

    Two securities per packet, each carrying up to ten depth levels tagged
    buy/sell via :class:`MbpInformation`.
    """

    no_of_records: int = 0
    records: list[OnlyMbpData] = Field(default_factory=list)

    packet_length: ClassVar[int] = 470
    transaction_code: ClassVar[int] = 7208


# ---------------------------------------------------------------------------
# MS_TICKER_TRADE_DATA (spec Table 71, 484 bytes, transcode 7202)
# ---------------------------------------------------------------------------


class BcastTickerMessage(BroadcastPacket):
    """Ticker and market index update (BCAST_TICKER_AND_MKT_INDEX 7202).

    Up to 17 token records carrying the last traded price, volume and open
    interest for each instrument/index.
    """

    number_of_records: int = 0
    records: list[TickerIndexInfo] = Field(default_factory=list)

    packet_length: ClassVar[int] = 484
    transaction_code: ClassVar[int] = 7202


# ---------------------------------------------------------------------------
# Chapter 9 broadcast master data and status messages
# ---------------------------------------------------------------------------


class SecInfo(BaseModel):
    """SEC_INFO contract descriptor (spec Table 35, 30 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    instrument_name: str = ""
    symbol: str = ""
    series: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    ca_level: int = 0


class SecurityMasterUpdateMessage(BroadcastPacket):
    """Change in security master (BCAST_SECURITY_MSTR_CHG 7305, 298 bytes).

    Spec Table 60: token plus the SEC_INFO descriptor, eligibility and
    trading parameters (freeze quantity, credit rating, board lot, tick size)
    and the reference price for the security.
    """

    token: int = 0
    sec_info: SecInfo = SecInfo()
    permitted_to_trade: int = 0
    issued_capital: int = 0
    warning_quantity: int = 0
    freeze_quantity: int = 0
    credit_rating: str = ""
    issue_rate: int = 0
    issue_start_date: int = 0
    interest_payment_date: int = 0
    issue_maturity_date: int = 0
    margin_percentage: int = 0
    minimum_lot_quantity: int = 0
    board_lot_quantity: int = 0
    tick_size: int = 0
    name: str = ""
    listing_date: int = 0
    expiry_date: int = 0
    low_price_range: int = 0
    high_price_range: int = 0
    local_update_date_time: int = 0
    delete_flag: str = ""
    base_price: int = 0

    packet_length: ClassVar[int] = 298
    transaction_code: ClassVar[int] = 7305


class SpreadCombinationMasterUpdateMessage(BroadcastPacket):
    """Spread combination master update (BCAST_SPD_MSTR_CHG 7309, 132 bytes).

    Spec Table 34: two SEC_INFO leg descriptors plus the reference price,
    price-difference ranges, eligibility bit and delete flag.
    """

    token1: int = 0
    token2: int = 0
    sec_info1: SecInfo = SecInfo()
    sec_info2: SecInfo = SecInfo()
    reference_price: int = 0
    day_low_price_diff_range: int = 0
    day_high_price_diff_range: int = 0
    op_low_price_diff_range: int = 0
    op_high_price_diff_range: int = 0
    eligibility: int = 0
    delete_flag: str = ""

    packet_length: ClassVar[int] = 132
    transaction_code: ClassVar[int] = 7309


class InstrumentMasterUpdateMessage(BroadcastPacket):
    """Change in instrument master (BCAST_INST_MSTR_CHG 7324, 80 bytes).

    Spec Table 64.
    """

    instrument_id: int = 0
    instrument_name: str = ""
    instrument_description: str = ""
    instrument_update_time: int = 0
    delete_flag: str = ""

    packet_length: ClassVar[int] = 80
    transaction_code: ClassVar[int] = 7324


class ParticipantMasterUpdateMessage(BroadcastPacket):
    """Change in participant status (BCAST_PART_MSTR_CHG 7306, 84 bytes).

    Spec Table 65.
    """

    participant_id: str = ""
    participant_name: str = ""
    participant_status: str = ""
    participant_update_date_time: int = 0
    delete_flag: str = ""

    packet_length: ClassVar[int] = 84
    transaction_code: ClassVar[int] = 7306


class TokenAndEligibility(BaseModel):
    """TOKEN_AND_ELIGIBILITY record (spec Table 67, 12 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    token: int = 0
    #: Security status per market (ST_SEC_STATUS_PER_MARKET, 4 x 2 bytes).
    statuses: list[int] = Field(default_factory=list)


class SecurityStatusUpdateMessage(BroadcastPacket):
    """Change of security status (BCAST_STOCK_STATUS_CHG 7320, 462 bytes).

    Spec Table 66. The same structure carries BCAST_STOCK_STATUS_CHG_PREOPEN
    (7210).
    """

    number_of_records: int = 0
    records: list[TokenAndEligibility] = Field(default_factory=list)

    packet_length: ClassVar[int] = 462
    transaction_code: ClassVar[int] = 7320


class BroadcastTurnoverExceededMessage(BroadcastPacket):
    """Turnover limit exceeded / broker reactivated (9010/9011, 98 bytes).

    Spec Table 69.
    """

    broker_code: str = ""
    counter_broker_code: str = ""
    warning_type: int = 0
    token: int = 0
    instrument_name: str = ""
    symbol: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    ca_level: int = 0
    trade_number: int = 0
    trade_price: int = 0
    trade_volume: int = 0
    final: str = ""
    filler: str = ""

    packet_length: ClassVar[int] = 98
    transaction_code: ClassVar[int] = 9010


class BroadcastVctMessage(BroadcastPacket):
    """Market status broadcast (BCAST_VCT_MSGS 6511/6521/6531/6571, 320 bytes).

    Spec Table 70: a free-form broadcast message plus the security context
    (token, SEC_INFO, market type) and destination.
    """

    token: int = 0
    sec_info: SecInfo = SecInfo()
    market_type: int = 0
    broadcast_message_length: int = 0
    broadcast_message: str = ""

    packet_length: ClassVar[int] = 320
    transaction_code: ClassVar[int] = 6511


class GeneralMessageBroadcastMessage(BroadcastPacket):
    """General message broadcast (BCAST_JRNL_VCT_MSG 6501, 320 bytes).

    Spec Table 43: branch/broker addressed control message with action code
    and free-form broadcast text. Also used for market-wide OI limit (action
    code 'MWL') messages.
    """

    branch_number: int = 0
    broker_number: str = ""
    action_code: str = ""
    broadcast_message_length: int = 0
    broadcast_message: str = ""

    packet_length: ClassVar[int] = 320
    transaction_code: ClassVar[int] = 6501


class TraderInteractiveMessage(MessagePacket):
    """Control message to trader (CTRL_MSG_TO_TRADER 5295, 290 bytes).

    Spec Table 42 interactive variant: uses a MESSAGE_HEADER (not a
    BCAST_HEADER) followed by trader id and a free-form broadcast message.
    """

    trader_id: int = 0
    broadcast_message_length: int = 0
    broadcast_message: str = ""

    packet_length: ClassVar[int] = 290
    transaction_code: ClassVar[int] = 5295


class BroadcastContMessage(BroadcastPacket):
    """Exception/outage message (BCAST_CONT_MSG 5294, 244 bytes).

    Spec Chapter 12: StreamNumber and Status (1 = start of outage, 0 = end of
    outage), used for DR-45 continuity and stream outage dissemination.
    """

    stream_number: int = 0
    status: int = 0

    packet_length: ClassVar[int] = 244
    transaction_code: ClassVar[int] = 5294


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: market watch (7201 / 17201)
# ---------------------------------------------------------------------------


class MktWiseInfo(BaseModel):
    """ST_MKT_WISE_INFO (spec Table 84, 26 bytes) — one market-watch record."""

    model_config = ConfigDict(validate_assignment=True)

    st_indicator: int = 0
    buy_volume: int = 0
    buy_price: int = 0
    sell_volume: int = 0
    sell_price: int = 0
    last_trade_price: int = 0
    last_trade_time: int = 0


class EnhncdMktWiseInfo(BaseModel):
    """ST_ENHNCD_MKT_WISE_INFO (spec Table 84_A, 34 bytes).

    Like :class:`MktWiseInfo` but buy/sell volumes are LONG LONG.
    """

    model_config = ConfigDict(validate_assignment=True)

    st_indicator: int = 0
    buy_volume: int = 0
    buy_price: int = 0
    sell_volume: int = 0
    sell_price: int = 0
    last_trade_price: int = 0
    last_trade_time: int = 0


class MarketWatchRecord(BaseModel):
    """ST_MARKET_WATCH_BCAST (spec Table 83, 114 bytes).

    One token's three enhanced market-wise snapshots plus open interest.
    """

    model_config = ConfigDict(validate_assignment=True)

    token: int = 0
    mkt_wise_infos: list[EnhncdMktWiseInfo] = Field(default_factory=list)
    open_interest: int = 0


class EnhncdMarketWatchRecord(BaseModel):
    """ST_ENHNCD_MARKET_WATCH_BCAST (spec Table 83_A, 90 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    token: int = 0
    mkt_wise_infos: list[MktWiseInfo] = Field(default_factory=list)
    open_interest: int = 0


class BcastMarketWatchMessage(BroadcastPacket):
    """Market watch round robin (BCAST_MW_ROUND_ROBIN 7201, 498 bytes).

    Spec Table 82: up to four :class:`MarketWatchRecord` entries.
    """

    no_of_records: int = 0
    records: list[MarketWatchRecord] = Field(default_factory=list)

    packet_length: ClassVar[int] = 498
    transaction_code: ClassVar[int] = 7201


class BcastEnhncdMarketWatchMessage(BroadcastPacket):
    """Enhanced market watch round robin (BCAST_ENHNCD_MW_ROUND_ROBIN 17201,
    492 bytes).

    Spec Table 82_A: up to five :class:`EnhncdMarketWatchRecord` entries.
    """

    no_of_records: int = 0
    records: list[EnhncdMarketWatchRecord] = Field(default_factory=list)

    packet_length: ClassVar[int] = 492
    transaction_code: ClassVar[int] = 17201


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: multiple / industry index (7207 / 7203)
# ---------------------------------------------------------------------------


class MsIndices(BaseModel):
    """MS_INDICES (spec Table 87, 71 bytes) — one index snapshot."""

    model_config = ConfigDict(validate_assignment=True)

    index_name: str = ""
    index_value: int = 0
    high_index_value: int = 0
    low_index_value: int = 0
    opening_index: int = 0
    closing_index: int = 0
    percent_change: int = 0
    yearly_high: int = 0
    yearly_low: int = 0
    no_of_upmoves: int = 0
    no_of_downmoves: int = 0
    market_capitalisation: float = 0.0
    net_change_indicator: str = ""
    reserved: str = ""


class BcastIndicesMessage(BroadcastPacket):
    """Multiple index broadcast (BCAST_INDICES 7207, 468 bytes).

    Spec Table 86: up to six :class:`MsIndices` records.
    """

    number_of_records: int = 0
    records: list[MsIndices] = Field(default_factory=list)

    packet_length: ClassVar[int] = 468
    transaction_code: ClassVar[int] = 7207


class IndustryIndices(BaseModel):
    """INDUSTRY_INDICES (spec Table 89, 20 bytes) — one industry index."""

    model_config = ConfigDict(validate_assignment=True)

    industry_name: str = ""
    index_value: int = 0
    reserved: str = ""


class BcastIndustryIndicesMessage(BroadcastPacket):
    """Industry index broadcast (BCAST_INDUSTRY_INDEX_UPDATE 7203, 442 bytes).

    Spec Table 88: up to twenty :class:`IndustryIndices` records.
    """

    no_of_recs: int = 0
    records: list[IndustryIndices] = Field(default_factory=list)

    packet_length: ClassVar[int] = 442
    transaction_code: ClassVar[int] = 7203


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: global indices and contracts (7732 / 7733)
# ---------------------------------------------------------------------------


class GlobalIndexDetails(BaseModel):
    """INDEX_DETAILS (spec Table 91, 98 bytes) — one global index snapshot."""

    model_config = ConfigDict(validate_assignment=True)

    token: int = 0
    name: str = ""
    open: int = 0
    high: int = 0
    low: int = 0
    last: int = 0
    close: int = 0
    prev_close: int = 0
    life_high: int = 0
    life_low: int = 0


class GlobalIndicesMessage(MessagePacket):
    """Global indices broadcast (GI_INDICES_ASSETS 7732, 138 bytes).

    Spec Table 90.
    """

    index_details: GlobalIndexDetails = GlobalIndexDetails()

    packet_length: ClassVar[int] = 138
    transaction_code: ClassVar[int] = 7732


class ContractDetails(BaseModel):
    """CONTRACTS_DETAILS (spec Table 93, 122 bytes) — one global contract."""

    model_config = ConfigDict(validate_assignment=True)

    token: int = 0
    nse_symbol: str = ""
    instrument_name: str = ""
    exp_day: int = 0
    exp_month: int = 0
    exp_year: int = 0
    option_type: str = ""
    strike_price: int = 0
    bid_price: int = 0
    ask_price: int = 0
    bid_size: float = 0.0
    ask_size: float = 0.0
    open: int = 0
    high: int = 0
    low: int = 0
    last: int = 0
    close: int = 0
    prev_close: int = 0
    limit_high: int = 0
    limit_low: int = 0
    total_trades: float = 0.0
    open_interest: float = 0.0


class GlobalContractsMessage(MessagePacket):
    """Global contracts broadcast (GI_CONTRACT_ASSETS 7733, 162 bytes).

    Spec Table 92.
    """

    contract_details: ContractDetails = ContractDetails()

    packet_length: ClassVar[int] = 162
    transaction_code: ClassVar[int] = 7733


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: underlying open interest (7130 / 17130)
# ---------------------------------------------------------------------------


class OpenInterestRecord(BaseModel):
    """OPEN_INTEREST (spec Table 99, 8 bytes) — token + current OI."""

    model_config = ConfigDict(validate_assignment=True)

    token_no: int = 0
    current_oi: int = 0


class EnhncdOpenInterestRecord(BaseModel):
    """ENHNCD_OPEN_INTEREST (spec Table 99_A, 12 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    token_no: int = 0
    current_oi: int = 0


class BcastUnderlyingOiMessage(BroadcastPacket):
    """Underlying open interest (MKT_MVMT_CM_OI_IN 7130, 504 bytes).

    Spec Table 98: up to 58 :class:`OpenInterestRecord` entries.
    """

    market_type: str = ""
    no_of_records: int = 0
    timestamp: int = 0
    records: list[OpenInterestRecord] = Field(default_factory=list)

    packet_length: ClassVar[int] = 504
    transaction_code: ClassVar[int] = 7130


class BcastEnhncdUnderlyingOiMessage(BroadcastPacket):
    """Enhanced underlying open interest (ENHNCD_MKT_MVMT_CM_OI_IN 17130,
    508 bytes).

    Spec Table 98_A: up to 39 :class:`EnhncdOpenInterestRecord` entries.
    """

    market_type: str = ""
    no_of_records: int = 0
    timestamp: int = 0
    records: list[EnhncdOpenInterestRecord] = Field(default_factory=list)

    packet_length: ClassVar[int] = 508
    transaction_code: ClassVar[int] = 17130


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: limit price protection (7220)
# ---------------------------------------------------------------------------


class LimitPriceProtectionRangeDetails(BaseModel):
    """LIMIT_PRICE_PROTECTION_RANGE_DETAILS (spec Table 102, 12 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    token_number: int = 0
    high_exec_band: int = 0
    low_exec_band: int = 0


class BcastLimitPriceProtectionRangeMessage(BroadcastPacket):
    """Limit price protection ranges (BCAST_LIMIT_PRICE_PROTECTION_RANGE 7220,
    344 bytes).

    Spec Table 100: MsgCount plus up to 25 range details.
    """

    msg_count: int = 0
    details: list[LimitPriceProtectionRangeDetails] = Field(default_factory=list)

    packet_length: ClassVar[int] = 344
    transaction_code: ClassVar[int] = 7220


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: CAS reference price (7338)
# ---------------------------------------------------------------------------


class TokenAndRefPrice(BaseModel):
    """TOKEN_AND_REF_PRICE (spec Table 103, 38 bytes).

    SEC_INFO descriptor plus the token and the reference price.
    """

    model_config = ConfigDict(validate_assignment=True)

    sec_info: SecInfo = SecInfo()
    token: int = 0
    reference_price: int = 0


class BcastCasRefPriceMessage(BroadcastPacket):
    """CAS reference price broadcast (BCAST_CAS_REF_PRICE 7338, 422 bytes).

    Spec Table 103: up to ten :class:`TokenAndRefPrice` records.
    """

    number_of_records: int = 0
    records: list[TokenAndRefPrice] = Field(default_factory=list)

    packet_length: ClassVar[int] = 422
    transaction_code: ClassVar[int] = 7338


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: security open price (6013)
# ---------------------------------------------------------------------------


class SecurityOpenMessage(MessagePacket):
    """Security open price (SECURITY_OPEN_PRICE 6013, 62 bytes).

    Spec Table 85: sent when the market opens with the security's open price.
    """

    symbol: str = ""
    series: str = ""
    token: int = 0
    opening_price: int = 0
    reserved: int = 0

    packet_length: ClassVar[int] = 62
    transaction_code: ClassVar[int] = 6013


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: index master change (7325 / 7326)
# ---------------------------------------------------------------------------


class IndexDetailsDownload(BaseModel):
    """INDEX_DETAILS (spec Table 17, 24 bytes) within MS_DOWNLOAD_INDEX."""

    model_config = ConfigDict(validate_assignment=True)

    index_name: str = ""
    token: int = 0
    last_update_date_time: int = 0
    reserved: str = ""


class BcastIndexMasterChangeMessage(MessagePacket):
    """Change in index master (BCAST_INDEX_MSTR_CHG 7325, 450 bytes).

    Spec Table 16: up to 17 :class:`IndexDetailsDownload` records.
    """

    no_of_records: int = 0
    records: list[IndexDetailsDownload] = Field(default_factory=list)

    packet_length: ClassVar[int] = 450
    transaction_code: ClassVar[int] = 7325


class BcastIndexMapDetails(BaseModel):
    """BCAST_INDEX_MAP_DETAILS (spec Table 19, 41 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    bcast_name: str = ""
    changed_name: str = ""
    delete_flag: str = ""
    last_update_date_time: int = 0


class BcastIndexMapTableMessage(MessagePacket):
    """Index map table (BCAST_INDEX_MAP_TABLE 7326, 452 bytes).

    Spec Table 18: up to ten :class:`BcastIndexMapDetails` records.
    """

    no_of_records: int = 0
    records: list[BcastIndexMapDetails] = Field(default_factory=list)

    packet_length: ClassVar[int] = 452
    transaction_code: ClassVar[int] = 7326





# ---------------------------------------------------------------------------
# Chapter 3 logon/download: system information (1600/1601)
# ---------------------------------------------------------------------------
class MarketStatus(BaseModel):
    """ST_MARKET_STATUS / ST_EX_MARKET_STATUS / ST_PL_MARKET_STATUS (8 bytes).

    Spec Tables 10/11/12: one SHORT per market type (Normal, Oddlot, Spot,
    Auction).
    """

    model_config = ConfigDict(validate_assignment=True)

    normal: int = 0
    oddlot: int = 0
    spot: int = 0
    auction: int = 0


class SystemInfoRequestMessage(MessagePacket):
    """System information request (SYSTEM_INFORMATION_IN 1600, 44 bytes)."""

    last_update_portfolio_time: int = 0

    packet_length: ClassVar[int] = 44
    transaction_code: ClassVar[int] = 1600


class SystemInfoDataMessage(MessagePacket):
    """System information response (SYSTEM_INFORMATION_OUT 1601, 106 bytes).

    Carries the three market-status structures plus trading parameters such
    as board-lot quantity, tick size, maximum GTC days and the risk-free
    interest rate (spec Table 9).
    """

    market_status: MarketStatus = MarketStatus()
    ex_market_status: MarketStatus = MarketStatus()
    pl_market_status: MarketStatus = MarketStatus()
    update_portfolio: str = ""
    market_index: int = 0
    default_settlement_normal: int = 0
    default_settlement_spot: int = 0
    default_settlement_auction: int = 0
    competitor_period: int = 0
    solicitor_period: int = 0
    warning_percent: int = 0
    volume_freeze_percent: int = 0
    snap_quote_time: int = 0
    board_lot_quantity: int = 0
    tick_size: int = 0
    maximum_gtc_days: int = 0
    disclosed_quantity_percent_allowed: int = 0
    risk_free_interest_rate: int = 0

    packet_length: ClassVar[int] = 106
    transaction_code: ClassVar[int] = 1601


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: system information out (7206)
# ---------------------------------------------------------------------------


class BroadcastSystemInfoMessage(BroadcastPacket):
    """Change in system status/parameters (BCAST_SYSTEM_INFORMATION_OUT 7206,
    106 bytes).

    Spec Chapter 9 reuses the MS_SYSTEM_INFO_DATA body (Table 9) with a
    broadcast header; sent whenever global operating parameters or market
    status changes.
    """

    market_status: MarketStatus = MarketStatus()
    ex_market_status: MarketStatus = MarketStatus()
    pl_market_status: MarketStatus = MarketStatus()
    update_portfolio: str = ""
    market_index: int = 0
    default_settlement_normal: int = 0
    default_settlement_spot: int = 0
    default_settlement_auction: int = 0
    competitor_period: int = 0
    solicitor_period: int = 0
    warning_percent: int = 0
    volume_freeze_percent: int = 0
    snap_quote_time: int = 0
    board_lot_quantity: int = 0
    tick_size: int = 0
    maximum_gtc_days: int = 0
    disclosed_quantity_percent_allowed: int = 0
    risk_free_interest_rate: int = 0

    packet_length: ClassVar[int] = 106
    transaction_code: ClassVar[int] = 7206


# ---------------------------------------------------------------------------
# Chapter 3 logon/download: exchange-defined portfolio (1775/1776)
# ---------------------------------------------------------------------------


class PortfolioData(BaseModel):
    """PORTFOLIO_DATA record within EXCH_PORTFOLIO_RESP (19 bytes).

    Spec Table 23: Portfolio name (CHAR 10), Token (LONG), LastUpdateDtTime
    (LONG), DeleteFlag (CHAR).
    """

    model_config = ConfigDict(validate_assignment=True)

    portfolio: str = ""
    token: int = 0
    last_update_dt_time: int = 0
    delete_flag: str = ""


class ExchangePortfolioRequestMessage(MessagePacket):
    """Exchange portfolio request (EXCH_PORTF_IN 1775, 44 bytes)."""

    last_update_dt_time: int = 0

    packet_length: ClassVar[int] = 44
    transaction_code: ClassVar[int] = 1775


class ExchangePortfolioResponseMessage(MessagePacket):
    """Exchange portfolio response (EXCH_PORTF_OUT 1776, 329 bytes).

    Up to 15 PORTFOLIO_DATA records (spec Table 22).
    """

    number_of_records: int = 0
    more_records: str = ""
    filler: str = ""
    records: list[PortfolioData] = Field(default_factory=list)

    packet_length: ClassVar[int] = 329
    transaction_code: ClassVar[int] = 1776


# ---------------------------------------------------------------------------
# Chapter 3 logon/download: update local database (7300/7307/7304/7308)
# ---------------------------------------------------------------------------


class UpdateLocalDatabaseMessage(MessagePacket):
    """Update local database request (UPDATE_LOCALDB_IN 7300, 82 bytes).

    Carries the last-update timestamps for security/participant/instrument/
    index downloads plus the client's latest market-status snapshot (spec
    Table 14).
    """

    last_update_security_time: int = 0
    last_update_participant_time: int = 0
    last_update_instrument_time: int = 0
    last_update_index_time: int = 0
    request_for_open_orders: str = ""
    market_status: MarketStatus = MarketStatus()
    ex_market_status: MarketStatus = MarketStatus()
    pl_market_status: MarketStatus = MarketStatus()

    packet_length: ClassVar[int] = 82
    transaction_code: ClassVar[int] = 7300


class UpdateLdbHeaderMessage(MessagePacket):
    """Update local database header (UPDATE_LOCALDB_HEADER 7307, 42 bytes)."""

    reserved: str = ""

    packet_length: ClassVar[int] = 42
    transaction_code: ClassVar[int] = 7307


class UpdateLdbDataMessage(MessagePacket):
    """Update local database data record (UPDATE_LOCALDB_DATA 7304).

    Per spec the download data is wrapped in an outer MESSAGE_HEADER (7304)
    followed by an INNER_MESSAGE_HEADER and the actual record; ``payload``
    holds the raw inner packet bytes so the codec stays faithful to the wire.
    """

    payload: bytes = b""

    transaction_code: ClassVar[int] = 7304

    def build_header(self, message_length: int | None = None) -> MESSAGE_HEADER:
        return self.header.model_copy(
            update={
                "message_length": message_length
                or (40 + len(self.payload))
            }
        )


class UpdateLdbTrailerMessage(MessagePacket):
    """Update local database trailer (UPDATE_LOCALDB_TRAILER 7308, 42 bytes)."""

    reserved: str = ""

    packet_length: ClassVar[int] = 42
    transaction_code: ClassVar[int] = 7308


# ---------------------------------------------------------------------------
# Chapter 11 direct interface: MS_GR_REQUEST (2400) / MS_GR_RESPONSE (2401)
# ---------------------------------------------------------------------------

class GrRequestMessage(MessagePacket):
    """Gateway router request (GR_REQUEST 2400, 48 bytes, spec Ch 11).

    Sent on the SSL/TLS control connection before any trading connection is
    established. The exchange answers with a gateway server address, session
    key and cryptographic material in :class:`GrResponseMessage`.
    """

    box_id: int = 0
    broker_id: str = ""
    filler: str = " "

    packet_length: ClassVar[int] = 48
    transaction_code: ClassVar[int] = 2400


class GrResponseMessage(MessagePacket):
    """Gateway router response (GR_RESPONSE 2401).

    Two wire layouts exist (spec Ch 11):

    - existing encryption, 124 bytes: ``cryptographic_iv`` (CHAR[16]).
    - new encryption, 136 bytes: an 8-byte static IV, an 8-byte dynamic IV
      (LLONG) and a 12-byte cryptographic additional key, used to drive the
      AES-256-GCM :class:`~trading_platform.gateways.nnf.protocol.encryption.AesGcmTransform`.

    The codec selects the layout from the header length, so one message class
    models both.
    """

    box_id: int = 0
    broker_id: str = ""
    filler: str = " "
    ip_address: str = ""
    port: int = 0
    session_key: str = ""
    cryptographic_key: str = ""
    cryptographic_iv: str = ""
    #: New-encryption material (136-byte layout only).
    static_cryptographic_iv: str = ""
    dynamic_cryptographic_iv: int = 0
    cryptographic_additional_key: str = ""

    packet_length: ClassVar[int] = 124
    transaction_code: ClassVar[int] = 2401

    @property
    def new_encryption(self) -> bool:
        """True when the new-encryption (136-byte) material is populated."""
        return bool(
            self.static_cryptographic_iv
            or self.dynamic_cryptographic_iv
            or self.cryptographic_additional_key
        )


class SecureBoxRegistrationRequestMessage(MessagePacket):
    """Secure box registration request (23008, 42 bytes, spec Ch 11)."""

    box_id: int = 0

    packet_length: ClassVar[int] = 42
    transaction_code: ClassVar[int] = 23008


class SecureBoxRegistrationResponseMessage(MessagePacket):
    """Secure box registration response (23009, 40 bytes, spec Ch 11)."""

    packet_length: ClassVar[int] = 40
    transaction_code: ClassVar[int] = 23009


class BoxSignOnRequestMessage(MessagePacket):
    """Box sign-on request (23000, 60 bytes, spec Ch 11).

    Authenticates the box using the session key returned in the GR response.
    """

    box_id: int = 0
    broker_id: str = ""
    reserved: str = ""
    session_key: str = ""

    packet_length: ClassVar[int] = 60
    transaction_code: ClassVar[int] = 23000


class BoxSignOnResponseMessage(MessagePacket):
    """Box sign-on response (23001, 52 bytes, spec Ch 11)."""

    box_id: int = 0
    reserved: str = ""

    packet_length: ClassVar[int] = 52
    transaction_code: ClassVar[int] = 23001


class BoxSignOffMessage(MessagePacket):
    """Box sign-off (20322, 42 bytes, spec Ch 11).

    Sent by the exchange when a connection is terminated (also used by the
    member to terminate a box connection cleanly).
    """

    box_id: int = 0

    packet_length: ClassVar[int] = 42
    transaction_code: ClassVar[int] = 20322


# ---------------------------------------------------------------------------
# Chapter 5/6: spread order entry (MS_SPD_OE_REQUEST, Tables 32/33, 480 bytes)
# ---------------------------------------------------------------------------


class SpdLegInfo(BaseModel):
    """Spread leg order details (MS_SPD_LEG_INFO, Table 33, 80 bytes).

    Used for spread leg 2 and leg 3 of :class:`SpdOrderEntryMessage`. The
    CONTRACT_DESC (Table 27) is inlined as the four contract sub-fields plus
    token; bit-flag structures are left reserved.
    """

    model_config = ConfigDict(validate_assignment=True)

    token: int = 0
    instrument_name: str = ""
    symbol: str = ""
    expiry_date: int = 0
    strike_price: int = 0
    option_type: str = ""
    ca_level: int = 0
    op_broker_id: str = ""
    order_type: int = 0
    buy_sell_indicator: int = 0
    disclosed_volume: int = 0
    disclosed_volume_remaining: int = 0
    total_volume_remaining: int = 0
    volume: int = 0
    volume_filled_today: int = 0
    price: int = 0
    trigger_price: int = 0
    minimum_fill: int = 0
    open_close: str = ""

    packet_length: ClassVar[int] = 80


class SpdOrderEntryMessage(OrderEntryMessage):
    """Spread order entry/mod/cancel/confirmation (SPD family, 480 bytes).

    Uses the full MS_SPD_OE_REQUEST layout (spec Tables 32/33): a primary leg
    at offsets 40-319 (sharing the MS_OE_REQUEST field names), the price
    differential (PriceDiff LONG @316) and legs 2/3 (MS_SPD_LEG_INFO, 80 bytes
    each at 320 and 400). Serves transcodes 2100/2102/2104/2106/2118/2124-
    2136 etc., which all share this layout.
    """

    start_alpha: str = ""
    end_alpha: str = ""
    price_diff: int = 0
    leg2: SpdLegInfo = SpdLegInfo()
    leg3: SpdLegInfo = SpdLegInfo()

    packet_length: ClassVar[int] = 480
    transaction_code: ClassVar[int] = 2100


# ---------------------------------------------------------------------------
# Chapter 9 broadcast: spread market-by-price (MS_SPD_MKT_INFO 7211/17211)
# ---------------------------------------------------------------------------


class SpdMbpLevel(BaseModel):
    """One spread MBP level (MbpBuys/MbpSells, Table 95, 10 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    no_orders: int = 0
    volume: int = 0
    price: int = 0

    packet_length: ClassVar[int] = 10


class EnhancedSpdMbpLevel(BaseModel):
    """One enhanced spread MBP level (Table 95_A, 14 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    no_orders: int = 0
    volume: int = 0
    price: int = 0

    packet_length: ClassVar[int] = 14


class SpdTotalOrderVolume(BaseModel):
    """Total order volume buy/sell (Table 97, 16 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    buy: float = 0.0
    sell: float = 0.0

    packet_length: ClassVar[int] = 16


class SpreadMbpMessage(BroadcastPacket):
    """Spread market-by-price delta (BCAST_SPD_MBP_DELTA 7211, 204 bytes).

    Carries the two spread legs and five best buy/sell levels (Table 94).
    """

    token1: int = 0
    token2: int = 0
    mbp_buy: int = 0
    mbp_sell: int = 0
    last_active_time: int = 0
    traded_volume: int = 0
    total_traded_value: float = 0.0
    mbp_buys: list[SpdMbpLevel] = []
    mbp_sells: list[SpdMbpLevel] = []
    total_order_volume: SpdTotalOrderVolume = SpdTotalOrderVolume()
    open_price_difference: int = 0
    day_high_price_difference: int = 0
    day_low_price_difference: int = 0
    last_traded_price_difference: int = 0
    last_update_time: int = 0

    packet_length: ClassVar[int] = 204


class EnhancedSpreadMbpMessage(BroadcastPacket):
    """Enhanced spread market-by-price delta (BCAST_ENHNCD_SPD_MBP_DELTA 17211, 248 bytes).

    Co-existence variant with larger volume/value fields (Table 94_A).
    """

    token1: int = 0
    token2: int = 0
    mbp_buy: int = 0
    mbp_sell: int = 0
    last_active_time: int = 0
    traded_volume: int = 0
    total_traded_value: float = 0.0
    mbp_buys: list[EnhancedSpdMbpLevel] = []
    mbp_sells: list[EnhancedSpdMbpLevel] = []
    total_order_volume: SpdTotalOrderVolume = SpdTotalOrderVolume()
    open_price_difference: int = 0
    day_high_price_difference: int = 0
    day_low_price_difference: int = 0
    last_traded_price_difference: int = 0
    last_update_time: int = 0

    packet_length: ClassVar[int] = 248


# ---------------------------------------------------------------------------
# Chapter 13 CM-BM: limits, reset, unlock (spec Tables 110-123)
# ---------------------------------------------------------------------------


class BranchLimits(BaseModel):
    """Branch buy/sell value limits (BRANCH_LIMITS, Table 111, 32 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    branch_buy_value_limit: float = 0.0
    branch_sell_value_limit: float = 0.0
    reserved: str = " " * 16

    packet_length: ClassVar[int] = 32


class BranchOrderValueLimitUpdateMessage(MessagePacket):
    """Branch order value limit update req/resp (5716/5717, 136 bytes).

    BRANCH_LIMITS[0] is for Futures and BRANCH_LIMITS[1] for Options (spec
    Chapter 13, Branch Order Value Limit).
    """

    broker_id: str = " " * 5
    reserved: str = " " * 25
    branch_id: int = 0
    branch_limits: list[BranchLimits] = []

    packet_length: ClassVar[int] = 136


class UserLimits(BaseModel):
    """User buy/sell value limits (USER_LIMITS, Table 113, 64 bytes)."""

    model_config = ConfigDict(validate_assignment=True)

    reserved: str = " " * 32
    user_order_buy_value_limit: float = 0.0
    user_order_sell_value_limit: float = 0.0
    reserved2: str = " " * 16

    packet_length: ClassVar[int] = 64


class UserOrderValueLimitUpdateMessage(MessagePacket):
    """User order value limit update req/resp (5730/5731, 208 bytes).

    USER_LIMITS[0] is for Futures and USER_LIMITS[1] for Options (spec
    Chapter 13, User Order Value Limit).
    """

    broker_id: str = " " * 5
    reserved: str = " " * 1
    branch_id: int = 0
    reserved2: str = " " * 26
    user_id: int = 0
    reserved3: str = " " * 2
    user_limits: list[UserLimits] = []

    packet_length: ClassVar[int] = 208


class NormalOrderLimitUpdateMessage(MessagePacket):
    """Normal/spread order limit update req/resp (5732/5733/5771/5772, 66 bytes).

    The spread order limit update (5771/5772) reuses this exact layout (spec
    Chapter 13, Order Limit / Spread Order Limit).
    """

    broker_id: str = " " * 5
    reserved: str = " " * 1
    user_id: int = 0
    order_qty_limit: float = 0.0
    order_val_limit: float = 0.0

    packet_length: ClassVar[int] = 66


class ResetUserPasswordMessage(MessagePacket):
    """Reset user password req/resp (5740/5741, 58 bytes)."""

    user_id: int = 0
    reserved: str = " " * 14

    packet_length: ClassVar[int] = 58


class ColUserStatusChangeRequest(MessagePacket):
    """Cancel-on-logout status change request (COL_USER_STATUS_CHANGE_IN 5744, 52 bytes)."""

    user_id: int = 0
    col_user_bit: str = "0"
    reserved: str = " " * 7

    packet_length: ClassVar[int] = 52


class ColUserStatusChangeResponse(MessagePacket):
    """Cancel-on-logout status change response (5745, 46 bytes)."""

    user_id: int = 0
    col_user_bit: str = "0"
    reserved: str = " " * 1

    packet_length: ClassVar[int] = 46


class UserTrdModCxlStatusChangeRequest(MessagePacket):
    """Trade mod/cxl status change request (USER_TRD_MOD/CXL_STATUS_CHG_IN 5738, 52 bytes)."""

    user_id: int = 0
    trd_mod_cxl_bit: str = "Y"
    reserved: str = " " * 7

    packet_length: ClassVar[int] = 52


class UserTrdModCxlStatusChangeResponse(MessagePacket):
    """Trade mod/cxl status change response (USER_TRD_MOD/CXL_STATUS_CHG_OUT 5739, 46 bytes)."""

    user_id: int = 0
    trd_mod_cxl_bit: str = "Y"
    reserved: str = " " * 1

    packet_length: ClassVar[int] = 46


class UserAddrUnlockRequest(MessagePacket):
    """User address unlock request (USER_ADDR_UNLOCK_IN 5427, 114 bytes)."""

    user_id: int = 0
    reserved: str = " " * 70

    packet_length: ClassVar[int] = 114


class UserAddrUnlockConfirmMessage(MessagePacket):
    """User unlock confirm/approve/reject (5428/5483/5484, 80 bytes).

    All three responses share the USER_ADDR_UNLOCK_CONFIRM_FO layout
    (Table 122/123).
    """

    user_id: int = 0
    reserved: str = " " * 36

    packet_length: ClassVar[int] = 80


# ---------------------------------------------------------------------------
# Supported transcode map (subset modelled in this phase).
# ---------------------------------------------------------------------------

SUPPORTED_TRANSCODES: dict[int, type[BaseModel]] = {
    # Interactive session
    2300: SignOnMessage,
    2301: SignOnMessage,
    # Chapter 13 CM-BM: reset userid uses the MS_SIGNON layout (278 bytes).
    5584: SignOnMessage,
    5585: SignOnMessage,
    2302: ErrorResponseMessage,
    2320: SignOffMessage,
    2321: SignOffOutMessage,
    2322: InvalidMessageLengthResponseMessage,
    23506: HeartbeatMessage,
    # Order entry / response family (all share MS_OE_REQUEST)
    2000: OrderEntryMessage,
    2012: PriceConfirmationMessage,
    2040: OrderModificationMessage,
    2042: OrderModificationRejectMessage,
    2070: OrderCancellationMessage,
    2072: OrderCancellationRejectMessage,
    2073: OrderConfirmationMessage,
    2074: OrderModificationConfirmationMessage,
    2075: OrderCancellationConfirmationMessage,
    2231: OrderErrorMessage,
    # Price modification
    2013: PriceModificationMessage,
    20406: PriceModificationMessage,
    # Trade / execution family (all share MS_TRADE_CONFIRM)
    2212: OnStopNotificationMessage,
    2222: TradeConfirmationMessage,
    2282: TradeCancellationConfirmationMessage,
    2286: TradeCancellationRejectMessage,
    2287: TradeModificationConfirmationMessage,
    2288: TradeModificationRejectMessage,
    # Chapter 14 give-up approve/reject confirmations (GIVEUP_RESPONSE)
    4506: GiveUpApproveConfirmationMessage,
    4507: GiveUpRejectConfirmationMessage,
    # Trade modification / cancellation (MS_TRADE_INQ_DATA)
    2223: TradeErrorResponseMessage,
    5440: TradeCancellationRequestMessage,
    5441: TradeCancellationOutMessage,
    5445: TradeInquiryMessage,
     # Chapter 4 batch cancel and kill switch (both MS_OE_REQUEST layout)
     9002: BatchOrderCancelMessage,
     2062: KillSwitchMessage,
     # Chapter 5/6 spread order family (all MS_SPD_OE_REQUEST 480 bytes)
     2100: SpdOrderEntryMessage,
     2102: SpdOrderEntryMessage,
     2104: SpdOrderEntryMessage,
     2106: SpdOrderEntryMessage,
     2118: SpdOrderEntryMessage,
     2124: SpdOrderEntryMessage,
     2125: SpdOrderEntryMessage,
     2126: SpdOrderEntryMessage,
     2127: SpdOrderEntryMessage,
     2130: SpdOrderEntryMessage,
     2131: SpdOrderEntryMessage,
     2132: SpdOrderEntryMessage,
     2133: SpdOrderEntryMessage,
     2136: SpdOrderEntryMessage,
     2155: SpdOrderEntryMessage,
     2156: SpdOrderEntryMessage,
     20408: SpdOrderEntryMessage,
     20410: SpdOrderEntryMessage,
     20412: SpdOrderEntryMessage,
     20414: SpdOrderEntryMessage,
     20416: SpdOrderEntryMessage,
     # Message download
    7000: MessageDownloadRequest,
    7011: DownloadHeaderMessage,
    7021: DownloadDataMessage,
    7031: DownloadTrailerMessage,
     # Broadcast market data
     7200: BcastMboMbpMessage,
     7202: BcastTickerMessage,
     7208: BcastOnlyMbpMessage,
     # Chapter 9 broadcast: market watch (round robin)
     7201: BcastMarketWatchMessage,
     17201: BcastEnhncdMarketWatchMessage,
     # Chapter 9 broadcast: security open price
     6013: SecurityOpenMessage,
     # Chapter 9 broadcast: multiple / industry index
     7207: BcastIndicesMessage,
     7203: BcastIndustryIndicesMessage,
     # Chapter 9 broadcast: global indices and contracts (MESSAGE_HEADER)
     7732: GlobalIndicesMessage,
     7733: GlobalContractsMessage,
     # Chapter 9 broadcast: underlying open interest
     7130: BcastUnderlyingOiMessage,
     17130: BcastEnhncdUnderlyingOiMessage,
     # Chapter 9 broadcast: limit price protection range / CAS reference price
     7220: BcastLimitPriceProtectionRangeMessage,
     7338: BcastCasRefPriceMessage,
     # Chapter 9 broadcast: system information out
     7206: BroadcastSystemInfoMessage,
     # Chapter 9 broadcast master data / status
     7305: SecurityMasterUpdateMessage,
     7309: SpreadCombinationMasterUpdateMessage,
     7324: InstrumentMasterUpdateMessage,
     7306: ParticipantMasterUpdateMessage,
     7320: SecurityStatusUpdateMessage,
     7210: SecurityStatusUpdateMessage,
     9010: BroadcastTurnoverExceededMessage,
     9011: BroadcastTurnoverExceededMessage,
     6511: BroadcastVctMessage,
     6521: BroadcastVctMessage,
     6531: BroadcastVctMessage,
     6571: BroadcastVctMessage,
     6501: GeneralMessageBroadcastMessage,
     5294: BroadcastContMessage,
     5295: TraderInteractiveMessage,
      # Chapter 9 broadcast: spread market-by-price
     7211: SpreadMbpMessage,
     17211: EnhancedSpreadMbpMessage,
     # Chapter 9 broadcast: index master change / index map table
     7325: BcastIndexMasterChangeMessage,
     7326: BcastIndexMapTableMessage,
     # Chapter 11 direct interface login sequence
     2400: GrRequestMessage,
     2401: GrResponseMessage,
     23008: SecureBoxRegistrationRequestMessage,
     23009: SecureBoxRegistrationResponseMessage,
     23000: BoxSignOnRequestMessage,
     23001: BoxSignOnResponseMessage,
     20322: BoxSignOffMessage,
     # Chapter 3 logon/download: system info and portfolio
     1600: SystemInfoRequestMessage,
     1601: SystemInfoDataMessage,
     1775: ExchangePortfolioRequestMessage,
     1776: ExchangePortfolioResponseMessage,
     # Chapter 3 logon/download: update local database
     7300: UpdateLocalDatabaseMessage,
     7307: UpdateLdbHeaderMessage,
     7304: UpdateLdbDataMessage,
     7308: UpdateLdbTrailerMessage,
     # Chapter 13 CM-BM: limits, reset, unlock
     5716: BranchOrderValueLimitUpdateMessage,
     5717: BranchOrderValueLimitUpdateMessage,
     5730: UserOrderValueLimitUpdateMessage,
     5731: UserOrderValueLimitUpdateMessage,
     5732: NormalOrderLimitUpdateMessage,
     5733: NormalOrderLimitUpdateMessage,
     5771: NormalOrderLimitUpdateMessage,
     5772: NormalOrderLimitUpdateMessage,
     5740: ResetUserPasswordMessage,
     5741: ResetUserPasswordMessage,
     5744: ColUserStatusChangeRequest,
     5745: ColUserStatusChangeResponse,
     5738: UserTrdModCxlStatusChangeRequest,
     5739: UserTrdModCxlStatusChangeResponse,
     5427: UserAddrUnlockRequest,
     5428: UserAddrUnlockConfirmMessage,
     5483: UserAddrUnlockConfirmMessage,
     5484: UserAddrUnlockConfirmMessage,
      # Chapter 8 bhavcopy report family
      1833: ReportHeaderMessage,
      11833: EnhncdReportMarketStatsMessage,
      1836: MktIndexReportMessage,
      1837: IndustryIndexReportMessage,
      1838: SectorIndexReportMessage,
      1862: SpdReportHeaderMessage,
}


#: Trimmed (pack(2)) transcodes. These packets omit the 40-byte MESSAGE_HEADER
#: and begin directly with a two-byte TransactionCode, so they are dispatched
#: through :func:`~.codec.NNFCodec.decode_trimmed`, not the header-based
#: :meth:`~.codec.NNFCodec.decode`.
TRIMMED_TRANSCODES: dict[int, type[TrimmedMessage]] = {
    TRIMMED_BOARD_LOT_IN_TR: TrimmedOrderEntryMessage,
    TRIMMED_BOARD_LOT_ACK_IN_TR: TrimmedOrderEntryMessage,
    TRIMMED_ORDER_MOD_IN_TR: TrimmedModCxlMessage,
    TRIMMED_ORDER_CANCEL_IN_TR: TrimmedModCxlMessage,
    TRIMMED_ORDER_QUICK_CANCEL_IN_TR: TrimmedModCxlMessage,
    TRIMMED_ORDER_MOD_ACK_IN_TR: TrimmedModCxlMessage,
    TRIMMED_ORDER_CANCEL_ACK_IN_TR: TrimmedModCxlMessage,
    TRIMMED_ORDER_CONFIRMATION_TR: TrimmedOrderResponseMessage,
    TRIMMED_ORDER_MOD_CONFIRMATION_TR: TrimmedOrderResponseMessage,
    TRIMMED_ORDER_CXL_CONFIRMATION_TR: TrimmedOrderResponseMessage,
    TRIMMED_TRADE_CONFIRMATION_TR: TrimmedTradeConfirmationMessage,
    QUICK_ACK_OE_RESP_TR: QuickAckResponseMessage,
    QUICK_ACK_OM_RESP_TR: QuickAckResponseMessage,
    QUICK_ACK_OC_RESP_TR: QuickAckResponseMessage,
    QUICK_ACK_PM_RESP_TR: QuickAckResponseMessage,
    QUICK_ACK_SP_RESP_TR: QuickAckResponseMessage,
    QUICK_ACK_TWOL_RESP_TR: QuickAckResponseMessage,
    QUICK_ACK_THRL_RESP_TR: QuickAckResponseMessage,
    QUICK_ACK_SP_CANCEL_RESP_TR: QuickAckResponseMessage,
    QUICK_ACK_SP_MOD_RESP_TR: QuickAckResponseMessage,
}
