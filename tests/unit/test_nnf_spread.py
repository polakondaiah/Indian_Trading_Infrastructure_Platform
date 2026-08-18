"""Unit tests for Chapter 5/6 spread order entry (MS_SPD_OE_REQUEST).

Covers the 480-byte spread layout used by SP/TWOL/THRL order entry, modify,
cancel and their confirmations (2100/2102/2104/2106/2118/2124-2136/2155/2156
and the 20408-20416 ack variants). Expectations derive from the NSE NNF v9.49
Tables 32/33.
"""

import struct

import pytest

from trading_platform.gateways.nnf.fixtures import (
    build_spd_order_confirmation,
    build_spd_order_entry,
    build_spread_combination_master_update,
    build_spread_mbp,
)
from trading_platform.gateways.nnf.protocol.codec import (
    NNFCodec,
    decode,
    decode_broadcast,
    encode,
    validate_spd_layout,
    validate_spd_mbp_layout,
)
from trading_platform.gateways.nnf.protocol.messages import (
    BCAST_HEADER,
    MESSAGE_HEADER,
    EnhancedSpreadMbpMessage,
    SpdLegInfo,
    SpdMbpLevel,
    SpdOrderEntryMessage,
    SpdTotalOrderVolume,
    SpreadCombinationMasterUpdateMessage,
    SpreadMbpMessage,
)

codec = NNFCodec()

SPREAD_CODES = [
    2100, 2102, 2104, 2106, 2118,
    2124, 2125, 2126, 2127, 2130, 2131, 2132, 2133, 2136, 2155, 2156,
    20408, 20410, 20412, 20414, 20416,
]


def _header(code: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=480)


class TestSpdLayout:
    def test_validate_spd_layout_passes(self) -> None:
        validate_spd_layout()

    @pytest.mark.parametrize("code", SPREAD_CODES)
    def test_spread_codes_round_trip(self, code: int) -> None:
        message = SpdOrderEntryMessage(header=_header(code), trader_id=7, token_no=100)
        raw = encode(message)
        assert len(raw) == 480
        header, decoded = decode(raw)
        assert header.transaction_code == code
        assert type(decoded) is SpdOrderEntryMessage


class TestSpdOrderEntry:
    def test_round_trip(self) -> None:
        message = build_spd_order_entry()
        raw = encode(message)
        assert len(raw) == 480
        header, decoded = decode(raw)
        assert header.transaction_code == 2100
        assert type(decoded) is SpdOrderEntryMessage
        assert decoded.trader_id == 7
        assert decoded.token_no == 100
        assert decoded.price == 12000
        assert decoded.price_diff == 100
        assert decoded.leg2.token == 200
        assert decoded.leg2.symbol == "NIFTY"
        assert decoded.leg2.buy_sell_indicator == 2
        assert decoded.leg3.price == 11900

    def test_legs_at_expected_offsets(self) -> None:
        message = build_spd_order_entry()
        raw = encode(message)
        # Leg 2 token LONG @320, leg 3 token LONG @400.
        assert raw[320:324] == bytes.fromhex("000000c8")
        assert raw[400:404] == bytes.fromhex("0000012c")
        # PriceDiff LONG @316.
        assert raw[316:320] == bytes.fromhex("00000064")

    def test_start_end_alpha(self) -> None:
        message = SpdOrderEntryMessage(
            header=_header(2100),
            start_alpha="AB",
            end_alpha="CD",
            token_no=7,
        )
        raw = encode(message)
        assert raw[50:52] == b"AB"
        assert raw[52:54] == b"CD"
        header, decoded = decode(raw)
        assert decoded.start_alpha == "AB"
        assert decoded.end_alpha == "CD"


class TestSpdConfirmation:
    def test_round_trip(self) -> None:
        message = build_spd_order_confirmation()
        raw = encode(message)
        assert len(raw) == 480
        header, decoded = decode(raw)
        assert header.transaction_code == 2124
        assert decoded.order_number == 1
        assert decoded.volume == 75


class TestSpdLegInfo:
    def test_default_legs_round_trip(self) -> None:
        message = SpdOrderEntryMessage(header=_header(2124), order_number=1)
        raw = encode(message)
        header, decoded = decode(raw)
        assert decoded.leg2 == SpdLegInfo()
        assert decoded.leg3 == SpdLegInfo()

    def test_leg_contract_desc(self) -> None:
        leg = SpdLegInfo(
            token=200,
            instrument_name="OPTIDX",
            symbol="NIFTY",
            expiry_date=0,
            strike_price=12100,
            option_type="CE",
            ca_level=0,
        )
        message = SpdOrderEntryMessage(header=_header(2100), leg2=leg)
        raw = encode(message)
        # Leg 2 CONTRACT_DESC at offset 320+4.
        assert raw[324:330] == b"OPTIDX"
        assert raw[344:348] == bytes.fromhex("00002f44")  # strike 12100
        header, decoded = decode(raw)
        assert decoded.leg2.strike_price == 12100
        assert decoded.leg2.option_type == "CE"


