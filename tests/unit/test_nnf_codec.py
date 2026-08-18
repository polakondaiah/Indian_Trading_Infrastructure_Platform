"""Unit tests for the NNF protocol codec, messages and invariants.

Covers the full MS_OE_REQUEST field map (spec Table 26), the response
transcodes sharing that layout, and the fixed-length packets for price
modification, sign-off, heartbeat, message download and error responses.
All expectations are derived from the NSE NNF v9.49 specification tables.
"""

from decimal import Decimal

import pytest

from trading_platform.gateways.nnf.fixtures import FIXTURE_PROVENANCE, NNF_FIXTURES
from trading_platform.gateways.nnf.protocol.codec import (
    NNFCodec,
    decode,
    encode,
    validate_giveup_layout,
    validate_oe_layout,
    validate_trade_confirm_layout,
    validate_trade_inq_layout,
    validate_trimmed_layouts,
)
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    SUPPORTED_TRANSCODES,
    TRADE_MOD_IN,
    TRIMMED_BOARD_LOT_IN_TR,
    TRIMMED_ORDER_CONFIRMATION_TR,
    TRIMMED_ORDER_MOD_IN_TR,
    TRIMMED_TRADE_CONFIRMATION_TR,
    TRIMMED_TRANSCODES,
    ErrorResponseMessage,
    GiveUpApproveConfirmationMessage,
    GiveUpRejectConfirmationMessage,
    HeartbeatMessage,
    InvalidMessageLengthResponseMessage,
    MessageDownloadRequest,
    OnStopNotificationMessage,
    OrderCancellationConfirmationMessage,
    OrderCancellationRejectMessage,
    OrderConfirmationMessage,
    OrderEntryMessage,
    OrderErrorMessage,
    OrderModificationConfirmationMessage,
    OrderModificationRejectMessage,
    PriceConfirmationMessage,
    PriceModificationMessage,
    SignOffMessage,
    SignOffOutMessage,
    TradeCancellationConfirmationMessage,
    TradeCancellationOutMessage,
    TradeCancellationRejectMessage,
    TradeCancellationRequestMessage,
    TradeConfirmationMessage,
    TradeErrorResponseMessage,
    TradeInquiryMessage,
    TradeModificationConfirmationMessage,
    TradeModificationRejectMessage,
    TrimmedModCxlMessage,
    TrimmedOrderEntryMessage,
    TrimmedOrderResponseMessage,
    TrimmedTradeConfirmationMessage,
)


def _header(code: int, *, message_length: int, alpha: str = "  ") -> MESSAGE_HEADER:
    return MESSAGE_HEADER(
        transaction_code=code,
        alpha_char=alpha,
        message_length=message_length,
    )


codec = NNFCodec()


class TestOELayoutInvariants:
    def test_validate_oe_layout_passes(self) -> None:
        validate_oe_layout()

    def test_encoded_order_entry_is_exactly_316_bytes(self) -> None:
        raw = encode(OrderEntryMessage(header=_header(2000, message_length=316)))
        assert len(raw) == 316

    def test_defined_fields_use_their_assigned_ranges(self) -> None:
        # Spot check offsets against spec Table 26 (big-endian wire format).
        entry = OrderEntryMessage(
            header=_header(2000, message_length=316),
            token_no=123456,
            order_type=2,
            order_number=42,
            price=12000,
            volume=75,
        )
        raw = encode(entry)
        # TokenNo at offset 54 (LONG), OrderNumber at 98 (DOUBLE), Price at 140.
        assert raw[54:58] == bytes.fromhex("0001e240")
        assert raw[98:106] == bytes.fromhex("4045000000000000")
        assert raw[140:144] == bytes.fromhex("00002ee0")

    def test_reserved_regions_stay_reserved(self) -> None:
        entry = OrderEntryMessage(header=_header(2000, message_length=316))
        raw = encode(entry)
        # ST_ORDER_FLAGS (164..165), cOrdFiller (177..200), ADDITIONAL flags
        # (218), fillers (219..223), reserved (264..315) must be zero bytes.
        for start, size in [
            (164, 2),
            (177, 24),
            (218, 6),
            (254, 2),
            (264, 52),
        ]:
            assert raw[start : start + size] == b"\x00" * size, (start, size)


