"""Unit tests for Chapter 8 bhavcopy report structures.

Covers the report header (1833/11833), market statistics (1833), enhanced
statistics (11833), trailer (1833), market index report (1836), industry index
report (1837), sector index report (1838) and the spread bhavcopy family
(1862). Expectations derive from the NSE NNF v9.49 Chapter 8 tables.
"""

import struct

from trading_platform.gateways.nnf.fixtures import (
    build_enhncd_report_market_stats,
    build_industry_index_report,
    build_mkt_index_report,
    build_report_header,
    build_report_market_stats,
    build_report_trailer,
    build_sector_index_report,
    build_spd_report_header,
    build_spd_report_market_stats,
    build_spd_report_trailer,
)
from trading_platform.gateways.nnf.protocol.codec import (
    NNFCodec,
    decode,
    encode,
    validate_bhavcopy_layout,
)
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    EnhncdReportMarketStatsMessage,
    IndustryIndexReportMessage,
    MktIndexReportMessage,
    ReportHeaderMessage,
    ReportMarketStatsMessage,
    ReportTrailerMessage,
    SectorIndexReportMessage,
    SpdReportHeaderMessage,
    SpdReportMarketStatsMessage,
    SpdReportTrailerMessage,
)

codec = NNFCodec()


def _header(code: int, length: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=length)


class TestBhavcopyLayout:
    def test_validate_layout_passes(self) -> None:
        validate_bhavcopy_layout()


class TestReportHeader:
    def test_round_trip(self) -> None:
        message = build_report_header()
        raw = encode(message)
        assert len(raw) == 108
        header, decoded = decode(raw)
        assert header.transaction_code == 1833
        assert type(decoded) is ReportHeaderMessage
        assert decoded.message_type == "H"
        assert decoded.firm_name == "ACME SECURITIES"

    def test_offsets(self) -> None:
        message = build_report_header()
        raw = encode(message)
        # MessageType CHAR @40, ReportDate LONG @41, UserType SHORT @45.
        assert raw[40:41] == b"H"
        assert raw[41:45] == bytes.fromhex("00000000")
        assert raw[45:47] == b"\xff\xff"  # user_type -1
        # BrokerId CHAR5 @47, FirmName CHAR25 @52.
        assert raw[52:77] == b"ACME SECURITIES" + b" " * 10
        # TraderName CHAR26 @81.
        assert raw[81:107] == b" " * 26


class TestReportMarketStats:
    def test_round_trip(self) -> None:
        message = build_report_market_stats()
        raw = encode(message)
        assert len(raw) == 388
        header, decoded = decode(raw)
        assert header.transaction_code == 1833
        assert type(decoded) is ReportMarketStatsMessage
        assert decoded.number_of_records == 2
        first = decoded.mkt_stats[0]
        assert first.contract_desc.symbol == "NIFTY"
        assert first.closing_price == 150
        assert first.total_quantity_traded == 1000
        assert first.indicator == "AB"
        assert decoded.mkt_stats[1].closing_price == 151

    def test_record_offset(self) -> None:
        message = build_report_market_stats()
        raw = encode(message)
        # MKT_STATS_DATA[0] begins at 44; closing price LONG @42 within record.
        closing = struct.unpack_from(">i", raw, 44 + 42)[0]
        assert closing == 150
        # Second record begins at 44 + 86.
        closing = struct.unpack_from(">i", raw, 44 + 86 + 42)[0]
        assert closing == 151

    def test_all_empty(self) -> None:
        message = ReportMarketStatsMessage(header=_header(1833, 388))
        raw = encode(message)
        header, decoded = decode(raw)
        assert decoded.mkt_stats == []


class TestEnhncdReportMarketStats:
    def test_round_trip(self) -> None:
        message = build_enhncd_report_market_stats()
        raw = encode(message)
        assert len(raw) == 372
        header, decoded = decode(raw)
        assert header.transaction_code == 11833
        assert type(decoded) is EnhncdReportMarketStatsMessage
        assert decoded.mkt_stats[0].closing_price == 152
        assert decoded.mkt_stats[0].open_interest == 700


class TestReportTrailer:
    def test_round_trip(self) -> None:
        message = build_report_trailer()
        raw = encode(message)
        assert len(raw) == 46
        header, decoded = decode(raw)
        assert header.transaction_code == 1833
        assert type(decoded) is ReportTrailerMessage
        assert decoded.message_type == "T"
        assert decoded.number_of_packets == 5


class TestMktIndexReport:
    def test_round_trip(self) -> None:
        message = build_mkt_index_report()
        raw = encode(message)
        assert len(raw) == 66
        header, decoded = decode(raw)
        assert header.transaction_code == 1836
        assert type(decoded) is MktIndexReportMessage
        assert decoded.index_name == "NIFTY"
        assert decoded.high == 200

    def test_offsets(self) -> None:
        message = build_mkt_index_report()
        raw = encode(message)
        # IndexName CHAR15 @41, MKT_INDEX @56 (5 SHORTs).
        assert raw[41:56] == b"NIFTY" + b" " * 10
        opening, high, low, closing, start = struct.unpack_from(">hhhhh", raw, 56)
        assert (opening, high, low, closing, start) == (100, 200, 50, 150, 0)


class TestIndustryIndexReport:
    def test_round_trip(self) -> None:
        message = build_industry_index_report()
        raw = encode(message)
        assert len(raw) == 394
        header, decoded = decode(raw)
        assert header.transaction_code == 1837
        assert type(decoded) is IndustryIndexReportMessage
        assert decoded.industries[0].industry_name == "BANKING"
        assert decoded.industries[0].closing == 150


class TestSectorIndexReport:
    def test_round_trip(self) -> None:
        message = build_sector_index_report()
        raw = encode(message)
        assert len(raw) == 248
        header, decoded = decode(raw)
        assert header.transaction_code == 1838
        assert type(decoded) is SectorIndexReportMessage
        assert decoded.industry_name == "FINANCE"
        assert decoded.sectors[0].sector_name == "PRIVATE"
        assert decoded.sectors[0].index_value == 300


class TestSpdReportHeader:
    def test_round_trip(self) -> None:
        message = build_spd_report_header()
        raw = encode(message)
        assert len(raw) == 108
        header, decoded = decode(raw)
        assert header.transaction_code == 1862
        assert type(decoded) is SpdReportHeaderMessage
        assert decoded.message_type == "H"


class TestSpdReportMarketStats:
    def test_round_trip(self) -> None:
        message = build_spd_report_market_stats()
        raw = encode(message)
        assert len(raw) == 278
        header, decoded = decode(raw)
        assert header.transaction_code == 1862
        assert type(decoded) is SpdReportMarketStatsMessage
        record = decoded.records[0]
        assert record.symbol1 == "NIFTY"
        assert record.symbol2 == "BANKNIFTY"
        assert record.open_pd == 10
        assert record.no_of_contracts_traded == 99

    def test_offsets(self) -> None:
        message = build_spd_report_market_stats()
        raw = encode(message)
        # SPD_STATS_DATA[0] @44, symbol1 CHAR10 @8 within record.
        assert raw[44 + 8 : 44 + 18] == b"NIFTY" + b" " * 5
        # no_of_contracts_traded LONG @74 within record.
        assert struct.unpack_from(">i", raw, 44 + 74)[0] == 99


class TestSpdReportTrailer:
    def test_round_trip(self) -> None:
        message = build_spd_report_trailer()
        raw = encode(message)
        assert len(raw) == 46
        header, decoded = decode(raw)
        assert header.transaction_code == 1862
        assert type(decoded) is SpdReportTrailerMessage
        assert decoded.number_of_packets == 3