"""Unit tests for Chapter 9 broadcast master-data and status structures.

Covers security master (7305), instrument master (7324), participant master
(7306), security status (7320/7210), turnover limit (9010/9011), market
status VCT messages (6511/6521/6531/6571), general message broadcast (6501),
control message to trader (5295) and continuity message (5294). Expectations
derive from the NSE NNF v9.49 Chapter 9 / Chapter 12 tables.
"""

import pytest

from trading_platform.gateways.nnf.fixtures import (
    FIXTURE_PROVENANCE,
    NNF_FIXTURES,
    build_broadcast_cont,
    build_broadcast_vct,
    build_general_message_broadcast,
    build_instrument_master_update,
    build_participant_master_update,
    build_security_master_update,
    build_security_status_update,
    build_trader_interactive,
    build_turnover_exceeded,
)
from trading_platform.gateways.nnf.protocol.broadcast import (
    pack_broadcast_envelope,
    unpack_broadcast_envelope,
)
from trading_platform.gateways.nnf.protocol.codec import (
    NNFCodec,
    decode,
    decode_broadcast,
    encode,
    validate_master_data_layout,
)
from trading_platform.gateways.nnf.protocol.messages import (
    BCAST_HEADER,
    BroadcastContMessage,
    BroadcastTurnoverExceededMessage,
    BroadcastVctMessage,
    GeneralMessageBroadcastMessage,
    InstrumentMasterUpdateMessage,
    ParticipantMasterUpdateMessage,
    SecurityMasterUpdateMessage,
    SecurityStatusUpdateMessage,
    TokenAndEligibility,
    TraderInteractiveMessage,
)

codec = NNFCodec()


def _bcast_header(code: int, length: int) -> BCAST_HEADER:
    return BCAST_HEADER(transaction_code=code, message_length=length)


class TestMasterDataLayout:
    def test_validate_master_data_layout_passes(self) -> None:
        validate_master_data_layout()

    @pytest.mark.parametrize(
        ("key", "size"),
        [
            ("bcast_security_master_update", 298),
            ("bcast_instrument_master_update", 80),
            ("bcast_participant_master_update", 84),
            ("bcast_security_status_update", 462),
            ("bcast_turnover_exceeded", 98),
            ("bcast_vct", 320),
            ("bcast_general_message", 320),
            ("trader_interactive", 290),
            ("bcast_cont", 244),
        ],
    )
    def test_fixture_lengths(self, key: str, size: int) -> None:
        assert len(NNF_FIXTURES[key]) == size


class TestSecurityMaster:
    def test_round_trip(self) -> None:
        message = build_security_master_update()
        raw = encode(message)
        # Token (LONG @40), SEC_INFO starts @44, Name (CHAR[25] @150).
        assert raw[40:44] == bytes.fromhex("0001e240")
        assert raw[44:50] == b"OPTIDX"
        assert raw[150:175] == b"NIFTY 12000 CE".ljust(25, b" ")
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 7305
        assert type(decoded) is SecurityMasterUpdateMessage
        assert decoded.token == 123456
        assert decoded.sec_info.instrument_name == "OPTIDX"
        assert decoded.sec_info.option_type == "CE"
        assert decoded.tick_size == 5
        assert decoded.base_price == 12000

    def test_defaults_round_trip(self) -> None:
        message = SecurityMasterUpdateMessage(header=_bcast_header(7305, 298))
        raw = encode(message)
        assert len(raw) == 298
        header, decoded = decode_broadcast(raw)
        assert decoded.sec_info.symbol == ""


class TestInstrumentMaster:
    def test_round_trip(self) -> None:
        message = build_instrument_master_update()
        raw = encode(message)
        # InstrumentId (SHORT @40), InstrumentName (CHAR[6] @42).
        assert raw[40:42] == bytes.fromhex("0001")
        assert raw[42:48] == b"OPTIDX"
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 7324
        assert type(decoded) is InstrumentMasterUpdateMessage
        assert decoded.instrument_id == 1
        assert decoded.instrument_description == "OPTIONS ON INDEX"
        assert decoded.delete_flag == "N"


class TestParticipantMaster:
    def test_round_trip(self) -> None:
        message = build_participant_master_update()
        raw = encode(message)
        # ParticipantId (CHAR[12] @40), Status (CHAR @77), UpdateTime (LONG @78).
        assert raw[40:52] == b"PART001".ljust(12, b" ")
        assert raw[77:78] == b"A"
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 7306
        assert type(decoded) is ParticipantMasterUpdateMessage
        assert decoded.participant_id == "PART001"
        assert decoded.participant_status == "A"


