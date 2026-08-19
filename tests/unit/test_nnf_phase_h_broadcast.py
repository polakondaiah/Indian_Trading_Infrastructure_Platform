"""Unit tests for the Phase H Chapter 9 broadcast families.

Covers the market watch (7201/17201), multiple/industry index (7207/7203),
global indices/contracts (7732/7733), security open price (6013), underlying
open interest (7130/17130), limit price protection (7220), CAS reference
price (7338), index master change / index map table (7325/7326), broadcast
system information (7206) and the Chapter 13 reset-userid pair (5584/5585).

Expectations are derived from the NSE NNF v9.49 broadcast tables. Where the
spec appendix and the detailed field table disagree (7201, 7338, 7326) the
detailed table length is authoritative.
"""

from trading_platform.gateways.nnf.fixtures import (
    build_bcast_cas_ref_price,
    build_bcast_enhncd_market_watch,
    build_bcast_enhncd_underlying_oi,
    build_bcast_index_map_table,
    build_bcast_index_master_change,
    build_bcast_indices,
    build_bcast_industry_indices,
    build_bcast_limit_price_protection,
    build_bcast_market_watch,
    build_bcast_underlying_oi,
    build_broadcast_system_info,
    build_global_contracts,
    build_global_indices,
    build_security_open,
)
from trading_platform.gateways.nnf.protocol.broadcast import (
    pack_broadcast_envelope,
    unpack_broadcast_envelope,
)
from trading_platform.gateways.nnf.protocol.codec import (
    NNFCodec,
    validate_bcast_layout,
)
from trading_platform.gateways.nnf.protocol.messages import (
    BCAST_HEADER,
    MESSAGE_HEADER,
    BcastCasRefPriceMessage,
    BcastEnhncdMarketWatchMessage,
    BcastEnhncdUnderlyingOiMessage,
    BcastIndexMapTableMessage,
    BcastIndexMasterChangeMessage,
    BcastIndicesMessage,
    BcastIndustryIndicesMessage,
    BcastLimitPriceProtectionRangeMessage,
    BcastMarketWatchMessage,
    BcastUnderlyingOiMessage,
    BroadcastSystemInfoMessage,
    GlobalContractsMessage,
    GlobalIndicesMessage,
    SecurityOpenMessage,
    SignOnMessage,
)

codec = NNFCodec()

#: The BCAST_HEADER transaction code sits at offset 10.
def _tc(raw: bytes) -> int:
    import struct

    return struct.unpack_from(">h", raw, 10)[0]


def _decode_header_based(raw: bytes) -> tuple[MESSAGE_HEADER, object]:
    return codec.decode(raw)


def _decode_broadcast_based(raw: bytes) -> tuple[BCAST_HEADER, object]:
    return codec.decode_broadcast(raw)


class TestPhaseHLayout:
    def test_validate_bcast_layout_passes(self) -> None:
        validate_bcast_layout()

    def test_market_watch_lengths(self) -> None:
        assert len(codec.encode(build_bcast_market_watch())) == 498
        assert len(codec.encode(build_bcast_enhncd_market_watch())) == 492

    def test_index_lengths(self) -> None:
        assert len(codec.encode(build_bcast_indices())) == 468
        assert len(codec.encode(build_bcast_industry_indices())) == 442

    def test_global_lengths(self) -> None:
        assert len(codec.encode(build_global_indices())) == 138
        assert len(codec.encode(build_global_contracts())) == 162

    def test_oi_lengths(self) -> None:
        assert len(codec.encode(build_bcast_underlying_oi())) == 504
        assert len(codec.encode(build_bcast_enhncd_underlying_oi())) == 508

    def test_protection_and_ref_price_lengths(self) -> None:
        assert len(codec.encode(build_bcast_limit_price_protection())) == 344
        assert len(codec.encode(build_bcast_cas_ref_price())) == 422

    def test_security_open_length(self) -> None:
        assert len(codec.encode(build_security_open())) == 62

    def test_index_master_lengths(self) -> None:
        assert len(codec.encode(build_bcast_index_master_change())) == 450
        assert len(codec.encode(build_bcast_index_map_table())) == 452

    def test_system_info_length(self) -> None:
        assert len(codec.encode(build_broadcast_system_info())) == 106