class TestOEFieldMap:
    def test_full_field_round_trip(self) -> None:
        message = OrderEntryMessage(
            header=_header(2000, message_length=316, alpha="NI"),
            participant_type="M",
            competitor_period=1,
            solicitor_period=2,
            modified_cancelled_by="T",
            reason_code=0,
            token_no=999,
            instrument_name="NIFTY",
            symbol="NIFTY",
            expiry_date=123,
            strike_price=12000,
            option_type="CE",
            ca_level=0,
            counter_party_broker_id="BR001",
            closeout_flag="",
            order_type=2,
            order_number=7,
            account_number="ACC123",
            book_type=1,
            buy_sell_indicator=1,
            disclosed_volume=100,
            disclosed_volume_remaining=100,
            total_volume_remaining=100,
            volume=100,
            volume_filled_today=0,
            price=12000,
            trigger_price=0,
            good_till_date=0,
            entry_date_time=5,
            minimum_fill=0,
            last_modified=6,
            branch_id=101,
            trader_id=10001,
            broker_id="BR001",
            open_close="O",
            settlor="",
            pro_client_indicator=1,
            settlement_period=0,
            nnf_field=123,
            mkt_replay=456,
            pan="PAN12345",
            algo_id=0,
            last_activity_reference=789,
        )
        raw = encode(message)
        assert len(raw) == 316
        _, decoded = decode(raw)
        assert isinstance(decoded, OrderEntryMessage)
        for name in (
            "participant_type",
            "competitor_period",
            "solicitor_period",
            "modified_cancelled_by",
            "token_no",
            "instrument_name",
            "symbol",
            "expiry_date",
            "strike_price",
            "option_type",
            "counter_party_broker_id",
            "order_type",
            "order_number",
            "account_number",
            "book_type",
            "buy_sell_indicator",
            "disclosed_volume",
            "disclosed_volume_remaining",
            "total_volume_remaining",
            "volume",
            "volume_filled_today",
            "price",
            "good_till_date",
            "entry_date_time",
            "minimum_fill",
            "last_modified",
            "branch_id",
            "trader_id",
            "broker_id",
            "open_close",
            "pro_client_indicator",
            "nnf_field",
            "mkt_replay",
            "pan",
            "last_activity_reference",
        ):
            assert getattr(decoded, name) == getattr(message, name), name

    def test_character_fields_uppercased(self) -> None:
        message = OrderEntryMessage(
            header=_header(2000, message_length=316),
            broker_id="br002",
            pan="pan99",
            instrument_name="nifty",
        )
        raw = encode(message)
        assert raw[172:177] == b"BR002"
        assert raw[240:250] == b"PAN99     "
        assert raw[58:64] == b"NIFTY "


class TestResponseTranscodes:
    @pytest.mark.parametrize(
        ("cls", "code", "fields"),
        [
            (OrderConfirmationMessage, 2073, {"order_number": 1, "price": 12000}),
            (
                OrderModificationConfirmationMessage,
                2074,
                {"order_number": 1, "volume": 50, "price": 12100},
            ),
            (
                OrderModificationRejectMessage,
                2042,
                {"order_number": 1, "reason_code": 1},
            ),
            (
                OrderCancellationConfirmationMessage,
                2075,
                {"order_number": 1, "total_volume_remaining": 0},
            ),
            (
                OrderCancellationRejectMessage,
                2072,
                {"order_number": 1, "reason_code": 1},
            ),
            (PriceConfirmationMessage, 2012, {"order_number": 1, "price": 12000}),
            (OrderErrorMessage, 2231, {"order_number": 1, "reason_code": 1}),
        ],
    )
    def test_316_byte_response_round_trip(self, cls, code, fields) -> None:
        message = cls(header=_header(code, message_length=316), **fields)
        raw = encode(message)
        assert len(raw) == 316
        header, decoded = decode(raw)
        assert header.transaction_code == code
        assert isinstance(decoded, cls)
        for name, value in fields.items():
            assert getattr(decoded, name) == value, name

    def test_supported_transcodes_cover_response_family(self) -> None:
        for code in (2012, 2040, 2042, 2070, 2072, 2073, 2074, 2075, 2231):
            assert code in SUPPORTED_TRANSCODES


