"""Unit tests for the Chapter 3 logon/download structures.

Covers system information (1600/1601), exchange portfolio (1775/1776) and
the update-local-database download family (7300/7307/7304/7308). All
expectations derive from the NSE NNF v9.49 Chapter 3 tables.
"""

import struct

from trading_platform.gateways.nnf.fixtures import (
    FIXTURE_PROVENANCE,
    NNF_FIXTURES,
    build_exchange_portfolio_response,
    build_system_info_data,
    build_update_local_database,
)
from trading_platform.gateways.nnf.protocol.codec import (
    NNFCodec,
    decode,
    encode,
    validate_chapter3_layout,
)
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    ExchangePortfolioRequestMessage,
    ExchangePortfolioResponseMessage,
    MarketStatus,
    PortfolioData,
    SystemInfoDataMessage,
    SystemInfoRequestMessage,
    UpdateLdbDataMessage,
    UpdateLdbHeaderMessage,
    UpdateLdbTrailerMessage,
    UpdateLocalDatabaseMessage,
)

codec = NNFCodec()


def _header(code: int, *, message_length: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=message_length)


class TestChapter3Layout:
    def test_validate_chapter3_layout_passes(self) -> None:
        validate_chapter3_layout()

    def test_system_info_request_is_44_bytes(self) -> None:
        assert len(NNF_FIXTURES["system_info_request"]) == 44

    def test_system_info_data_is_106_bytes(self) -> None:
        assert len(NNF_FIXTURES["system_info_data"]) == 106

    def test_portfolio_request_is_44_bytes(self) -> None:
        assert len(NNF_FIXTURES["exchange_portfolio_request"]) == 44

    def test_portfolio_response_is_329_bytes(self) -> None:
        assert len(NNF_FIXTURES["exchange_portfolio_response"]) == 329

    def test_update_local_database_is_82_bytes(self) -> None:
        assert len(NNF_FIXTURES["update_local_database"]) == 82

    def test_update_ldb_header_and_trailer_are_42_bytes(self) -> None:
        assert len(NNF_FIXTURES["update_ldb_header"]) == 42
        assert len(NNF_FIXTURES["update_ldb_trailer"]) == 42


class TestSystemInfo:
    def test_request_round_trip(self) -> None:
        message = SystemInfoRequestMessage(
            header=_header(1600, message_length=44),
            last_update_portfolio_time=12345,
        )
        raw = encode(message)
        assert raw[40:44] == bytes.fromhex("00003039")
        header, decoded = decode(raw)
        assert header.transaction_code == 1600
        assert type(decoded) is SystemInfoRequestMessage
        assert decoded.last_update_portfolio_time == 12345

    def test_data_round_trip(self) -> None:
        message = build_system_info_data()
        raw = encode(message)
        # Market status structs each occupy 8 bytes at offsets 40/48/56.
        assert raw[40:48] == struct.pack(">hhhh", 1, 1, 1, 1)
        # UpdatePortfolio (CHAR @64), MarketIndex (LONG @65).
        assert raw[64:65] == b"Y"
        assert raw[65:69] == bytes.fromhex("00000000")
        header, decoded = decode(raw)
        assert header.transaction_code == 1601
        assert type(decoded) is SystemInfoDataMessage
        assert decoded.board_lot_quantity == 75
        assert decoded.tick_size == 5
        assert decoded.maximum_gtc_days == 5
        assert decoded.market_status.normal == 1
        assert decoded.market_status.auction == 1

    def test_market_status_defaults_round_trip(self) -> None:
        message = SystemInfoDataMessage(header=_header(1601, message_length=106))
        raw = encode(message)
        assert raw[40:48] == struct.pack(">hhhh", 0, 0, 0, 0)
        header, decoded = decode(raw)
        assert isinstance(decoded, SystemInfoDataMessage)
        assert decoded.market_status == MarketStatus()