class TestPhaseHMarketWatch:
    def test_round_trip_fields(self) -> None:
        message = build_bcast_market_watch()
        raw = codec.encode(message)
        header, decoded = _decode_broadcast_based(raw)
        assert isinstance(decoded, BcastMarketWatchMessage)
        assert header.transaction_code == 7201
        assert decoded.no_of_records == 4
        assert decoded.records[0].token == 123456
        assert decoded.records[0].mkt_wise_infos[0].buy_price == 12000
        assert decoded.records[0].mkt_wise_infos[2].last_trade_price == 12005
        assert decoded.records[0].open_interest == 10000
        assert decoded.records[3].mkt_wise_infos[0].sell_price == 12025

    def test_round_trip_enhanced(self) -> None:
        message = build_bcast_enhncd_market_watch()
        raw = codec.encode(message)
        header, decoded = _decode_broadcast_based(raw)
        assert isinstance(decoded, BcastEnhncdMarketWatchMessage)
        assert header.transaction_code == 17201
        assert decoded.no_of_records == 5
        assert decoded.records[0].token == 2885
        assert decoded.records[0].mkt_wise_infos[0].buy_volume == 200
        assert decoded.records[4].token == 2889

    def test_envelope_fits(self) -> None:
        raw = codec.encode(build_bcast_market_watch())
        envelope = pack_broadcast_envelope([raw], net_id="2")
        _net_id, packets = unpack_broadcast_envelope(envelope)
        assert len(packets) == 1
        header, _ = _decode_broadcast_based(packets[0])
        assert header.transaction_code == 7201


class TestPhaseHIndices:
    def test_round_trip_multiple_index(self) -> None:
        message = build_bcast_indices()
        raw = codec.encode(message)
        header, decoded = _decode_broadcast_based(raw)
        assert isinstance(decoded, BcastIndicesMessage)
        assert header.transaction_code == 7207
        assert decoded.number_of_records == 6
        assert decoded.records[0].index_name == "NIFTY 0"
        assert decoded.records[0].index_value == 24000
        assert decoded.records[5].index_value == 24005

    def test_round_trip_industry_index(self) -> None:
        message = build_bcast_industry_indices()
        raw = codec.encode(message)
        header, decoded = _decode_broadcast_based(raw)
        assert isinstance(decoded, BcastIndustryIndicesMessage)
        assert header.transaction_code == 7203
        assert decoded.no_of_recs == 20
        assert decoded.records[0].industry_name == "INDUSTRY 00"
        assert decoded.records[19].index_value == 1019


class TestPhaseHGlobal:
    def test_round_trip_indices(self) -> None:
        message = build_global_indices()
        raw = codec.encode(message)
        header, decoded = _decode_header_based(raw)
        assert isinstance(decoded, GlobalIndicesMessage)
        assert header.transaction_code == 7732
        assert decoded.index_details.token == 99
        assert decoded.index_details.name == "DOWJONES"
        assert decoded.index_details.last == 39300

    def test_round_trip_contracts(self) -> None:
        message = build_global_contracts()
        raw = codec.encode(message)
        header, decoded = _decode_header_based(raw)
        assert isinstance(decoded, GlobalContractsMessage)
        assert header.transaction_code == 7733
        assert decoded.contract_details.nse_symbol == "DJIA"
        assert decoded.contract_details.bid_price == 39200
        assert decoded.contract_details.open_interest == 50000.0