class TestFixedLengthPackets:
    def test_price_mod_round_trip(self) -> None:
        message = PriceModificationMessage(
            header=_header(2013, message_length=106),
            token_no=123,
            order_number=5,
            price=12550,
            volume=100,
        )
        raw = encode(message)
        assert len(raw) == 106
        _, decoded = decode(raw)
        assert isinstance(decoded, PriceModificationMessage)
        assert decoded.order_number == 5
        assert decoded.price == 12550
        assert decoded.volume == 100

    def test_error_response_round_trip(self) -> None:
        message = ErrorResponseMessage(
            header=_header(2302, message_length=182),
            key="123456",
            error_message="ERR_INVALID_MSG_LENGTH",
        )
        raw = encode(message)
        assert len(raw) == 182
        _, decoded = decode(raw)
        assert isinstance(decoded, ErrorResponseMessage)
        assert decoded.key == "123456"
        assert decoded.error_message == "ERR_INVALID_MSG_LENGTH"

    def test_signoff_out_round_trip(self) -> None:
        message = SignOffOutMessage(
            header=_header(2321, message_length=190),
            user_id=10001,
        )
        raw = encode(message)
        assert len(raw) == 190
        _, decoded = decode(raw)
        assert isinstance(decoded, SignOffOutMessage)
        assert decoded.user_id == 10001

    @pytest.mark.parametrize(
        ("cls", "code", "length"),
        [
            (SignOffMessage, 2320, 40),
            (HeartbeatMessage, 23506, 40),
            (InvalidMessageLengthResponseMessage, 2322, 40),
        ],
    )
    def test_header_only_round_trip(self, cls, code, length) -> None:
        message = cls(header=_header(code, message_length=length))
        raw = encode(message)
        assert len(raw) == length
        header, decoded = decode(raw)
        assert header.transaction_code == code
        assert type(decoded) is cls

    def test_download_request_round_trip(self) -> None:
        message = MessageDownloadRequest(
            header=MESSAGE_HEADER(transaction_code=7000, message_length=48),
            sequence_number=12345,
        )
        raw = encode(message)
        assert len(raw) == 48
        _, decoded = decode(raw)
        assert isinstance(decoded, MessageDownloadRequest)
        assert decoded.sequence_number == 12345


class TestFixtures:
    def test_fixture_provenance(self) -> None:
        assert FIXTURE_PROVENANCE == "SPEC_DERIVED_SYNTHETIC"

    def test_fixture_lengths(self) -> None:
        assert len(NNF_FIXTURES["signon_request"]) == 278
        assert len(NNF_FIXTURES["order_entry_request"]) == 316
        assert len(NNF_FIXTURES["order_confirmation"]) == 316
        assert len(NNF_FIXTURES["order_modification_request"]) == 316
        assert len(NNF_FIXTURES["order_cancellation_request"]) == 316
        assert len(NNF_FIXTURES["order_error"]) == 316
        assert len(NNF_FIXTURES["price_modification_request"]) == 106
        assert len(NNF_FIXTURES["error_response"]) == 182
        assert len(NNF_FIXTURES["signoff_request"]) == 40
        assert len(NNF_FIXTURES["heartbeat"]) == 40
        assert len(NNF_FIXTURES["download_request"]) == 48
        assert len(NNF_FIXTURES["trade_confirmation"]) == 296

    def test_fixture_transcodes(self) -> None:
        assert decode(NNF_FIXTURES["order_confirmation"])[0].transaction_code == 2073
        assert decode(NNF_FIXTURES["order_error"])[0].transaction_code == 2231
        assert decode(NNF_FIXTURES["signoff_request"])[0].transaction_code == 2320
        assert decode(NNF_FIXTURES["download_request"])[0].transaction_code == 7000
        assert decode(NNF_FIXTURES["heartbeat"])[0].transaction_code == 23506
        assert decode(NNF_FIXTURES["trade_confirmation"])[0].transaction_code == 2222


