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
    decode,
    encode,
    validate_oe_layout,
    validate_trade_confirm_layout,
)
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    SUPPORTED_TRANSCODES,
    ErrorResponseMessage,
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
    TradeCancellationRejectMessage,
    TradeConfirmationMessage,
    TradeModificationConfirmationMessage,
    TradeModificationRejectMessage,
)


def _header(code: int, *, message_length: int, alpha: str = "  ") -> MESSAGE_HEADER:
    return MESSAGE_HEADER(
        transaction_code=code,
        alpha_char=alpha,
        message_length=message_length,
    )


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