class TestExchangePortfolio:
    def test_request_round_trip(self) -> None:
        message = ExchangePortfolioRequestMessage(
            header=_header(1775, message_length=44),
            last_update_dt_time=999,
        )
        raw = encode(message)
        assert raw[40:44] == bytes.fromhex("000003e7")
        header, decoded = decode(raw)
        assert header.transaction_code == 1775
        assert type(decoded) is ExchangePortfolioRequestMessage
        assert decoded.last_update_dt_time == 999

    def test_response_round_trip(self) -> None:
        message = build_exchange_portfolio_response()
        raw = encode(message)
        # NoOfRecords (SHORT @40), MoreRecords (CHAR @42), Filler (CHAR @43).
        assert raw[40:42] == bytes.fromhex("0002")
        assert raw[42:43] == b"N"
        # First PORTFOLIO_DATA starts at offset 44: Portfolio CHAR[10] @0.
        assert raw[44:54] == b"DEF_PORT".ljust(10, b" ")
        assert raw[54:58] == bytes.fromhex("000003e9")
        header, decoded = decode(raw)
        assert header.transaction_code == 1776
        assert type(decoded) is ExchangePortfolioResponseMessage
        assert decoded.number_of_records == 2
        assert decoded.more_records == "N"
        assert decoded.records[0].portfolio == "DEF_PORT"
        assert decoded.records[0].token == 1001
        assert decoded.records[1].portfolio == "CUSTOM"

    def test_response_handles_full_15_records(self) -> None:
        message = ExchangePortfolioResponseMessage(
            header=_header(1776, message_length=329),
            number_of_records=15,
            records=[
                PortfolioData(
                    portfolio=f"P{i}",
                    token=i,
                    last_update_dt_time=0,
                    delete_flag="N",
                )
                for i in range(15)
            ],
        )
        # 40 (header) + 4 (counts) + 15 * 19 == 329.
        raw = encode(message)
        assert len(raw) == 329
        header, decoded = decode(raw)
        assert len(decoded.records) == 15

    def test_response_without_records(self) -> None:
        message = ExchangePortfolioResponseMessage(
            header=_header(1776, message_length=329),
            number_of_records=0,
        )
        raw = encode(message)
        assert len(raw) == 329
        header, decoded = decode(raw)
        assert decoded.records == []


class TestUpdateLocalDatabase:
    def test_request_round_trip(self) -> None:
        message = build_update_local_database()
        raw = encode(message)
        # Timestamps at offsets 40/44/48/52; market status structs at 58/66/74.
        assert raw[40:44] == bytes.fromhex("00000000")
        assert raw[58:66] == struct.pack(">hhhh", 1, 1, 1, 1)
        header, decoded = decode(raw)
        assert header.transaction_code == 7300
        assert type(decoded) is UpdateLocalDatabaseMessage
        assert decoded.request_for_open_orders == "N"
        assert decoded.pl_market_status.normal == 1

    def test_header_round_trip(self) -> None:
        message = UpdateLdbHeaderMessage(
            header=_header(7307, message_length=42),
            reserved="",
        )
        raw = encode(message)
        assert len(raw) == 42
        header, decoded = decode(raw)
        assert header.transaction_code == 7307
        assert type(decoded) is UpdateLdbHeaderMessage

    def test_data_record_round_trip(self) -> None:
        inner = encode(
            SystemInfoRequestMessage(
                header=_header(1600, message_length=44),
                last_update_portfolio_time=0,
            )
        )
        message = UpdateLdbDataMessage(
            header=_header(7304, message_length=40 + len(inner)),
            payload=inner,
        )
        raw = encode(message)
        assert len(raw) == 40 + len(inner)
        assert raw[40:] == inner
        header, decoded = decode(raw)
        assert header.transaction_code == 7304
        assert type(decoded) is UpdateLdbDataMessage
        assert decoded.payload == inner

    def test_trailer_round_trip(self) -> None:
        message = UpdateLdbTrailerMessage(
            header=_header(7308, message_length=42),
            reserved="",
        )
        raw = encode(message)
        assert len(raw) == 42
        header, decoded = decode(raw)
        assert header.transaction_code == 7308
        assert type(decoded) is UpdateLdbTrailerMessage


class TestChapter3Fixtures:
    def test_fixture_provenance(self) -> None:
        assert FIXTURE_PROVENANCE == "SPEC_DERIVED_SYNTHETIC"

    def test_fixture_keys_present(self) -> None:
        for key in (
            "system_info_request",
            "system_info_data",
            "exchange_portfolio_request",
            "exchange_portfolio_response",
            "update_local_database",
            "update_ldb_header",
            "update_ldb_data_record",
            "update_ldb_trailer",
        ):
            assert key in NNF_FIXTURES