class TestPriceConversion:
    def test_price_encoded_as_paise(self) -> None:
        message = OrderEntryMessage(
            header=_header(2000, message_length=316),
            price=12050,
        )
        raw = encode(message)
        _, decoded = decode(raw)
        assert decoded.price == 12050
        assert decoded.price / 100 == Decimal("120.50")

    def test_paise_is_divisible_price(self) -> None:
        message = OrderEntryMessage(
            header=_header(2000, message_length=316),
            price=12000,
        )
        raw = encode(message)
        _, decoded = decode(raw)
        assert decoded.price / 100 == Decimal("120.00")


class TestTradeConfirmLayout:
    def test_validate_trade_confirm_layout_passes(self) -> None:
        validate_trade_confirm_layout()

    def test_encoded_trade_confirmation_is_exactly_296_bytes(self) -> None:
        raw = encode(
            TradeConfirmationMessage(
                header=_header(2222, message_length=296),
            )
        )
        assert len(raw) == 296

    def test_trade_confirmation_fields_use_assigned_ranges(self) -> None:
        message = TradeConfirmationMessage(
            header=_header(2222, message_length=296),
            response_order_number=42,
            broker_id="BR001",
            trader_number=7,
            buy_sell_indicator=1,
            original_volume=100,
            remaining_volume=25,
            price=12000,
            fill_number=9,
            fill_quantity=75,
            fill_price=12000,
            volume_filled_today=75,
            activity_type="B",
            token_no=123456,
        )
        raw = encode(message)
        # ResponseOrderNumber (DOUBLE @40), FillNumber (LONG @96),
        # FillPrice (LONG @104), ActivityType (CHAR 2 @112).
        assert raw[40:48] == bytes.fromhex("4045000000000000")
        assert raw[96:100] == bytes.fromhex("00000009")
        assert raw[104:108] == bytes.fromhex("00002ee0")
        assert raw[112:114] == b"B "
        _, decoded = decode(raw)
        assert isinstance(decoded, TradeConfirmationMessage)
        assert decoded.response_order_number == 42
        assert decoded.fill_number == 9
        assert decoded.fill_quantity == 75
        assert decoded.remaining_volume == 25
        assert decoded.activity_type == "B"

    @pytest.mark.parametrize(
        ("code", "cls"),
        [
            (2212, OnStopNotificationMessage),
            (2222, TradeConfirmationMessage),
            (2282, TradeCancellationConfirmationMessage),
            (2286, TradeCancellationRejectMessage),
            (2287, TradeModificationConfirmationMessage),
            (2288, TradeModificationRejectMessage),
        ],
    )
    def test_trade_family_round_trip(self, code: int, cls: type) -> None:
        message = cls(
            header=_header(code, message_length=296),
            response_order_number=42,
            fill_number=9,
            fill_quantity=75,
            fill_price=12000,
        )
        raw = encode(message)
        assert len(raw) == 296
        header, decoded = decode(raw)
        assert header.transaction_code == code
        assert type(decoded) is cls
        assert decoded.fill_quantity == 75