class TestSpdMbpLayout:
    def test_validate_spd_mbp_layout_passes(self) -> None:
        validate_spd_mbp_layout()


class TestSpreadMbp:
    def test_round_trip(self) -> None:
        message = build_spread_mbp()
        raw = encode(message)
        assert len(raw) == 204
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 7211
        assert type(decoded) is SpreadMbpMessage
        assert decoded.token1 == 100
        assert decoded.token2 == 200
        assert decoded.mbp_buy == 5
        assert len(decoded.mbp_buys) == 5
        assert decoded.mbp_buys[0].price == 12000
        assert decoded.mbp_buys[0].volume == 75
        assert decoded.mbp_sells[0].price == 12010
        assert decoded.total_order_volume.buy == 175.0
        assert decoded.last_traded_price_difference == 120

    def test_offsets(self) -> None:
        message = build_spread_mbp()
        raw = encode(message)
        # Token1/Token2 LONG @40/44, MbpBuy/MbpSell SHORT @48/50.
        assert raw[40:44] == bytes.fromhex("00000064")
        assert raw[44:48] == bytes.fromhex("000000c8")
        assert raw[48:50] == bytes.fromhex("0005")
        # TotalOrderVolume Buy DOUBLE @168.
        assert struct.unpack_from(">d", raw, 168)[0] == 175.0

    def test_default_round_trip(self) -> None:
        message = SpreadMbpMessage(
            header=BCAST_HEADER(transaction_code=7211, message_length=204),
            token1=1,
            token2=2,
        )
        raw = encode(message)
        header, decoded = decode_broadcast(raw)
        assert decoded.mbp_buys == [SpdMbpLevel()] * 5
        assert decoded.total_order_volume == SpdTotalOrderVolume()


class TestEnhancedSpreadMbp:
    def test_round_trip(self) -> None:
        message = EnhancedSpreadMbpMessage(
            header=BCAST_HEADER(transaction_code=17211, message_length=248),
            token1=1,
            token2=2,
            mbp_buy=5,
            mbp_sell=4,
            traded_volume=123456789,
            total_traded_value=999999.5,
            total_order_volume=SpdTotalOrderVolume(buy=1.5, sell=2.5),
            last_traded_price_difference=42,
        )
        raw = encode(message)
        assert len(raw) == 248
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 17211
        assert type(decoded) is EnhancedSpreadMbpMessage
        assert decoded.traded_volume == 123456789
        assert decoded.total_order_volume.sell == 2.5
        assert decoded.last_traded_price_difference == 42


class TestSpreadCombinationMaster:
    def test_round_trip(self) -> None:
        message = build_spread_combination_master_update()
        raw = encode(message)
        assert len(raw) == 132
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 7309
        assert type(decoded) is SpreadCombinationMasterUpdateMessage
        assert decoded.token1 == 123456
        assert decoded.token2 == 223456
        assert decoded.sec_info1.strike_price == 12000
        assert decoded.sec_info2.strike_price == 12100
        assert decoded.day_high_price_diff_range == 100
        assert decoded.eligibility == 1
        assert decoded.delete_flag == "N"

    def test_offsets(self) -> None:
        message = build_spread_combination_master_update()
        raw = encode(message)
        # Token1/Token2 LONG @40/44.
        assert raw[40:44] == bytes.fromhex("0001e240")
        assert raw[44:48] == bytes.fromhex("000368e0")
        # SecInfo1 SEC_INFO struct @48, Symbol CHAR10 @54.
        assert raw[54:64] == b"NIFTY" + b" " * 5
        # ST_SPD_ELIGIBILITY @128 (bit 0 set), DeleteFlag CHAR @130.
        assert raw[128] == 0x01
        assert raw[130:131] == b"N"

    def test_eligibility_cleared_round_trip(self) -> None:
        message = SpreadCombinationMasterUpdateMessage(
            header=BCAST_HEADER(transaction_code=7309, message_length=132),
            token1=1,
            token2=2,
            eligibility=0,
        )
        raw = encode(message)
        assert raw[128] == 0x00
        header, decoded = decode_broadcast(raw)
        assert decoded.eligibility == 0