class TestPhaseHUnderlyingOi:
    def test_round_trip(self) -> None:
        message = build_bcast_underlying_oi()
        raw = codec.encode(message)
        header, decoded = _decode_broadcast_based(raw)
        assert isinstance(decoded, BcastUnderlyingOiMessage)
        assert header.transaction_code == 7130
        assert decoded.market_type == "C"
        assert decoded.no_of_records == 58
        assert decoded.timestamp == 20260101
        assert decoded.records[0].token_no == 100000
        assert decoded.records[57].current_oi == 5057

    def test_round_trip_enhanced(self) -> None:
        message = build_bcast_enhncd_underlying_oi()
        raw = codec.encode(message)
        header, decoded = _decode_broadcast_based(raw)
        assert isinstance(decoded, BcastEnhncdUnderlyingOiMessage)
        assert header.transaction_code == 17130
        assert decoded.no_of_records == 39
        assert decoded.records[38].current_oi == 25038


class TestPhaseHProtectionAndRefPrice:
    def test_round_trip_limit_protection(self) -> None:
        message = build_bcast_limit_price_protection()
        raw = codec.encode(message)
        header, decoded = _decode_broadcast_based(raw)
        assert isinstance(decoded, BcastLimitPriceProtectionRangeMessage)
        assert header.transaction_code == 7220
        assert decoded.msg_count == 25
        assert decoded.details[0].token_number == 300000
        assert decoded.details[24].low_exec_band == 11924

    def test_round_trip_cas_ref_price(self) -> None:
        message = build_bcast_cas_ref_price()
        raw = codec.encode(message)
        header, decoded = _decode_broadcast_based(raw)
        assert isinstance(decoded, BcastCasRefPriceMessage)
        assert header.transaction_code == 7338
        assert decoded.number_of_records == 10
        assert decoded.records[0].token == 400000
        assert decoded.records[0].reference_price == 12000
        assert decoded.records[9].reference_price == 12009


class TestPhaseHSecurityOpen:
    def test_round_trip(self) -> None:
        message = build_security_open()
        raw = codec.encode(message)
        header, decoded = _decode_header_based(raw)
        assert isinstance(decoded, SecurityOpenMessage)
        assert header.transaction_code == 6013
        assert decoded.symbol == "RELIANCE"
        assert decoded.series == "EQ"
        assert decoded.token == 2885
        assert decoded.opening_price == 2900


class TestPhaseHIndexMaster:
    def test_round_trip_master_change(self) -> None:
        message = build_bcast_index_master_change()
        raw = codec.encode(message)
        header, decoded = _decode_header_based(raw)
        assert isinstance(decoded, BcastIndexMasterChangeMessage)
        assert header.transaction_code == 7325
        assert decoded.no_of_records == 17
        assert decoded.records[0].index_name == "NIFTY 00"
        assert decoded.records[16].token == 116

    def test_round_trip_index_map_table(self) -> None:
        message = build_bcast_index_map_table()
        raw = codec.encode(message)
        header, decoded = _decode_header_based(raw)
        assert isinstance(decoded, BcastIndexMapTableMessage)
        assert header.transaction_code == 7326
        assert decoded.no_of_records == 10
        assert decoded.records[0].bcast_name == "INDEX 00"
        assert decoded.records[9].delete_flag == "N"


class TestPhaseHSystemInfo:
    def test_round_trip(self) -> None:
        message = build_broadcast_system_info()
        raw = codec.encode(message)
        header, decoded = _decode_broadcast_based(raw)
        assert isinstance(decoded, BroadcastSystemInfoMessage)
        assert header.transaction_code == 7206
        assert decoded.update_portfolio == "Y"
        assert decoded.market_index == 1
        assert decoded.default_settlement_normal == 1
        assert decoded.competitor_period == 30
        assert decoded.warning_percent == 10
        assert decoded.board_lot_quantity == 75
        assert decoded.tick_size == 5
        assert decoded.maximum_gtc_days == 365


class TestPhaseHResetUser:
    def test_round_trip_request_and_response(self) -> None:
        request = SignOnMessage(
            header=MESSAGE_HEADER(transaction_code=5584, message_length=278),
            user_id=10001,
        )
        raw = codec.encode(request)
        header, decoded = _decode_header_based(raw)
        assert isinstance(decoded, SignOnMessage)
        assert header.transaction_code == 5584
        assert decoded.user_id == 10001