class TestTrimmedLayouts:
    def test_validate_trimmed_layouts_passes(self) -> None:
        validate_trimmed_layouts()

    def test_trimmed_order_entry_is_exactly_158_bytes(self) -> None:
        raw = encode(TrimmedOrderEntryMessage(transaction_code=20000))
        assert len(raw) == 158

    def test_trimmed_order_entry_fields_use_assigned_ranges(self) -> None:
        message = TrimmedOrderEntryMessage(
            transaction_code=TRIMMED_BOARD_LOT_IN_TR,
            user_id=7,
            token_no=123456,
            symbol="NIFTY",
            price=12000,
            volume=75,
        )
        raw = encode(message)
        # TransactionCode (SHORT @0), UserID (LONG @2), TokenNo (LONG @8),
        # Symbol (CHAR 10 @18), Price (LONG @60), Volume (LONG @56).
        assert raw[0:2] == bytes.fromhex("4e20")  # 20000
        assert raw[2:6] == bytes.fromhex("00000007")
        assert raw[8:12] == bytes.fromhex("0001e240")
        assert raw[18:28] == b"NIFTY     "
        assert raw[56:60] == bytes.fromhex("0000004b")
        assert raw[60:64] == bytes.fromhex("00002ee0")
        assert raw[110:120] == b"          "  # PAN blank by default
        _, decoded = codec.decode_trimmed(raw)
        assert decoded.user_id == 7
        assert decoded.token_no == 123456
        assert decoded.price == 12000
        assert decoded.volume == 75
        assert decoded.symbol == "NIFTY"

    def test_trimmed_mod_cxl_is_exactly_186_bytes(self) -> None:
        raw = encode(TrimmedModCxlMessage(transaction_code=20040))
        assert len(raw) == 186

    def test_trimmed_mod_request_round_trip(self) -> None:
        message = TrimmedModCxlMessage(
            transaction_code=TRIMMED_ORDER_MOD_IN_TR,
            user_id=7,
            order_number=42,
            price=12100,
            volume=80,
        )
        raw = encode(message)
        assert len(raw) == 186
        # OrderNumber (DOUBLE @38), Price (LONG @80).
        assert raw[38:46] == bytes.fromhex("4045000000000000")
        assert raw[80:84] == bytes.fromhex("00002f44")
        tc, decoded = codec.decode_trimmed(raw)
        assert tc == TRIMMED_ORDER_MOD_IN_TR
        assert isinstance(decoded, TrimmedModCxlMessage)
        assert decoded.order_number == 42
        assert decoded.price == 12100

    def test_trimmed_response_is_exactly_240_bytes(self) -> None:
        raw = encode(
            TrimmedOrderResponseMessage(transaction_code=TRIMMED_ORDER_CONFIRMATION_TR)
        )
        assert len(raw) == 240

    def test_trimmed_response_round_trip(self) -> None:
        message = TrimmedOrderResponseMessage(
            transaction_code=TRIMMED_ORDER_CONFIRMATION_TR,
            log_time=1234,
            order_number=42,
            price=12000,
            volume=75,
        )
        raw = encode(message)
        tc, decoded = codec.decode_trimmed(raw)
        assert tc == TRIMMED_ORDER_CONFIRMATION_TR
        assert decoded.log_time == 1234
        assert decoded.order_number == 42
        assert decoded.price == 12000
        assert decoded.volume == 75

    def test_trimmed_trade_confirmation_is_exactly_230_bytes(self) -> None:
        raw = encode(
            TrimmedTradeConfirmationMessage(transaction_code=TRIMMED_TRADE_CONFIRMATION_TR)
        )
        assert len(raw) == 230

    def test_trimmed_trade_confirmation_round_trip(self) -> None:
        message = TrimmedTradeConfirmationMessage(
            transaction_code=TRIMMED_TRADE_CONFIRMATION_TR,
            fill_number=9,
            fill_quantity=75,
            fill_price=12000,
            response_order_number=42,
        )
        raw = encode(message)
        tc, decoded = codec.decode_trimmed(raw)
        assert tc == TRIMMED_TRADE_CONFIRMATION_TR
        assert decoded.fill_number == 9
        assert decoded.fill_quantity == 75
        assert decoded.fill_price == 12000
        assert decoded.response_order_number == 42

    def test_trimmed_transcode_dispatch(self) -> None:
        assert TRIMMED_TRANSCODES[20000] is TrimmedOrderEntryMessage
        assert TRIMMED_TRANSCODES[20400] is TrimmedOrderEntryMessage
        assert TRIMMED_TRANSCODES[20040] is TrimmedModCxlMessage
        assert TRIMMED_TRANSCODES[20070] is TrimmedModCxlMessage
        assert TRIMMED_TRANSCODES[20060] is TrimmedModCxlMessage
        assert TRIMMED_TRANSCODES[20402] is TrimmedModCxlMessage
        assert TRIMMED_TRANSCODES[20404] is TrimmedModCxlMessage
        assert TRIMMED_TRANSCODES[20073] is TrimmedOrderResponseMessage
        assert TRIMMED_TRANSCODES[20074] is TrimmedOrderResponseMessage
        assert TRIMMED_TRANSCODES[20075] is TrimmedOrderResponseMessage
        assert TRIMMED_TRANSCODES[20222] is TrimmedTradeConfirmationMessage

    def test_unsupported_trimmed_transcode_rejected(self) -> None:
        with pytest.raises(ValueError):
            codec.decode_trimmed(b"\x00\x00" + b"\x00" * 100)

    def test_trimmed_packet_too_short_rejected(self) -> None:
        with pytest.raises(ValueError):
            codec.decode_trimmed(b"\x4e")


