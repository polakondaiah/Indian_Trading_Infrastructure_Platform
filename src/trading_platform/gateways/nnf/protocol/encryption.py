"""AES-256-GCM transform for the NNF direct interface (spec Chapter 10).

The exchange proposes end-to-end encryption of interactive messages using
AES-256 in GCM mode with authentication. A 32-byte session key, a 16-byte
cryptographic IV (8 bytes static + 8 bytes dynamic) and a 12-byte additional
key are issued in the GR response message. After the (unencrypted)
``SECURE_BOX_REGISTRATION_REQUEST`` every message on the gateway connection is
encrypted and authenticated:

- the 16-byte checksum field of the direct-interface transport header carries
  the GCM authentication tag instead of an MD5 digest, and
- the message-data field carries the ciphertext (GCM is a stream cipher, so
  ciphertext length equals plaintext length).

The dynamic part of the IV is a message counter maintained separately for
encryption and decryption, so both peers can be driven from the same base
value issued in the GR response and still agree on per-message IVs.

This module implements the transform only; :class:`~.AesGcmTransform` is
``None`` by default everywhere in the transport stack, so non-encrypted
connections keep their MD5 checksum behaviour unchanged.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

if TYPE_CHECKING:
    from trading_platform.gateways.nnf.protocol.messages import GrResponseMessage

#: Size of the AES-256 session key in bytes.
KEY_LEN = 32
#: Size of the full GCM IV in bytes (8 static + 8 dynamic).
GCM_IV_LEN = 16
#: Size of the additional authenticated data (AAD) in bytes.
AAD_LEN = 12
#: Size of the GCM authentication tag in bytes.
GCM_TAG_LEN = 16

#: Format used to pack the dynamic (message counter) part of the IV.
_DYNAMIC_FORMAT = struct.Struct(">Q")


class DecryptionError(Exception):
    """Raised when the GCM authentication tag does not verify."""


@dataclass
class AesGcmTransform:
    """AES-256-GCM encryption/decryption transform for interactive messages.

    Wraps the ``cryptography`` AES-GCM primitive with the NNF dynamic-IV
    bookkeeping: encryption and decryption each carry their own message
    counter initialised from the ``dynamic_iv`` value issued in the GR
    response. The counter is incremented before every operation, yielding a
    unique 16-byte IV ``static_iv || dynamic`` per message.

    The 12-byte ``aad`` (the additional key from the GR response) is bound to
    every ciphertext, so a tag that verifies proves the message was produced
    by a peer holding the same session key *and* the same additional key.
    """

    key: bytes
    static_iv: bytes
    aad: bytes = b"\x00" * AAD_LEN
    dynamic_iv: int = 0
    _enc_counter: int = field(default=0, init=False, repr=False)
    _dec_counter: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        if len(self.key) != KEY_LEN:
            raise ValueError(
                f"AES-256 session key must be {KEY_LEN} bytes, got {len(self.key)}"
            )
        if len(self.static_iv) != 8:
            raise ValueError(
                f"static IV must be 8 bytes, got {len(self.static_iv)}"
            )
        if len(self.aad) != AAD_LEN:
            raise ValueError(
                f"additional key (AAD) must be {AAD_LEN} bytes, got {len(self.aad)}"
            )
        self._enc_counter = self.dynamic_iv
        self._dec_counter = self.dynamic_iv

    def _iv(self, counter: int) -> bytes:
        return self.static_iv + _DYNAMIC_FORMAT.pack(counter)

    def encrypt(self, message_data: bytes) -> tuple[bytes, bytes]:
        """Encrypt ``message_data``, returning ``(ciphertext, tag)``.

        The tag is placed in the transport-header checksum slot by the
        framing layer; ``ciphertext`` length equals the plaintext length.
        """
        self._enc_counter += 1
        ciphertext = AESGCM(self.key).encrypt(
            self._iv(self._enc_counter), message_data, self.aad
        )
        return ciphertext[:-GCM_TAG_LEN], ciphertext[-GCM_TAG_LEN:]

    def decrypt(self, ciphertext: bytes, tag: bytes) -> bytes:
        """Authenticate and decrypt ``ciphertext`` using ``tag``.

        Raises :class:`DecryptionError` when the tag does not verify (the
        framing layer maps this to :class:`~.FrameChecksumError`, matching
        the spec's 19031 disconnect behaviour).
        """
        self._dec_counter += 1
        try:
            return AESGCM(self.key).decrypt(
                self._iv(self._dec_counter), ciphertext + tag, self.aad
            )
        except InvalidTag as exc:
            raise DecryptionError("GCM authentication tag mismatch") from exc


def derive_aes_gcm_transform(gr_response: GrResponseMessage) -> AesGcmTransform:
    """Build the Chapter 10 transform from a new-encryption GR response.

    The GR response (136-byte layout) carries the AES-256 key, the 8-byte
    static IV, the 8-byte dynamic IV (initial message counter) and the 12-byte
    additional key (AAD). Each string field is encoded with latin-1 to recover
    the exact byte values carried on the wire; both peers derive the same
    transform from the same GR response, so their per-message IVs agree.
    """
    return AesGcmTransform(
        key=gr_response.cryptographic_key.encode("latin-1"),
        static_iv=gr_response.static_cryptographic_iv.encode("latin-1"),
        aad=gr_response.cryptographic_additional_key.encode("latin-1"),
        dynamic_iv=gr_response.dynamic_cryptographic_iv,
    )