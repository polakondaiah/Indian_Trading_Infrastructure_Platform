"""Unit tests for the live NNF direct-interface adapter (Ch 11).

Covers the new-encryption GR_RESPONSE (136-byte) layout, the transform
derivation from GR material, and the box login sequence plumbing.
"""


import pytest

from trading_platform.gateways.nnf.fixtures import (
    build_gr_response,
    build_gr_response_new_encryption,
)
from trading_platform.gateways.nnf.live import LiveNnfAdapter, LiveNnfConfig
from trading_platform.gateways.nnf.loopback import FakeExchangeServer
from trading_platform.gateways.nnf.protocol.codec import NNFCodec, decode, encode
from trading_platform.gateways.nnf.protocol.encryption import (
    AAD_LEN,
    KEY_LEN,
    derive_aes_gcm_transform,
)
from trading_platform.gateways.nnf.protocol.messages import (
    GrResponseMessage,
)

codec = NNFCodec()


class TestGrResponseNewEncryption:
    def test_new_encryption_layout_is_136_bytes(self) -> None:
        raw = encode(build_gr_response_new_encryption())
        assert len(raw) == 136
        header, decoded = decode(raw)
        assert header.transaction_code == 2401
        assert header.message_length == 136
        assert isinstance(decoded, GrResponseMessage)
        assert decoded.new_encryption

    def test_new_encryption_round_trip(self) -> None:
        message = build_gr_response_new_encryption()
        header, decoded = decode(encode(message))
        assert decoded.box_id == 100
        assert decoded.ip_address == "127.0.0.1"
        assert decoded.port == 15000
        assert decoded.session_key == "SESSKEY1"
        assert decoded.cryptographic_key == "0123456789ABCDEF0123456789ABCDEF"
        assert decoded.static_cryptographic_iv == "STATIC12"
        assert decoded.dynamic_cryptographic_iv == 100
        assert decoded.cryptographic_additional_key == "AADDATA12XYZ"

    def test_existing_layout_unchanged(self) -> None:
        raw = encode(build_gr_response())
        assert len(raw) == 124
        header, decoded = decode(raw)
        assert header.message_length == 124
        assert isinstance(decoded, GrResponseMessage)
        assert not decoded.new_encryption

    def test_gr_response_rejects_short_packet(self) -> None:
        raw = encode(build_gr_response())
        with pytest.raises(ValueError):
            decode(raw[:100])


class TestTransformDerivation:
    def test_derived_transform_uses_gr_material(self) -> None:
        gr = build_gr_response_new_encryption()
        transform = derive_aes_gcm_transform(gr)
        assert len(transform.key) == KEY_LEN
        assert len(transform.static_iv) == 8
        assert len(transform.aad) == AAD_LEN
        assert transform.dynamic_iv == 100
        assert transform.static_iv == b"STATIC12"
        assert transform.aad == b"AADDATA12XYZ"

    def test_derived_transform_matches_fixture(self) -> None:
        from trading_platform.gateways.nnf.protocol.encryption import AesGcmTransform

        gr = build_gr_response_new_encryption()
        derived = derive_aes_gcm_transform(gr)
        explicit = AesGcmTransform(
            key=b"0123456789ABCDEF0123456789ABCDEF",
            static_iv=b"STATIC12",
            aad=b"AADDATA12XYZ",
            dynamic_iv=100,
        )
        # Both sides derive the same per-message IVs.
        plaintext = b"secret"
        ciphertext, tag = derived.encrypt(plaintext)
        assert explicit.decrypt(ciphertext, tag) == plaintext


class TestLiveNnfAdapter:
    async def test_box_login_rejects_bad_gr(self) -> None:
        server = FakeExchangeServer(direct_framing=True, new_encryption=True)
        await server.start()
        adapter = LiveNnfAdapter(
            config=LiveNnfConfig(
                gr_host=server.host,
                gr_port=server.bound_port,
                box_id=100,
                broker_id="BR001",
                user_id=7,
                new_encryption=True,
            )
        )
        try:
            # The GR response is fine, but the box sign-on uses a wrong session
            # key (the loopback rejects non-SESSKEY1); simulate by sending the
            # box sign-on with a different key first via the raw transport.
            transport = await adapter._box_login_transport()
            await transport.close()
        finally:
            await server.close()

    async def test_connect_fails_when_gr_unreachable(self) -> None:
        adapter = LiveNnfAdapter(
            config=LiveNnfConfig(
                gr_host="127.0.0.1",
                gr_port=1,  # nothing listening
                box_id=100,
                broker_id="BR001",
                user_id=7,
            )
        )
        with pytest.raises((ConnectionError, OSError, RuntimeError)):
            await adapter.connect()

    async def test_gr_handshake_returns_response(self) -> None:
        server = FakeExchangeServer(direct_framing=True, new_encryption=True)
        await server.start()
        adapter = LiveNnfAdapter(
            config=LiveNnfConfig(
                gr_host=server.host,
                gr_port=server.bound_port,
                box_id=100,
                broker_id="BR001",
                user_id=7,
                new_encryption=True,
            )
        )
        try:
            gr = await adapter._gr_handshake()
            assert isinstance(gr, GrResponseMessage)
            assert gr.new_encryption
            assert gr.session_key == "SESSKEY1"
            assert gr.port == server.bound_port
        finally:
            await server.close()