class TestTradeInquiry:
    def test_validate_trade_inq_layout_passes(self) -> None:
        validate_trade_inq_layout()

    def test_trade_mod_request_is_exactly_234_bytes(self) -> None:
        raw = encode(
            TradeInquiryMessage(
                header=_header(TRADE_MOD_IN, message_length=234)
            )
        )
        assert len(raw) == 234

    def test_trade_mod_request_round_trip(self) -> None:
        message = TradeInquiryMessage(
            header=_header(TRADE_MOD_IN, message_length=234),
            token_no=123456,
            symbol="NIFTY",
            fill_number=9,
            fill_quantity=75,
            fill_price=12000,
            trader_id=7,
            requested_by="1",
            buy_pan="ABCDE1234F",
            sell_pan="ABCDE1234F",
        )
        raw = encode(message)
        # TokenNo (LONG @40), FillNumber (LONG @72), FillPrice (LONG @80).
        assert raw[40:44] == bytes.fromhex("0001e240")
        assert raw[72:76] == bytes.fromhex("00000009")
        assert raw[80:84] == bytes.fromhex("00002ee0")
        header, decoded = decode(raw)
        assert header.transaction_code == TRADE_MOD_IN
        assert type(decoded) is TradeInquiryMessage
        assert decoded.token_no == 123456
        assert decoded.fill_number == 9
        assert decoded.fill_quantity == 75
        assert decoded.buy_pan == "ABCDE1234F"

    @pytest.mark.parametrize(
        ("code", "cls"),
        [
            (5445, TradeInquiryMessage),
            (5440, TradeCancellationRequestMessage),
            (5441, TradeCancellationOutMessage),
            (2223, TradeErrorResponseMessage),
        ],
    )
    def test_trade_inquiry_family_round_trip(self, code: int, cls: type) -> None:
        message = cls(
            header=_header(code, message_length=234),
            token_no=123456,
            fill_number=9,
            fill_quantity=75,
            fill_price=12000,
        )
        raw = encode(message)
        assert len(raw) == 234
        header, decoded = decode(raw)
        assert header.transaction_code == code
        assert type(decoded) is cls
        assert decoded.fill_quantity == 75

    def test_trimmed_fixture_lengths(self) -> None:
        assert len(NNF_FIXTURES["trimmed_order_entry"]) == 158
        assert len(NNF_FIXTURES["trimmed_order_confirmation"]) == 240
        assert len(NNF_FIXTURES["trimmed_mod_request"]) == 186
        assert len(NNF_FIXTURES["trimmed_cancel_request"]) == 186
        assert len(NNF_FIXTURES["trimmed_trade_confirmation"]) == 230
        assert len(NNF_FIXTURES["trade_mod_request"]) == 234
        assert len(NNF_FIXTURES["trade_cancel_request"]) == 234

    def test_trimmed_fixture_transcodes(self) -> None:
        assert codec.decode_trimmed(NNF_FIXTURES["trimmed_order_entry"])[0] == 20000
        assert (
            codec.decode_trimmed(NNF_FIXTURES["trimmed_order_confirmation"])[0] == 20073
        )
        assert codec.decode_trimmed(NNF_FIXTURES["trimmed_mod_request"])[0] == 20040
        assert codec.decode_trimmed(NNF_FIXTURES["trimmed_cancel_request"])[0] == 20070
        assert (
            codec.decode_trimmed(NNF_FIXTURES["trimmed_trade_confirmation"])[0] == 20222
        )
        assert decode(NNF_FIXTURES["trade_mod_request"])[0].transaction_code == 5445
        assert decode(NNF_FIXTURES["trade_cancel_request"])[0].transaction_code == 5440