class TestSecurityStatus:
    def test_round_trip(self) -> None:
        message = build_security_status_update()
        raw = encode(message)
        # NoOfRecords (SHORT @40), first TOKEN_AND_ELIGIBILITY @42.
        assert raw[40:42] == bytes.fromhex("0002")
        assert raw[42:46] == bytes.fromhex("0001e240")
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 7320
        assert type(decoded) is SecurityStatusUpdateMessage
        assert decoded.number_of_records == 2
        assert decoded.records[0].token == 123456
        assert decoded.records[0].statuses == [1, 1, 1, 1]
        assert decoded.records[1].statuses == [2, 2, 2, 2]

    def test_preopen_transcode_shares_layout(self) -> None:
        message = SecurityStatusUpdateMessage(
            header=_bcast_header(7210, 462),
            number_of_records=1,
            records=[TokenAndEligibility(token=5, statuses=[1, 1, 1, 1])],
        )
        raw = encode(message)
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 7210
        assert decoded.records[0].token == 5

    def test_full_35_records(self) -> None:
        message = SecurityStatusUpdateMessage(
            header=_bcast_header(7320, 462),
            number_of_records=35,
            records=[
                TokenAndEligibility(token=i, statuses=[1, 1, 1, 1]) for i in range(35)
            ],
        )
        raw = encode(message)
        assert len(raw) == 462
        header, decoded = decode_broadcast(raw)
        assert len(decoded.records) == 35


class TestTurnoverExceeded:
    def test_round_trip(self) -> None:
        message = build_turnover_exceeded()
        raw = encode(message)
        # BrokerCode (CHAR[5] @40), WarningType (SHORT @50).
        assert raw[40:45] == b"BR001"
        assert raw[50:52] == bytes.fromhex("0002")
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 9010
        assert type(decoded) is BroadcastTurnoverExceededMessage
        assert decoded.broker_code == "BR001"
        assert decoded.warning_type == 2
        assert decoded.trade_number == 42

    def test_reactivated_transcode(self) -> None:
        message = BroadcastTurnoverExceededMessage(
            header=_bcast_header(9011, 98),
            broker_code="BR001",
            warning_type=0,
        )
        raw = encode(message)
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 9011
        assert decoded.broker_code == "BR001"


class TestBroadcastVct:
    @pytest.mark.parametrize(
        "code",
        [6511, 6521, 6531, 6571],
    )
    def test_market_status_transcodes_round_trip(self, code: int) -> None:
        message = BroadcastVctMessage(
            header=_bcast_header(code, 320),
            token=123456,
            market_type=1,
            broadcast_message_length=5,
            broadcast_message="OPEN",
        )
        raw = encode(message)
        assert len(raw) == 320
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == code
        assert type(decoded) is BroadcastVctMessage
        assert decoded.market_type == 1
        assert decoded.broadcast_message == "OPEN"

    def test_round_trip(self) -> None:
        message = build_broadcast_vct()
        raw = encode(message)
        assert raw[80:100] == b"MARKET OPEN NOW".ljust(239, b" ")[:20]
        header, decoded = decode_broadcast(raw)
        assert decoded.broadcast_message == "MARKET OPEN NOW"


class TestGeneralMessageBroadcast:
    def test_round_trip(self) -> None:
        message = build_general_message_broadcast()
        raw = encode(message)
        # ActionCode (CHAR[3] @47), BroadcastMessage (CHAR[239] @80).
        assert raw[47:50] == b"MWL"
        assert raw[80:100] == b"OI LIMIT ALERT".ljust(239, b" ")[:20]
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 6501
        assert type(decoded) is GeneralMessageBroadcastMessage
        assert decoded.action_code == "MWL"
        assert decoded.broadcast_message == "OI LIMIT ALERT"


class TestTraderInteractive:
    def test_round_trip(self) -> None:
        message = build_trader_interactive()
        raw = encode(message)
        assert len(raw) == 290
        header, decoded = decode(raw)
        assert header.transaction_code == 5295
        assert type(decoded) is TraderInteractiveMessage
        assert decoded.trader_id == 7
        assert decoded.broadcast_message == "WELCOME TO NSE"


class TestBroadcastCont:
    def test_round_trip(self) -> None:
        message = build_broadcast_cont()
        raw = encode(message)
        # StreamNumber (SHORT @40), Status (SHORT @42).
        assert raw[40:42] == bytes.fromhex("0001")
        assert raw[42:44] == bytes.fromhex("0001")
        header, decoded = decode_broadcast(raw)
        assert header.transaction_code == 5294
        assert type(decoded) is BroadcastContMessage
        assert decoded.stream_number == 1
        assert decoded.status == 1


class TestMasterDataInEnvelope:
    def test_master_data_wraps_in_bcast_pack_data(self) -> None:
        raw = encode(build_security_master_update())
        envelope = pack_broadcast_envelope([raw], net_id="2")
        _net_id, packets = unpack_broadcast_envelope(envelope)
        header, message = decode_broadcast(packets[0])
        assert isinstance(message, SecurityMasterUpdateMessage)
        assert message.token == 123456


class TestMasterDataFixtures:
    def test_fixture_provenance(self) -> None:
        assert FIXTURE_PROVENANCE == "SPEC_DERIVED_SYNTHETIC"

    def test_fixture_keys_present(self) -> None:
        for key in (
            "bcast_security_master_update",
            "bcast_instrument_master_update",
            "bcast_participant_master_update",
            "bcast_security_status_update",
            "bcast_turnover_exceeded",
            "bcast_vct",
            "bcast_general_message",
            "trader_interactive",
            "bcast_cont",
        ):
            assert key in NNF_FIXTURES
