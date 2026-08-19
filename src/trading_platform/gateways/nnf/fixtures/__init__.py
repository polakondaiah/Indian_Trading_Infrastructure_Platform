"""Spec-derived synthetic NNF fixtures.

These fixtures are SYNTHETIC, derived from the field tables in the NSE NNF
v9.49 specification. They are NOT recorded NSE traffic. They are used to test
the codec, session and adapter offline.
"""

from __future__ import annotations

from trading_platform.gateways.nnf.protocol.codec import encode
from trading_platform.gateways.nnf.protocol.framing import build_direct_frame
from trading_platform.gateways.nnf.protocol.messages import (
    BCAST_HEADER,
    MESSAGE_HEADER,
    QUICK_ACK_OE_RESP_TR,
    TRADE_CANCEL_IN,
    TRADE_MOD_IN,
    TRIMMED_BOARD_LOT_IN_TR,
    TRIMMED_ORDER_CANCEL_IN_TR,
    TRIMMED_ORDER_CONFIRMATION_TR,
    TRIMMED_ORDER_MOD_IN_TR,
    TRIMMED_TRADE_CONFIRMATION_TR,
    BatchOrderCancelMessage,
    BcastCasRefPriceMessage,
    BcastEnhncdMarketWatchMessage,
    BcastEnhncdUnderlyingOiMessage,
    BcastIndexMapDetails,
    BcastIndexMapTableMessage,
    BcastIndexMasterChangeMessage,
    BcastIndicesMessage,
    BcastIndustryIndicesMessage,
    BcastLimitPriceProtectionRangeMessage,
    BcastMarketWatchMessage,
    BcastMboMbpMessage,
    BcastOnlyMbpMessage,
    BcastTickerMessage,
    BcastUnderlyingOiMessage,
    BoxSignOffMessage,
    BoxSignOnRequestMessage,
    BoxSignOnResponseMessage,
    BranchLimits,
    BranchOrderValueLimitUpdateMessage,
    BroadcastContMessage,
    BroadcastSystemInfoMessage,
    BroadcastTurnoverExceededMessage,
    BroadcastVctMessage,
    ColUserStatusChangeRequest,
    ContractDescription,
    ContractDetails,
    DownloadDataMessage,
    EnhncdMarketWatchRecord,
    EnhncdMktStatsData,
    EnhncdMktWiseInfo,
    EnhncdOpenInterestRecord,
    EnhncdReportMarketStatsMessage,
    ErrorResponseMessage,
    ExchangePortfolioRequestMessage,
    ExchangePortfolioResponseMessage,
    GeneralMessageBroadcastMessage,
    GiveUpApproveConfirmationMessage,
    GlobalContractsMessage,
    GlobalIndexDetails,
    GlobalIndicesMessage,
    GrRequestMessage,
    GrResponseMessage,
    HeartbeatMessage,
    IndexDetailsDownload,
    IndustryIndexData,
    IndustryIndexReportMessage,
    IndustryIndices,
    InstrumentMasterUpdateMessage,
    KillSwitchMessage,
    LimitPriceProtectionRangeDetails,
    MarketStatus,
    MarketWatchRecord,
    MboInfo,
    MbpInfo,
    MbpInformation,
    MessageDownloadRequest,
    MktIndexReportMessage,
    MktStatsData,
    MktWiseInfo,
    MsIndices,
    NormalOrderLimitUpdateMessage,
    OnlyMbpData,
    OpenInterestRecord,
    OrderCancellationMessage,
    OrderConfirmationMessage,
    OrderEntryMessage,
    OrderErrorMessage,
    OrderModificationMessage,
    ParticipantMasterUpdateMessage,
    PortfolioData,
    PriceModificationMessage,
    QuickAckResponseMessage,
    ReportHeaderMessage,
    ReportMarketStatsMessage,
    ReportTrailerMessage,
    ResetUserPasswordMessage,
    SecInfo,
    SectorIndexData,
    SectorIndexReportMessage,
    SecureBoxRegistrationRequestMessage,
    SecureBoxRegistrationResponseMessage,
    SecurityMasterUpdateMessage,
    SecurityOpenMessage,
    SecurityStatusUpdateMessage,
    SignOffMessage,
    SignOnMessage,
    SpdLegInfo,
    SpdMbpLevel,
    SpdOrderEntryMessage,
    SpdReportHeaderMessage,
    SpdReportMarketStatsMessage,
    SpdReportTrailerMessage,
    SpdStatsData,
    SpdTotalOrderVolume,
    SpreadCombinationMasterUpdateMessage,
    SpreadMbpMessage,
    SystemInfoDataMessage,
    SystemInfoRequestMessage,
    TickerIndexInfo,
    TokenAndEligibility,
    TokenAndRefPrice,
    TradeConfirmationMessage,
    TradeInquiryMessage,
    TraderInteractiveMessage,
    TrimmedModCxlMessage,
    TrimmedOrderEntryMessage,
    TrimmedOrderResponseMessage,
    TrimmedTradeConfirmationMessage,
    UpdateLdbDataMessage,
    UpdateLdbHeaderMessage,
    UpdateLdbTrailerMessage,
    UpdateLocalDatabaseMessage,
    UserAddrUnlockRequest,
    UserLimits,
    UserOrderValueLimitUpdateMessage,
    UserTrdModCxlStatusChangeRequest,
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


def build_give_up_approve_confirmation() -> GiveUpApproveConfirmationMessage:
    """A synthetic give-up approval confirmation (4506, 122 bytes).

    A Clearing Member approves a 75-lot participant fill: NIFTY futures
    bought at 120.00 INR with ``giveup_flag`` ``'A'``.
    """
    return GiveUpApproveConfirmationMessage(
        header=MESSAGE_HEADER(
            transaction_code=4506,
            alpha_char="NI",
            message_length=122,
        ),
        reason_code=0,
        order_number=1,
        fill_number=1,
        instrument_name="B",
        symbol="NIFTY",
        expiry_date=19900,
        strike_price=-1,
        option_type="XX",
        fill_volume=75,
        fill_price=12000,
        broker_id="BR001",
        buy_sell=1,  # BUY
        book_type=1,
        last_modified_date_time=1462406400,
        initiated_by_control="N",
        open_close="O",
        participant="CM001",
        giveup_flag="A",
        deleted="N",
    )


def build_download_data_record(payload: bytes | None = None) -> DownloadDataMessage:
    """A synthetic MESSAGE_RECORD (7021) wrapping ``payload``.

    The payload defaults to the canonical ``order_confirmation`` fixture so the
    record nests a plausible inner packet (spec: outer 7021 header + inner
    packet).
    """
    inner = payload if payload is not None else encode(build_order_confirmation())
    return DownloadDataMessage(
        header=MESSAGE_HEADER(
            transaction_code=7021,
            message_length=40 + len(inner),
        ),
        payload=inner,
    )


def build_direct_frame_fixture(sequence: int = 3) -> bytes:
    """A synthetic direct-interface frame wrapping the order confirmation."""
    return build_direct_frame(encode(build_order_confirmation()), sequence)


def build_gr_request() -> GrRequestMessage:
    """A synthetic gateway router request per MS_GR_REQUEST (2400, 48 bytes)."""
    return GrRequestMessage(
        header=MESSAGE_HEADER(
            transaction_code=2400,
            message_length=48,
        ),
        box_id=100,
        broker_id="BR001",
    )


def build_gr_response() -> GrResponseMessage:
    """A synthetic gateway router response per MS_GR_RESPONSE (2401, 124 bytes)."""
    return GrResponseMessage(
        header=MESSAGE_HEADER(
            transaction_code=2401,
            message_length=124,
        ),
        box_id=100,
        broker_id="BR001",
        ip_address="127.0.0.1",
        port=15000,
        session_key="SESSKEY1",
        cryptographic_key="0123456789ABCDEF" * 2,
        cryptographic_iv="0123456789ABCDEF",
    )


def build_gr_response_new_encryption() -> GrResponseMessage:
    """A gateway router response with the new-encryption layout (2401, 136 bytes).

    Carries the AES-256-GCM material (static/dynamic IV + additional key) the
    member application uses to initialise the Chapter 10 transform.
    """
    return GrResponseMessage(
        header=MESSAGE_HEADER(
            transaction_code=2401,
            message_length=136,
        ),
        box_id=100,
        broker_id="BR001",
        ip_address="127.0.0.1",
        port=15000,
        session_key="SESSKEY1",
        cryptographic_key="0123456789ABCDEF" * 2,
        static_cryptographic_iv="STATIC12",
        dynamic_cryptographic_iv=100,
        cryptographic_additional_key="AADDATA12XYZ",
    )


def build_secure_box_registration_request() -> SecureBoxRegistrationRequestMessage:
    """A synthetic secure box registration per MS_SECURE_BOX_REGISTRATION (23008)."""
    return SecureBoxRegistrationRequestMessage(
        header=MESSAGE_HEADER(
            transaction_code=23008,
            message_length=42,
        ),
        box_id=100,
    )


def build_secure_box_registration_response() -> SecureBoxRegistrationResponseMessage:
    """A synthetic secure box registration response (23009, 40 bytes)."""
    return SecureBoxRegistrationResponseMessage(
        header=MESSAGE_HEADER(
            transaction_code=23009,
            message_length=40,
        ),
    )


def build_box_sign_on_request() -> BoxSignOnRequestMessage:
    """A synthetic box sign-on request per MS_BOX_SIGN_ON_REQUEST_IN (23000, 60 bytes)."""
    return BoxSignOnRequestMessage(
        header=MESSAGE_HEADER(
            transaction_code=23000,
            message_length=60,
        ),
        box_id=100,
        broker_id="BR001",
        session_key="SESSKEY1",
    )


def build_box_sign_on_response() -> BoxSignOnResponseMessage:
    """A synthetic box sign-on response per MS_BOX_SIGN_ON_REQUEST_OUT (23001, 52 bytes)."""
    return BoxSignOnResponseMessage(
        header=MESSAGE_HEADER(
            transaction_code=23001,
            message_length=52,
        ),
        box_id=100,
    )


def build_box_sign_off() -> BoxSignOffMessage:
    """A synthetic box sign-off per MS_BOX_SIGN_OFF (20322, 42 bytes)."""
    return BoxSignOffMessage(
        header=MESSAGE_HEADER(
            transaction_code=20322,
            message_length=42,
        ),
        box_id=100,
    )


def build_system_info_request() -> SystemInfoRequestMessage:
    """A synthetic system information request (1600, 44 bytes)."""
    return SystemInfoRequestMessage(
        header=MESSAGE_HEADER(
            transaction_code=1600,
            message_length=44,
        ),
        last_update_portfolio_time=0,
    )


def build_system_info_data() -> SystemInfoDataMessage:
    """A synthetic system information response (1601, 106 bytes)."""
    return SystemInfoDataMessage(
        header=MESSAGE_HEADER(
            transaction_code=1601,
            message_length=106,
        ),
        market_status=MarketStatus(normal=1, oddlot=1, spot=1, auction=1),
        ex_market_status=MarketStatus(normal=1, oddlot=1, spot=1, auction=1),
        pl_market_status=MarketStatus(normal=1, oddlot=1, spot=1, auction=1),
        update_portfolio="Y",
        market_index=0,
        default_settlement_normal=1,
        default_settlement_spot=1,
        default_settlement_auction=1,
        competitor_period=0,
        solicitor_period=0,
        warning_percent=10,
        volume_freeze_percent=20,
        snap_quote_time=30,
        board_lot_quantity=75,
        tick_size=5,
        maximum_gtc_days=5,
        disclosed_quantity_percent_allowed=20,
        risk_free_interest_rate=4,
    )


def build_exchange_portfolio_request() -> ExchangePortfolioRequestMessage:
    """A synthetic exchange portfolio request (1775, 44 bytes)."""
    return ExchangePortfolioRequestMessage(
        header=MESSAGE_HEADER(
            transaction_code=1775,
            message_length=44,
        ),
        last_update_dt_time=0,
    )


def build_exchange_portfolio_response() -> ExchangePortfolioResponseMessage:
    """A synthetic exchange portfolio response (1776, 329 bytes)."""
    return ExchangePortfolioResponseMessage(
        header=MESSAGE_HEADER(
            transaction_code=1776,
            message_length=329,
        ),
        number_of_records=2,
        more_records="N",
        filler="",
        records=[
            PortfolioData(
                portfolio="DEF_PORT",
                token=1001,
                last_update_dt_time=0,
                delete_flag="N",
            ),
            PortfolioData(
                portfolio="CUSTOM",
                token=2002,
                last_update_dt_time=0,
                delete_flag="N",
            ),
        ],
    )


def build_update_local_database() -> UpdateLocalDatabaseMessage:
    """A synthetic update local database request (7300, 82 bytes)."""
    return UpdateLocalDatabaseMessage(
        header=MESSAGE_HEADER(
            transaction_code=7300,
            message_length=82,
        ),
        last_update_security_time=0,
        last_update_participant_time=0,
        last_update_instrument_time=0,
        last_update_index_time=0,
        request_for_open_orders="N",
        market_status=MarketStatus(normal=1, oddlot=1, spot=1, auction=1),
        ex_market_status=MarketStatus(normal=1, oddlot=1, spot=1, auction=1),
        pl_market_status=MarketStatus(normal=1, oddlot=1, spot=1, auction=1),
    )


def build_update_ldb_header() -> UpdateLdbHeaderMessage:
    """A synthetic update local database header (7307, 42 bytes)."""
    return UpdateLdbHeaderMessage(
        header=MESSAGE_HEADER(
            transaction_code=7307,
            message_length=42,
        ),
        reserved="",
    )


def build_update_ldb_data_record(
    payload: bytes | None = None,
) -> UpdateLdbDataMessage:
    """A synthetic update local database data record (7304)."""
    inner = payload if payload is not None else encode(build_order_confirmation())
    return UpdateLdbDataMessage(
        header=MESSAGE_HEADER(
            transaction_code=7304,
            message_length=40 + len(inner),
        ),
        payload=inner,
    )


def build_update_ldb_trailer() -> UpdateLdbTrailerMessage:
    """A synthetic update local database trailer (7308, 42 bytes)."""
    return UpdateLdbTrailerMessage(
        header=MESSAGE_HEADER(
            transaction_code=7308,
            message_length=42,
        ),
        reserved="",
    )


def build_batch_order_cancel() -> BatchOrderCancelMessage:
    """A synthetic batch order cancellation (9002, MS_OE_REQUEST layout)."""
    return BatchOrderCancelMessage(
        header=MESSAGE_HEADER(
            transaction_code=9002,
            message_length=316,
        ),
        trader_id=7,
        token_no=-1,
    )


def build_kill_switch() -> KillSwitchMessage:
    """A synthetic kill switch request (2062, MS_OE_REQUEST layout)."""
    return KillSwitchMessage(
        header=MESSAGE_HEADER(
            transaction_code=2062,
            message_length=316,
        ),
        trader_id=0,
        token_no=-1,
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
    "download_data_record": encode(build_download_data_record()),
    "direct_frame": build_direct_frame_fixture(),
    "trade_confirmation": encode(build_trade_confirmation()),
    "give_up_approve_confirmation": encode(build_give_up_approve_confirmation()),
    "gr_request": encode(build_gr_request()),
    "gr_response": encode(build_gr_response()),
    "gr_response_new_encryption": encode(build_gr_response_new_encryption()),
    "secure_box_registration_request": encode(build_secure_box_registration_request()),
    "secure_box_registration_response": encode(build_secure_box_registration_response()),
    "box_sign_on_request": encode(build_box_sign_on_request()),
    "box_sign_on_response": encode(build_box_sign_on_response()),
    "box_sign_off": encode(build_box_sign_off()),
    "system_info_request": encode(build_system_info_request()),
    "system_info_data": encode(build_system_info_data()),
    "exchange_portfolio_request": encode(build_exchange_portfolio_request()),
    "exchange_portfolio_response": encode(build_exchange_portfolio_response()),
    "update_local_database": encode(build_update_local_database()),
    "update_ldb_header": encode(build_update_ldb_header()),
    "update_ldb_data_record": encode(build_update_ldb_data_record()),
    "update_ldb_trailer": encode(build_update_ldb_trailer()),
    "batch_order_cancel": encode(build_batch_order_cancel()),
    "kill_switch": encode(build_kill_switch()),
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


def build_security_master_update() -> SecurityMasterUpdateMessage:
    """A synthetic change in security master (7305, 298 bytes)."""
    return SecurityMasterUpdateMessage(
        header=BCAST_HEADER(transaction_code=7305, message_length=298, bc_seq_no=4),
        token=123456,
        sec_info=SecInfo(
            instrument_name="OPTIDX",
            symbol="NIFTY",
            series="FX",
            expiry_date=0,
            strike_price=12000,
            option_type="CE",
            ca_level=0,
        ),
        permitted_to_trade=1,
        issued_capital=100000,
        warning_quantity=1000,
        freeze_quantity=2000,
        credit_rating="AAA",
        issue_rate=8,
        issue_start_date=0,
        interest_payment_date=0,
        issue_maturity_date=0,
        margin_percentage=10,
        minimum_lot_quantity=25,
        board_lot_quantity=75,
        tick_size=5,
        name="NIFTY 12000 CE",
        listing_date=0,
        expiry_date=0,
        low_price_range=10000,
        high_price_range=14000,
        local_update_date_time=0,
        delete_flag="N",
        base_price=12000,
    )


def build_spread_combination_master_update() -> SpreadCombinationMasterUpdateMessage:
    """A synthetic spread combination master update (7309, 132 bytes)."""
    return SpreadCombinationMasterUpdateMessage(
        header=BCAST_HEADER(transaction_code=7309, message_length=132, bc_seq_no=5),
        token1=123456,
        token2=223456,
        sec_info1=SecInfo(
            instrument_name="OPTIDX",
            symbol="NIFTY",
            series="FX",
            strike_price=12000,
            option_type="CE",
        ),
        sec_info2=SecInfo(
            instrument_name="OPTIDX",
            symbol="NIFTY",
            series="FX",
            strike_price=12100,
            option_type="CE",
        ),
        reference_price=12000,
        day_low_price_diff_range=-100,
        day_high_price_diff_range=100,
        op_low_price_diff_range=-50,
        op_high_price_diff_range=50,
        eligibility=1,
        delete_flag="N",
    )


def build_report_header() -> ReportHeaderMessage:
    """A synthetic bhavcopy report header (MS_RP_HDR, 1833, 108 bytes)."""
    return ReportHeaderMessage(
        header=MESSAGE_HEADER(transaction_code=1833, message_length=108),
        message_type="H",
        report_date=0,
        user_type=-1,
        broker_id="",
        firm_name="ACME SECURITIES",
        trader_number=0,
        trader_name="",
    )


def build_report_market_stats() -> ReportMarketStatsMessage:
    """A synthetic bhavcopy market statistics packet (1833, 388 bytes)."""
    return ReportMarketStatsMessage(
        header=MESSAGE_HEADER(transaction_code=1833, message_length=388),
        message_type="R",
        number_of_records=2,
        mkt_stats=[
            MktStatsData(
                contract_desc=ContractDescription(
                    instrument_name="OPTIDX",
                    symbol="NIFTY",
                    expiry_date=0,
                    strike_price=12000,
                    option_type="CE",
                    ca_level=0,
                ),
                market_type=1,
                open_price=100,
                high_price=200,
                low_price=50,
                closing_price=150,
                total_quantity_traded=1000,
                total_value_traded=1200000.0,
                previous_close_price=140,
                open_interest=500,
                chg_open_interest=10,
                indicator="AB",
            ),
            MktStatsData(
                contract_desc=ContractDescription(symbol="NIFTY"),
                closing_price=151,
            ),
        ],
    )


def build_enhncd_report_market_stats() -> EnhncdReportMarketStatsMessage:
    """A synthetic enhanced bhavcopy statistics packet (11833, 372 bytes)."""
    return EnhncdReportMarketStatsMessage(
        header=MESSAGE_HEADER(transaction_code=11833, message_length=372),
        message_type="R",
        number_of_records=1,
        mkt_stats=[
            EnhncdMktStatsData(
                contract_desc=ContractDescription(symbol="NIFTY", strike_price=12100),
                closing_price=152,
                open_interest=700,
            )
        ],
    )


def build_report_trailer() -> ReportTrailerMessage:
    """A synthetic bhavcopy trailer (MS_RP_TRAILER, 1833, 46 bytes)."""
    return ReportTrailerMessage(
        header=MESSAGE_HEADER(transaction_code=1833, message_length=46),
        message_type="T",
        number_of_packets=5,
    )


def build_mkt_index_report() -> MktIndexReportMessage:
    """A synthetic market index report (MKT_IDX_RPT_DATA 1836, 66 bytes)."""
    return MktIndexReportMessage(
        header=MESSAGE_HEADER(transaction_code=1836, message_length=66),
        message_type="R",
        index_name="NIFTY",
        opening=100,
        high=200,
        low=50,
        closing=150,
        start=0,
    )


def build_industry_index_report() -> IndustryIndexReportMessage:
    """A synthetic industry index report (IND_IDX_RPT_DATA 1837, 394 bytes)."""
    return IndustryIndexReportMessage(
        header=MESSAGE_HEADER(transaction_code=1837, message_length=394),
        message_type="R",
        number_of_records=1,
        industries=[
            IndustryIndexData(
                industry_name="BANKING", opening=100, high=200, low=50, closing=150
            )
        ],
    )


def build_sector_index_report() -> SectorIndexReportMessage:
    """A synthetic sector index report (SECT_IDX_RPT_DATA 1838, 248 bytes)."""
    return SectorIndexReportMessage(
        header=MESSAGE_HEADER(transaction_code=1838, message_length=248),
        message_type="R",
        industry_name="FINANCE",
        number_of_records=1,
        sectors=[SectorIndexData(sector_name="PRIVATE", index_value=300)],
    )


def build_spd_report_header() -> SpdReportHeaderMessage:
    """A synthetic spread bhavcopy header (1862, 108 bytes)."""
    return SpdReportHeaderMessage(
        header=MESSAGE_HEADER(transaction_code=1862, message_length=108),
        message_type="H",
        org_scope="",
        report_date=0,
        user_type=-1,
        broker_number="",
        broker_name="ACME SECURITIES",
        trader_number=0,
        trader_name="",
    )


def build_spd_report_market_stats() -> SpdReportMarketStatsMessage:
    """A synthetic spread bhavcopy statistics packet (1862, 278 bytes)."""
    return SpdReportMarketStatsMessage(
        header=MESSAGE_HEADER(transaction_code=1862, message_length=278),
        message_type="R",
        number_of_records=1,
        records=[
            SpdStatsData(
                market_type=1,
                instrument_name1="OPTIDX",
                symbol1="NIFTY",
                expiry_date1=0,
                strike_price1=12000,
                option_type1="CE",
                ca_level1=0,
                instrument_name2="OPTIDX",
                symbol2="BANKNIFTY",
                expiry_date2=0,
                strike_price2=50000,
                option_type2="CE",
                ca_level2=0,
                open_pd=10,
                high_pd=20,
                low_pd=5,
                last_traded_pd=15,
                no_of_contracts_traded=99,
            )
        ],
    )


def build_spd_report_trailer() -> SpdReportTrailerMessage:
    """A synthetic spread bhavcopy trailer (1862, 46 bytes)."""
    return SpdReportTrailerMessage(
        header=MESSAGE_HEADER(transaction_code=1862, message_length=46),
        message_type="T",
        number_of_packets=3,
    )


def build_instrument_master_update() -> InstrumentMasterUpdateMessage:
    """A synthetic change in instrument master (7324, 80 bytes)."""
    return InstrumentMasterUpdateMessage(
        header=BCAST_HEADER(transaction_code=7324, message_length=80, bc_seq_no=5),
        instrument_id=1,
        instrument_name="OPTIDX",
        instrument_description="OPTIONS ON INDEX",
        instrument_update_time=0,
        delete_flag="N",
    )


def build_participant_master_update() -> ParticipantMasterUpdateMessage:
    """A synthetic change in participant status (7306, 84 bytes)."""
    return ParticipantMasterUpdateMessage(
        header=BCAST_HEADER(transaction_code=7306, message_length=84, bc_seq_no=6),
        participant_id="PART001",
        participant_name="PARTICIPANT ONE",
        participant_status="A",
        participant_update_date_time=0,
        delete_flag="N",
    )


def build_security_status_update() -> SecurityStatusUpdateMessage:
    """A synthetic change of security status (7320, 462 bytes)."""
    return SecurityStatusUpdateMessage(
        header=BCAST_HEADER(transaction_code=7320, message_length=462, bc_seq_no=7),
        number_of_records=2,
        records=[
            TokenAndEligibility(token=123456, statuses=[1, 1, 1, 1]),
            TokenAndEligibility(token=2885, statuses=[2, 2, 2, 2]),
        ],
    )


def build_turnover_exceeded() -> BroadcastTurnoverExceededMessage:
    """A synthetic turnover limit exceeded broadcast (9010, 98 bytes)."""
    return BroadcastTurnoverExceededMessage(
        header=BCAST_HEADER(transaction_code=9010, message_length=98, bc_seq_no=8),
        broker_code="BR001",
        counter_broker_code="BR002",
        warning_type=2,
        token=123456,
        instrument_name="OPTIDX",
        symbol="NIFTY",
        expiry_date=0,
        strike_price=12000,
        option_type="CE",
        ca_level=0,
        trade_number=42,
        trade_price=12000,
        trade_volume=75,
        final="N",
        filler="",
    )


def build_broadcast_vct() -> BroadcastVctMessage:
    """A synthetic market status broadcast (6511, 320 bytes)."""
    return BroadcastVctMessage(
        header=BCAST_HEADER(transaction_code=6511, message_length=320, bc_seq_no=9),
        token=123456,
        sec_info=SecInfo(
            instrument_name="OPTIDX",
            symbol="NIFTY",
            series="FX",
        ),
        market_type=1,
        broadcast_message_length=20,
        broadcast_message="MARKET OPEN NOW",
    )


def build_general_message_broadcast() -> GeneralMessageBroadcastMessage:
    """A synthetic general message broadcast (6501, 320 bytes)."""
    return GeneralMessageBroadcastMessage(
        header=BCAST_HEADER(transaction_code=6501, message_length=320, bc_seq_no=10),
        branch_number=1,
        broker_number="BR001",
        action_code="MWL",
        broadcast_message_length=20,
        broadcast_message="OI LIMIT ALERT",
    )


def build_trader_interactive() -> TraderInteractiveMessage:
    """A synthetic control message to trader (5295, 290 bytes)."""
    return TraderInteractiveMessage(
        header=MESSAGE_HEADER(transaction_code=5295, message_length=290),
        trader_id=7,
        broadcast_message_length=20,
        broadcast_message="WELCOME TO NSE",
    )


def build_broadcast_cont() -> BroadcastContMessage:
    """A synthetic continuity/outage message (5294, 244 bytes)."""
    return BroadcastContMessage(
        header=BCAST_HEADER(transaction_code=5294, message_length=244, bc_seq_no=11),
        stream_number=1,
        status=1,
    )


def build_bcast_market_watch() -> BcastMarketWatchMessage:
    """A synthetic BCAST_MW_ROUND_ROBIN (7201, 498 bytes)."""
    return BcastMarketWatchMessage(
        header=BCAST_HEADER(transaction_code=7201, message_length=498, bc_seq_no=13),
        no_of_records=4,
        records=[
            MarketWatchRecord(
                token=123456 + i,
                mkt_wise_infos=[
                    EnhncdMktWiseInfo(
                        st_indicator=1,
                        buy_volume=100,
                        buy_price=12000 + i * 5,
                        sell_volume=90,
                        sell_price=12010 + i * 5,
                        last_trade_price=12005 + i * 5,
                        last_trade_time=0,
                    )
                    for _ in range(3)
                ],
                open_interest=10000 + i,
            )
            for i in range(4)
        ],
    )


def build_bcast_enhncd_market_watch() -> BcastEnhncdMarketWatchMessage:
    """A synthetic BCAST_ENHNCD_MW_ROUND_ROBIN (17201, 492 bytes)."""
    return BcastEnhncdMarketWatchMessage(
        header=BCAST_HEADER(transaction_code=17201, message_length=492, bc_seq_no=14),
        no_of_records=5,
        records=[
            EnhncdMarketWatchRecord(
                token=2885 + i,
                mkt_wise_infos=[
                    MktWiseInfo(
                        st_indicator=1,
                        buy_volume=200,
                        buy_price=256000 + i * 10,
                        sell_volume=150,
                        sell_price=256100 + i * 10,
                        last_trade_price=256050 + i * 10,
                        last_trade_time=0,
                    )
                    for _ in range(3)
                ],
                open_interest=0,
            )
            for i in range(5)
        ],
    )


def build_bcast_indices() -> BcastIndicesMessage:
    """A synthetic BCAST_INDICES (7207, 468 bytes)."""
    return BcastIndicesMessage(
        header=BCAST_HEADER(transaction_code=7207, message_length=468, bc_seq_no=15),
        number_of_records=6,
        records=[
            MsIndices(
                index_name=f"NIFTY {i}",
                index_value=24000 + i,
                high_index_value=24100 + i,
                low_index_value=23900 + i,
                opening_index=23950 + i,
                closing_index=24000 + i,
                percent_change=10,
                yearly_high=26000,
                yearly_low=18000,
                no_of_upmoves=120,
                no_of_downmoves=80,
                market_capitalisation=1000000000.0,
                net_change_indicator="U",
                reserved="",
            )
            for i in range(6)
        ],
    )


def build_bcast_industry_indices() -> BcastIndustryIndicesMessage:
    """A synthetic BCAST_INDUSTRY_INDEX_UPDATE (7203, 442 bytes)."""
    return BcastIndustryIndicesMessage(
        header=BCAST_HEADER(transaction_code=7203, message_length=442, bc_seq_no=16),
        no_of_recs=20,
        records=[
            IndustryIndices(industry_name=f"INDUSTRY {i:02d}", index_value=1000 + i)
            for i in range(20)
        ],
    )


def build_global_indices() -> GlobalIndicesMessage:
    """A synthetic GI_INDICES_ASSETS (7732, 138 bytes, MESSAGE_HEADER)."""
    return GlobalIndicesMessage(
        header=MESSAGE_HEADER(transaction_code=7732, message_length=138),
        index_details=GlobalIndexDetails(
            token=99,
            name="DOWJONES",
            open=39000,
            high=39500,
            low=38500,
            last=39300,
            close=39250,
            prev_close=39100,
            life_high=40000,
            life_low=28000,
        ),
    )


def build_global_contracts() -> GlobalContractsMessage:
    """A synthetic GI_CONTRACT_ASSETS (7733, 162 bytes, MESSAGE_HEADER)."""
    return GlobalContractsMessage(
        header=MESSAGE_HEADER(transaction_code=7733, message_length=162),
        contract_details=ContractDetails(
            token=5000,
            nse_symbol="DJIA",
            instrument_name="IDX",
            exp_day=0,
            exp_month=0,
            exp_year=0,
            option_type="",
            strike_price=0,
            bid_price=39200,
            ask_price=39300,
            bid_size=5.0,
            ask_size=6.0,
            open=39000,
            high=39500,
            low=38500,
            last=39300,
            close=39250,
            prev_close=39100,
            limit_high=41000,
            limit_low=37000,
            total_trades=100000.0,
            open_interest=50000.0,
        ),
    )


def build_bcast_underlying_oi() -> BcastUnderlyingOiMessage:
    """A synthetic MKT_MVMT_CM_OI_IN (7130, 504 bytes)."""
    return BcastUnderlyingOiMessage(
        header=BCAST_HEADER(transaction_code=7130, message_length=504, bc_seq_no=17),
        market_type="C",
        no_of_records=58,
        timestamp=20260101,
        records=[
            OpenInterestRecord(token_no=100000 + i, current_oi=5000 + i)
            for i in range(58)
        ],
    )


def build_bcast_enhncd_underlying_oi() -> BcastEnhncdUnderlyingOiMessage:
    """A synthetic MKT_MVMT_CM_ENHNCD_OI_IN (17130, 508 bytes)."""
    return BcastEnhncdUnderlyingOiMessage(
        header=BCAST_HEADER(
            transaction_code=17130, message_length=508, bc_seq_no=18
        ),
        market_type="C",
        no_of_records=39,
        timestamp=20260101,
        records=[
            EnhncdOpenInterestRecord(token_no=200000 + i, current_oi=25000 + i)
            for i in range(39)
        ],
    )


def build_bcast_limit_price_protection() -> BcastLimitPriceProtectionRangeMessage:
    """A synthetic BCAST_LIMIT_PRICE_PROTECTION_RANGE (7220, 344 bytes)."""
    return BcastLimitPriceProtectionRangeMessage(
        header=BCAST_HEADER(transaction_code=7220, message_length=344, bc_seq_no=19),
        msg_count=25,
        details=[
            LimitPriceProtectionRangeDetails(
                token_number=300000 + i,
                high_exec_band=12100 + i,
                low_exec_band=11900 + i,
            )
            for i in range(25)
        ],
    )


def build_bcast_cas_ref_price() -> BcastCasRefPriceMessage:
    """A synthetic BCAST_CAS_REF_PRICE (7338, 422 bytes)."""
    return BcastCasRefPriceMessage(
        header=BCAST_HEADER(transaction_code=7338, message_length=422, bc_seq_no=20),
        number_of_records=10,
        records=[
            TokenAndRefPrice(
                sec_info=SecInfo(
                    instrument_name="OPTIDX",
                    symbol="NIFTY",
                    series="FX",
                    strike_price=12000,
                    option_type="CE",
                ),
                token=400000 + i,
                reference_price=12000 + i,
            )
            for i in range(10)
        ],
    )


def build_security_open() -> SecurityOpenMessage:
    """A synthetic SECURITY_OPEN_PRICE (6013, 62 bytes, MESSAGE_HEADER)."""
    return SecurityOpenMessage(
        header=MESSAGE_HEADER(transaction_code=6013, message_length=62),
        symbol="RELIANCE",
        series="EQ",
        token=2885,
        opening_price=2900,
        reserved=0,
    )


def build_bcast_index_master_change() -> BcastIndexMasterChangeMessage:
    """A synthetic BCAST_INDEX_MSTR_CHG (7325, 450 bytes, MESSAGE_HEADER)."""
    return BcastIndexMasterChangeMessage(
        header=MESSAGE_HEADER(transaction_code=7325, message_length=450),
        no_of_records=17,
        records=[
            IndexDetailsDownload(
                index_name=f"NIFTY {i:02d}",
                token=100 + i,
                last_update_date_time=20260101,
            )
            for i in range(17)
        ],
    )


def build_bcast_index_map_table() -> BcastIndexMapTableMessage:
    """A synthetic BCAST_INDEX_MAP_TABLE (7326, 452 bytes, MESSAGE_HEADER)."""
    return BcastIndexMapTableMessage(
        header=MESSAGE_HEADER(transaction_code=7326, message_length=452),
        no_of_records=10,
        records=[
            BcastIndexMapDetails(
                bcast_name=f"INDEX {i:02d}",
                changed_name=f"IDX {i:02d}",
                delete_flag="N",
                last_update_date_time=20260101,
            )
            for i in range(10)
        ],
    )


def build_broadcast_system_info() -> BroadcastSystemInfoMessage:
    """A synthetic BCAST_SYSTEM_INFORMATION_OUT (7206, 106 bytes)."""
    return BroadcastSystemInfoMessage(
        header=BCAST_HEADER(transaction_code=7206, message_length=106, bc_seq_no=21),
        market_status=MarketStatus(),
        ex_market_status=MarketStatus(),
        pl_market_status=MarketStatus(),
        update_portfolio="Y",
        market_index=1,
        default_settlement_normal=1,
        default_settlement_spot=1,
        default_settlement_auction=1,
        competitor_period=30,
        solicitor_period=15,
        warning_percent=10,
        volume_freeze_percent=20,
        snap_quote_time=1,
        board_lot_quantity=75,
        tick_size=5,
        maximum_gtc_days=365,
        disclosed_quantity_percent_allowed=50,
        risk_free_interest_rate=7,
    )


def build_branch_order_value_limit_update() -> BranchOrderValueLimitUpdateMessage:
    """A synthetic branch order value limit update (5716/5717, 136 bytes)."""
    return BranchOrderValueLimitUpdateMessage(
        header=MESSAGE_HEADER(transaction_code=5716, message_length=136),
        broker_id="BR001",
        branch_id=7,
        branch_limits=[
            BranchLimits(
                branch_buy_value_limit=1_000_000_000,
                branch_sell_value_limit=2_000_000_000,
            ),
            BranchLimits(
                branch_buy_value_limit=500_000_000,
                branch_sell_value_limit=750_000_000,
            ),
        ],
    )


def build_user_order_value_limit_update() -> UserOrderValueLimitUpdateMessage:
    """A synthetic user order value limit update (5730/5731, 208 bytes)."""
    return UserOrderValueLimitUpdateMessage(
        header=MESSAGE_HEADER(transaction_code=5730, message_length=208),
        broker_id="BR001",
        branch_id=7,
        user_id=5,
        user_limits=[
            UserLimits(
                user_order_buy_value_limit=1_000_000_000,
                user_order_sell_value_limit=1_500_000_000,
            ),
            UserLimits(
                user_order_buy_value_limit=250_000_000,
                user_order_sell_value_limit=300_000_000,
            ),
        ],
    )


def build_normal_order_limit_update() -> NormalOrderLimitUpdateMessage:
    """A synthetic normal order limit update (5732/5733, 66 bytes)."""
    return NormalOrderLimitUpdateMessage(
        header=MESSAGE_HEADER(transaction_code=5732, message_length=66),
        broker_id="BR001",
        user_id=5,
        order_qty_limit=100000,
        order_val_limit=250_000_000_000,
    )


def build_spread_order_limit_update() -> NormalOrderLimitUpdateMessage:
    """A synthetic spread order limit update (5771/5772, 66 bytes)."""
    return NormalOrderLimitUpdateMessage(
        header=MESSAGE_HEADER(transaction_code=5771, message_length=66),
        broker_id="BR001",
        user_id=5,
        order_qty_limit=50000,
        order_val_limit=100_000_000_000,
    )


def build_reset_user_password() -> ResetUserPasswordMessage:
    """A synthetic reset user password request (5740/5741, 58 bytes)."""
    return ResetUserPasswordMessage(
        header=MESSAGE_HEADER(transaction_code=5740, message_length=58),
        user_id=5,
    )


def build_col_user_status_change() -> ColUserStatusChangeRequest:
    """A synthetic COL status change request (5744, 52 bytes)."""
    return ColUserStatusChangeRequest(
        header=MESSAGE_HEADER(transaction_code=5744, message_length=52),
        user_id=5,
        col_user_bit="1",
    )


def build_user_trd_mod_status_change() -> UserTrdModCxlStatusChangeRequest:
    """A synthetic trade-mod status change request (5738, 52 bytes)."""
    return UserTrdModCxlStatusChangeRequest(
        header=MESSAGE_HEADER(transaction_code=5738, message_length=52),
        user_id=5,
        trd_mod_cxl_bit="Y",
    )


def build_user_addr_unlock_request() -> UserAddrUnlockRequest:
    """A synthetic user address unlock request (5427, 114 bytes)."""
    return UserAddrUnlockRequest(
        header=MESSAGE_HEADER(transaction_code=5427, message_length=114),
        user_id=5,
    )


def build_spd_order_entry() -> SpdOrderEntryMessage:
    """A synthetic spread order entry request (SP_BOARD_LOT_IN 2100, 480 bytes)."""
    return SpdOrderEntryMessage(
        header=MESSAGE_HEADER(transaction_code=2100, message_length=480),
        trader_id=7,
        token_no=100,
        buy_sell_indicator=1,
        volume=75,
        price=12000,
        broker_id="BR001",
        price_diff=100,
        leg2=SpdLegInfo(
            token=200,
            instrument_name="OPTIDX",
            symbol="NIFTY",
            buy_sell_indicator=2,
            volume=25,
            price=12100,
        ),
        leg3=SpdLegInfo(
            token=300,
            instrument_name="OPTIDX",
            symbol="NIFTY",
            buy_sell_indicator=1,
            volume=25,
            price=11900,
        ),
    )


def build_spd_order_confirmation() -> SpdOrderEntryMessage:
    """A synthetic spread order confirmation (SP_ORDER_CONFIRMATION 2124, 480 bytes)."""
    return SpdOrderEntryMessage(
        header=MESSAGE_HEADER(transaction_code=2124, message_length=480),
        trader_id=7,
        token_no=100,
        order_number=1,
        volume=75,
        price=12000,
        leg2=SpdLegInfo(token=200, buy_sell_indicator=2, volume=25, price=12100),
        leg3=SpdLegInfo(token=300, buy_sell_indicator=1, volume=25, price=11900),
    )


def build_spread_mbp() -> SpreadMbpMessage:
    """A synthetic spread market-by-price delta (7211, 204 bytes)."""
    return SpreadMbpMessage(
        header=BCAST_HEADER(transaction_code=7211, message_length=204, bc_seq_no=12),
        token1=100,
        token2=200,
        mbp_buy=5,
        mbp_sell=4,
        last_active_time=0,
        traded_volume=1000,
        total_traded_value=1200000.0,
        mbp_buys=[
            SpdMbpLevel(no_orders=2, volume=75, price=12000),
            SpdMbpLevel(no_orders=3, volume=100, price=12005),
        ],
        mbp_sells=[
            SpdMbpLevel(no_orders=1, volume=50, price=12010),
            SpdMbpLevel(no_orders=2, volume=60, price=12015),
        ],
        total_order_volume=SpdTotalOrderVolume(buy=175.0, sell=110.0),
        open_price_difference=100,
        day_high_price_difference=200,
        day_low_price_difference=50,
        last_traded_price_difference=120,
        last_update_time=0,
    )


NNF_FIXTURES.update(
    {
        "bcast_mbo_mbp": encode(build_bcast_mbo_mbp()),
        "bcast_only_mbp": encode(build_bcast_only_mbp()),
        "bcast_ticker": encode(build_bcast_ticker()),
        "bcast_security_master_update": encode(build_security_master_update()),
        "bcast_spread_combination_master_update": encode(
            build_spread_combination_master_update()
        ),
        "bcast_instrument_master_update": encode(build_instrument_master_update()),
        "bcast_participant_master_update": encode(build_participant_master_update()),
        "bcast_security_status_update": encode(build_security_status_update()),
        "bcast_turnover_exceeded": encode(build_turnover_exceeded()),
        "bcast_vct": encode(build_broadcast_vct()),
        "bcast_general_message": encode(build_general_message_broadcast()),
        "trader_interactive": encode(build_trader_interactive()),
        "bcast_cont": encode(build_broadcast_cont()),
        "bcast_market_watch": encode(build_bcast_market_watch()),
        "bcast_enhncd_market_watch": encode(build_bcast_enhncd_market_watch()),
        "bcast_indices": encode(build_bcast_indices()),
        "bcast_industry_indices": encode(build_bcast_industry_indices()),
        "global_indices": encode(build_global_indices()),
        "global_contracts": encode(build_global_contracts()),
        "bcast_underlying_oi": encode(build_bcast_underlying_oi()),
        "bcast_enhncd_underlying_oi": encode(build_bcast_enhncd_underlying_oi()),
        "bcast_limit_price_protection": encode(build_bcast_limit_price_protection()),
        "bcast_cas_ref_price": encode(build_bcast_cas_ref_price()),
        "security_open": encode(build_security_open()),
        "bcast_index_master_change": encode(build_bcast_index_master_change()),
        "bcast_index_map_table": encode(build_bcast_index_map_table()),
        "bcast_system_info": encode(build_broadcast_system_info()),
        "branch_order_value_limit_update": encode(
            build_branch_order_value_limit_update()
        ),
        "user_order_value_limit_update": encode(
            build_user_order_value_limit_update()
        ),
        "normal_order_limit_update": encode(build_normal_order_limit_update()),
        "spread_order_limit_update": encode(build_spread_order_limit_update()),
        "reset_user_password": encode(build_reset_user_password()),
        "col_user_status_change": encode(build_col_user_status_change()),
        "user_trd_mod_status_change": encode(build_user_trd_mod_status_change()),
        "user_addr_unlock_request": encode(build_user_addr_unlock_request()),
        "spd_order_entry": encode(build_spd_order_entry()),
        "spd_order_confirmation": encode(build_spd_order_confirmation()),
        "spd_mbp": encode(build_spread_mbp()),
        "report_header": encode(build_report_header()),
        "report_market_stats": encode(build_report_market_stats()),
        "enhncd_report_market_stats": encode(build_enhncd_report_market_stats()),
        "report_trailer": encode(build_report_trailer()),
        "mkt_index_report": encode(build_mkt_index_report()),
        "industry_index_report": encode(build_industry_index_report()),
        "sector_index_report": encode(build_sector_index_report()),
        "spd_report_header": encode(build_spd_report_header()),
        "spd_report_market_stats": encode(build_spd_report_market_stats()),
        "spd_report_trailer": encode(build_spd_report_trailer()),
    }
)


# ---------------------------------------------------------------------------
# Trimmed (pack(2)) structures — spec Tables 136-140.
# ---------------------------------------------------------------------------


def build_trimmed_order_entry() -> TrimmedOrderEntryMessage:
    """A synthetic trimmed order entry per MS_OE_REQUEST_TR (20000, 158 B)."""
    return TrimmedOrderEntryMessage(
        transaction_code=TRIMMED_BOARD_LOT_IN_TR,
        user_id=10001,
        token_no=123456,
        instrument_name="NIFTY",
        symbol="NIFTY",
        strike_price=0,
        account_number="",
        book_type=0,
        buy_sell_indicator=1,
        disclosed_volume=0,
        volume=75,
        price=12000,
        good_till_date=0,
        trader_id=10001,
        broker_id="BR001",
        open_close="O",
        settlor="",
        pro_client_indicator=1,
        pan="ABCDE1234F",
        algo_id=0,
    )


def build_trimmed_order_confirmation() -> TrimmedOrderResponseMessage:
    """A synthetic trimmed order confirmation per MS_OE_RESPONSE_TR (20073)."""
    return TrimmedOrderResponseMessage(
        transaction_code=TRIMMED_ORDER_CONFIRMATION_TR,
        log_time=0,
        user_id=10001,
        timestamp=0,
        token_no=123456,
        instrument_name="NIFTY",
        symbol="NIFTY",
        order_number=42,
        book_type=0,
        buy_sell_indicator=1,
        volume=75,
        total_volume_remaining=75,
        price=12000,
        trader_id=10001,
        broker_id="BR001",
        open_close="O",
        pro_client_indicator=1,
        pan="ABCDE1234F",
    )


def build_trimmed_mod_request() -> TrimmedModCxlMessage:
    """A synthetic trimmed order mod/cxl per MS_OM_REQUEST_TR (20040)."""
    return TrimmedModCxlMessage(
        transaction_code=TRIMMED_ORDER_MOD_IN_TR,
        user_id=10001,
        modified_cancelled_by="T",
        token_no=123456,
        instrument_name="NIFTY",
        symbol="NIFTY",
        order_number=42,
        volume=100,
        price=12100,
        trader_id=10001,
        broker_id="BR001",
        pan="ABCDE1234F",
    )


def build_trimmed_cancel_request() -> TrimmedModCxlMessage:
    """A synthetic trimmed cancel request per MS_OM_REQUEST_TR (20070)."""
    return TrimmedModCxlMessage(
        transaction_code=TRIMMED_ORDER_CANCEL_IN_TR,
        user_id=10001,
        modified_cancelled_by="T",
        token_no=123456,
        symbol="NIFTY",
        order_number=42,
        trader_id=10001,
        broker_id="BR001",
    )


def build_trimmed_trade_confirmation() -> TrimmedTradeConfirmationMessage:
    """A synthetic trimmed trade confirm per MS_TRADE_CONFIRM_TR (20222)."""
    return TrimmedTradeConfirmationMessage(
        transaction_code=TRIMMED_TRADE_CONFIRMATION_TR,
        log_time=0,
        trader_id=10001,
        timestamp=0,
        response_order_number=42,
        broker_id="BR001",
        buy_sell_indicator=1,
        original_volume=75,
        disclosed_volume=75,
        remaining_volume=0,
        disclosed_volume_remaining=0,
        price=12000,
        fill_number=1,
        fill_quantity=75,
        fill_price=12000,
        volume_filled_today=75,
        activity_type="B",
        token_no=123456,
        symbol="NIFTY",
        open_close="O",
        book_type="N",
        pan="ABCDE1234F",
    )


def build_quick_ack_response() -> QuickAckResponseMessage:
    """A synthetic immediate-ack response per MS_ACK_RESPONSE (20401)."""
    return QuickAckResponseMessage(
        transaction_code=QUICK_ACK_OE_RESP_TR,
        trader_id=10001,
        timestamp=0,
        reference=0,
        error_code=0,
        message_length=22,
    )


def build_trade_mod_request() -> TradeInquiryMessage:
    """A synthetic trade modification request per MS_TRADE_INQ_DATA (5445)."""
    return TradeInquiryMessage(
        header=MESSAGE_HEADER(transaction_code=TRADE_MOD_IN, message_length=234),
        token_no=123456,
        instrument_name="NIFTY",
        symbol="NIFTY",
        fill_number=1,
        fill_quantity=75,
        fill_price=12000,
        mkt_type="1",
        buy_open_close="O",
        buy_broker_id="BR001",
        sell_broker_id="BR002",
        trader_id=10001,
        requested_by="1",
        sell_open_close="O",
        buy_pan="ABCDE1234F",
        sell_pan="ABCDE1234F",
    )


def build_trade_cancel_request() -> TradeInquiryMessage:
    """A synthetic trade cancellation request per MS_TRADE_INQ_DATA (5440)."""
    return TradeInquiryMessage(
        header=MESSAGE_HEADER(transaction_code=TRADE_CANCEL_IN, message_length=234),
        token_no=123456,
        symbol="NIFTY",
        fill_number=1,
        fill_quantity=75,
        fill_price=12000,
        mkt_type="1",
        buy_open_close="O",
        buy_broker_id="BR001",
        sell_broker_id="BR002",
        trader_id=10001,
        requested_by="1",
        sell_open_close="O",
        buy_pan="ABCDE1234F",
        sell_pan="ABCDE1234F",
    )


NNF_FIXTURES.update(
    {
        "trimmed_order_entry": encode(build_trimmed_order_entry()),
        "trimmed_order_confirmation": encode(build_trimmed_order_confirmation()),
        "trimmed_mod_request": encode(build_trimmed_mod_request()),
        "trimmed_cancel_request": encode(build_trimmed_cancel_request()),
        "trimmed_trade_confirmation": encode(build_trimmed_trade_confirmation()),
        "quick_ack_response": encode(build_quick_ack_response()),
        "trade_mod_request": encode(build_trade_mod_request()),
        "trade_cancel_request": encode(build_trade_cancel_request()),
    }
)