class TestGiveUpResponse:
    def test_validate_giveup_layout_passes(self) -> None:
        validate_giveup_layout()

    def test_encoded_giveup_is_exactly_122_bytes(self) -> None:
        raw = encode(
            GiveUpApproveConfirmationMessage(header=_header(4506, message_length=122))
        )
        assert len(raw) == 122

    def test_giveup_fields_use_assigned_ranges(self) -> None:
        message = GiveUpApproveConfirmationMessage(
            header=_header(4506, message_length=122),
            reason_code=0,
            order_number=1,
            fill_number=9,
            instrument_name="B",
            symbol="NIFTY",
            expiry_date=19900,
            strike_price=-1,
            option_type="XX",
            fill_volume=75,
            fill_price=12000,
            broker_id="BR001",
            buy_sell=1,
            book_type=1,
            initiated_by_control="N",
            open_close="O",
            participant="CM001",
            giveup_flag="A",
            deleted="N",
        )
        raw = encode(message)
        # ReasonCode (SHORT @40), OrderNumber (DOUBLE @42), FillNumber (LONG
        # @50), Symbol (CHAR 10 @60), GiveupFlag (CHAR @119), Deleted @120.
        assert raw[40:42] == bytes.fromhex("0000")
        assert raw[42:50] == bytes.fromhex("3ff0000000000000")
        assert raw[50:54] == bytes.fromhex("00000009")
        assert raw[60:70] == b"NIFTY     "
        assert raw[119:121] == b"AN"
        _, decoded = decode(raw)
        assert decoded.giveup_flag == "A"
        assert decoded.symbol == "NIFTY"
        assert decoded.fill_volume == 75
        assert decoded.fill_price == 12000

    def test_approve_and_reject_transcodes(self) -> None:
        approve = encode(
            GiveUpApproveConfirmationMessage(header=_header(4506, message_length=122))
        )
        reject = encode(
            GiveUpRejectConfirmationMessage(
                header=_header(4507, message_length=122), giveup_flag="R"
            )
        )
        assert SUPPORTED_TRANSCODES[4506] is GiveUpApproveConfirmationMessage
        assert SUPPORTED_TRANSCODES[4507] is GiveUpRejectConfirmationMessage
        header, decoded = decode(approve)
        assert header.transaction_code == 4506
        assert isinstance(decoded, GiveUpApproveConfirmationMessage)
        header, decoded = decode(reject)
        assert header.transaction_code == 4507
        assert isinstance(decoded, GiveUpRejectConfirmationMessage)
        assert decoded.giveup_flag == "R"

    def test_giveup_fixture_decodes(self) -> None:
        header, decoded = decode(NNF_FIXTURES["give_up_approve_confirmation"])
        assert header.transaction_code == 4506
        assert isinstance(decoded, GiveUpApproveConfirmationMessage)
        assert decoded.giveup_flag == "A"
        assert decoded.symbol == "NIFTY"
        assert decoded.fill_volume == 75