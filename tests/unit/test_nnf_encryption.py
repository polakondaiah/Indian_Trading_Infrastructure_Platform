"""Unit tests for the Chapter 10 AES-GCM encryption transform and framing.

Covers the AES-256-GCM transform bookkeeping (dynamic IV counters, tag
authentication, key/IV/AAD size validation) and the pluggable framing path
that carries the GCM tag in the transport-header checksum slot.
"""

import hashlib

import pytest

from trading_platform.gateways.nnf.protocol.encryption import (
    AAD_LEN,
    GCM_IV_LEN,
    GCM_TAG_LEN,
    KEY_LEN,
    AesGcmTransform,
    DecryptionError,
)
from trading_platform.gateways.nnf.protocol.framing import (
    DIRECT_FRAME_HEADER_SIZE,
    FrameChecksumError,
    build_direct_frame,
    compute_checksum,
    parse_direct_frame,
)


def make_transform(dynamic_iv: int = 100) -> AesGcmTransform:
    return AesGcmTransform(
        key=bytes(range(KEY_LEN)),
        static_iv=b"STATIC12",
        aad=b"AADDATA12XYZ",
        dynamic_iv=dynamic_iv,
    )


class TestAesGcmTransform:
    def test_sizes(self) -> None:
        assert KEY_LEN == 32
        assert GCM_IV_LEN == 16
        assert AAD_LEN == 12
        assert GCM_TAG_LEN == 16

    def test_encrypt_returns_tag_and_ciphertext(self) -> None:
        transform = make_transform()
        ciphertext, tag = transform.encrypt(b"hello world")
        assert len(tag) == GCM_TAG_LEN
        # GCM is a stream cipher: ciphertext length equals plaintext length.
        assert len(ciphertext) == len(b"hello world")

    def test_round_trip(self) -> None:
        transform = make_transform()
        ciphertext, tag = transform.encrypt(b"payload-data")
        assert transform.decrypt(ciphertext, tag) == b"payload-data"

    def test_round_trip_multiple_messages_use_unique_ivs(self) -> None:
        transform = make_transform()
        c1, t1 = transform.encrypt(b"msg-one")
        c2, t2 = transform.encrypt(b"msg-two")
        assert (c1, t1) != (c2, t2)
        assert transform.decrypt(c1, t1) == b"msg-one"
        assert transform.decrypt(c2, t2) == b"msg-two"

    def test_peers_starting_from_same_base_agree(self) -> None:
        # Client encrypts with its transform; the server decrypts with a
        # separate transform initialised from the same GR-response base.
        client = make_transform()
        server = make_transform()
        ciphertext, tag = client.encrypt(b"cross-peer")
        assert server.decrypt(ciphertext, tag) == b"cross-peer"

    def test_decrypt_rejects_wrong_tag(self) -> None:
        transform = make_transform()
        ciphertext, tag = transform.encrypt(b"secret")
        bad_tag = bytes([tag[0] ^ 0xFF]) + tag[1:]
        with pytest.raises(DecryptionError):
            transform.decrypt(ciphertext, bad_tag)

    def test_decrypt_rejects_wrong_key(self) -> None:
        ciphertext, tag = make_transform().encrypt(b"secret")
        other = AesGcmTransform(
            key=bytes(reversed(range(KEY_LEN))),
            static_iv=b"STATIC12",
            aad=b"AADDATA12XYZ",
            dynamic_iv=100,
        )
        with pytest.raises(DecryptionError):
            other.decrypt(ciphertext, tag)

    def test_decrypt_rejects_wrong_aad(self) -> None:
        ciphertext, tag = make_transform().encrypt(b"secret")
        other = AesGcmTransform(
            key=bytes(range(KEY_LEN)),
            static_iv=b"STATIC12",
            aad=b"DIFFERENT99A",
            dynamic_iv=100,
        )
        with pytest.raises(DecryptionError):
            other.decrypt(ciphertext, tag)

    def test_decrypt_rejects_wrong_static_iv(self) -> None:
        ciphertext, tag = make_transform().encrypt(b"secret")
        other = AesGcmTransform(
            key=bytes(range(KEY_LEN)),
            static_iv=b"OTHERIV2",
            aad=b"AADDATA12XYZ",
            dynamic_iv=100,
        )
        with pytest.raises(DecryptionError):
            other.decrypt(ciphertext, tag)

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"key": b"short"},
            {"static_iv": b"short"},
            {"aad": b"short"},
        ],
    )
    def test_invalid_material_rejected(self, kwargs: dict) -> None:
        params = {
            "key": bytes(range(KEY_LEN)),
            "static_iv": b"STATIC12",
            "aad": b"AADDATA12XY",
        }
        params.update(kwargs)
        with pytest.raises(ValueError):
            AesGcmTransform(**params)


class TestEncryptedFraming:
    def test_plain_mode_uses_md5(self) -> None:
        frame = build_direct_frame(b"payload-data", sequence=7)
        assert frame[6:22] == hashlib.md5(b"payload-data").digest()

    def test_encrypted_frame_carries_tag_in_checksum_slot(self) -> None:
        transform = make_transform()
        frame = build_direct_frame(b"payload-data", sequence=7, transform=transform)
        assert len(frame) == DIRECT_FRAME_HEADER_SIZE + len(b"payload-data")
        tag = frame[6:22]
        ciphertext = frame[22:]
        # The tag slot is not the MD5 digest of the (now ciphertext) body.
        assert tag != compute_checksum(ciphertext)
        assert transform.decrypt(ciphertext, tag) == b"payload-data"

    def test_encrypted_frame_round_trip(self) -> None:
        transform = make_transform()
        frame = build_direct_frame(b"payload-data", sequence=7, transform=transform)
        sequence, message_data = parse_direct_frame(frame, transform=transform)
        assert sequence == 7
        assert message_data == b"payload-data"

    def test_encrypted_frame_rejects_tampered_ciphertext(self) -> None:
        transform = make_transform()
        frame = bytearray(
            build_direct_frame(b"payload-data", sequence=7, transform=transform)
        )
        frame[-1] ^= 0xFF
        with pytest.raises(FrameChecksumError):
            parse_direct_frame(bytes(frame), transform=transform)

    def test_encrypted_frame_rejects_decryption_with_wrong_transform(self) -> None:
        frame = build_direct_frame(
            b"payload-data", sequence=7, transform=make_transform()
        )
        with pytest.raises(FrameChecksumError):
            parse_direct_frame(frame, transform=make_transform(dynamic_iv=200))

    def test_plain_mode_still_verifies_without_transform(self) -> None:
        frame = build_direct_frame(b"payload-data", sequence=7)
        sequence, message_data = parse_direct_frame(frame)
        assert sequence == 7
        assert message_data == b"payload-data"

    def test_mismatched_modes_rejected(self) -> None:
        # A plain MD5 frame must not decrypt via a transform.
        plain = build_direct_frame(b"payload-data", sequence=7)
        with pytest.raises(FrameChecksumError):
            parse_direct_frame(plain, transform=make_transform())