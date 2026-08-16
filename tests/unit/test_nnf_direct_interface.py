"""Unit tests for the Chapter 11 direct-interface login sequence.

Covers GR_REQUEST/GR_RESPONSE (2400/2401), SECURE_BOX_REGISTRATION
(23008/23009), BOX_SIGN_ON (23000/23001) and BOX_SIGN_OFF (20322). All
expectations derive from the NSE NNF v9.49 Chapter 11 tables.
"""

import pytest

from trading_platform.gateways.nnf.fixtures import (
    FIXTURE_PROVENANCE,
    NNF_FIXTURES,
    build_box_sign_off,
    build_box_sign_on_request,
    build_box_sign_on_response,
    build_gr_request,
    build_gr_response,
    build_secure_box_registration_request,
    build_secure_box_registration_response,
)
from trading_platform.gateways.nnf.protocol.codec import (
    NNFCodec,
    decode,
    encode,
    validate_direct_interface_layout,
)
from trading_platform.gateways.nnf.protocol.messages import (
    MESSAGE_HEADER,
    BoxSignOffMessage,
    BoxSignOnRequestMessage,
    BoxSignOnResponseMessage,
    GrRequestMessage,
    GrResponseMessage,
    SecureBoxRegistrationRequestMessage,
    SecureBoxRegistrationResponseMessage,
)

codec = NNFCodec()


def _header(code: int, *, message_length: int) -> MESSAGE_HEADER:
    return MESSAGE_HEADER(transaction_code=code, message_length=message_length)


class TestDirectInterfaceLayout:
    def test_validate_direct_interface_layout_passes(self) -> None:
        validate_direct_interface_layout()

    def test_gr_request_is_48_bytes(self) -> None:
        raw = encode(build_gr_request())
        assert len(raw) == 48

    def test_gr_response_is_124_bytes(self) -> None:
        raw = encode(build_gr_response())
        assert len(raw) == 124

    def test_secure_box_request_is_42_bytes(self) -> None:
        raw = encode(build_secure_box_registration_request())
        assert len(raw) == 42

    def test_secure_box_response_is_40_bytes(self) -> None:
        raw = encode(build_secure_box_registration_response())
        assert len(raw) == 40

    def test_box_sign_on_request_is_60_bytes(self) -> None:
        raw = encode(build_box_sign_on_request())
        assert len(raw) == 60

    def test_box_sign_on_response_is_52_bytes(self) -> None:
        raw = encode(build_box_sign_on_response())
        assert len(raw) == 52

    def test_box_sign_off_is_42_bytes(self) -> None:
        raw = encode(build_box_sign_off())
        assert len(raw) == 42


class TestGrRequestResponse:
    def test_gr_request_round_trip(self) -> None:
        message = GrRequestMessage(
            header=_header(2400, message_length=48),
            box_id=100,
            broker_id="BR001",
        )
        raw = encode(message)
        # BoxID (SHORT @40), BrokerID (CHAR[5] @42).
        assert raw[40:42] == bytes.fromhex("0064")
        assert raw[42:47] == b"BR001"
        header, decoded = decode(raw)
        assert header.transaction_code == 2400
        assert type(decoded) is GrRequestMessage
        assert decoded.box_id == 100
        assert decoded.broker_id == "BR001"

    def test_gr_response_round_trip(self) -> None:
        message = build_gr_response()
        raw = encode(message)
        # IPAddress (CHAR[16] @48), Port (LONG @64), SessionKey (CHAR[8] @68).
        assert raw[48:64] == b"127.0.0.1".ljust(16, b" ")
        assert raw[64:68] == bytes.fromhex("00003a98")
        assert raw[68:76] == b"SESSKEY1"
        header, decoded = decode(raw)
        assert header.transaction_code == 2401
        assert type(decoded) is GrResponseMessage
        assert decoded.port == 15000
        assert decoded.session_key == "SESSKEY1"
        assert decoded.cryptographic_iv == "0123456789ABCDEF"

    def test_gr_response_blank_values(self) -> None:
        message = GrResponseMessage(header=_header(2401, message_length=124))
        raw = encode(message)
        assert raw[42:47] == b" " * 5
        assert raw[48:64] == b" " * 16
        assert raw[68:76] == b" " * 8


class TestSecureBoxRegistration:
    def test_request_round_trip(self) -> None:
        message = SecureBoxRegistrationRequestMessage(
            header=_header(23008, message_length=42),
            box_id=100,
        )
        raw = encode(message)
        assert raw[40:42] == bytes.fromhex("0064")
        header, decoded = decode(raw)
        assert header.transaction_code == 23008
        assert type(decoded) is SecureBoxRegistrationRequestMessage
        assert decoded.box_id == 100

    def test_response_round_trip(self) -> None:
        message = SecureBoxRegistrationResponseMessage(
            header=_header(23009, message_length=40)
        )
        raw = encode(message)
        assert len(raw) == 40
        header, decoded = decode(raw)
        assert header.transaction_code == 23009
        assert type(decoded) is SecureBoxRegistrationResponseMessage


class TestBoxSignOnOff:
    def test_box_sign_on_request_round_trip(self) -> None:
        message = build_box_sign_on_request()
        raw = encode(message)
        # BoxId (SHORT @40), BrokerId (CHAR[5] @42), SessionKey (CHAR[8] @52).
        assert raw[40:42] == bytes.fromhex("0064")
        assert raw[42:47] == b"BR001"
        assert raw[52:60] == b"SESSKEY1"
        header, decoded = decode(raw)
        assert header.transaction_code == 23000
        assert type(decoded) is BoxSignOnRequestMessage
        assert decoded.box_id == 100
        assert decoded.session_key == "SESSKEY1"

    def test_box_sign_on_response_round_trip(self) -> None:
        message = build_box_sign_on_response()
        raw = encode(message)
        header, decoded = decode(raw)
        assert header.transaction_code == 23001
        assert type(decoded) is BoxSignOnResponseMessage
        assert decoded.box_id == 100

    def test_box_sign_off_round_trip(self) -> None:
        message = build_box_sign_off()
        raw = encode(message)
        assert raw[40:42] == bytes.fromhex("0064")
        header, decoded = decode(raw)
        assert header.transaction_code == 20322
        assert type(decoded) is BoxSignOffMessage
        assert decoded.box_id == 100

    def test_unsupported_lengths_rejected(self) -> None:
        with pytest.raises(ValueError):
            codec.decode(b"\x00" * 20)


class TestDirectInterfaceFixtures:
    def test_fixture_provenance(self) -> None:
        assert FIXTURE_PROVENANCE == "SPEC_DERIVED_SYNTHETIC"

    def test_fixture_keys_present(self) -> None:
        for key in (
            "gr_request",
            "gr_response",
            "secure_box_registration_request",
            "secure_box_registration_response",
            "box_sign_on_request",
            "box_sign_on_response",
            "box_sign_off",
        ):
            assert key in NNF_FIXTURES

    def test_fixture_lengths(self) -> None:
        assert len(NNF_FIXTURES["gr_request"]) == 48
        assert len(NNF_FIXTURES["gr_response"]) == 124
        assert len(NNF_FIXTURES["secure_box_registration_request"]) == 42
        assert len(NNF_FIXTURES["secure_box_registration_response"]) == 40
        assert len(NNF_FIXTURES["box_sign_on_request"]) == 60
        assert len(NNF_FIXTURES["box_sign_on_response"]) == 52
        assert len(NNF_FIXTURES["box_sign_off"]) == 42
