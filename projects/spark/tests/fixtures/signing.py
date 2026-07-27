"""A minisign signer, so the signature tests verify real signatures.

Signing here rather than checking in a fixed ``.minisig`` file. A checked-in signature can only
ever be tested against the exact bytes it was made for, so every test that wants to sign a
*modified* manifest — which is most of them — would have to assert a failure instead. Holding
the private key in the test process means the suite can produce a valid signature for any
document and then break exactly one thing about it.

The format is the one :mod:`spark.models.signing` documents. This module writes it; that one
reads it. Neither shares code with the other, which is what makes the test meaningful.
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from typing import Final

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from spark.common.result import unwrap
from spark.models.signing import (
    ALG_LEGACY,
    ALG_PREHASHED,
    MinisignVerifier,
    PublicKey,
    parse_public_key,
)

DEFAULT_KEY_ID: Final = b"\x01\x02\x03\x04\x05\x06\x07\x08"
TRUSTED_COMMENT: Final = "timestamp:0\tfile:model.yaml"


@dataclass(frozen=True)
class Signer:
    """A keypair plus the two encodings the runtime consumes."""

    private: Ed25519PrivateKey
    key_id: bytes = DEFAULT_KEY_ID

    @classmethod
    def generate(cls, *, key_id: bytes = DEFAULT_KEY_ID) -> Signer:
        return cls(private=Ed25519PrivateKey.generate(), key_id=key_id)

    def public_key_file(self) -> str:
        """The ``minisign.pub`` form: a comment line and one base64 blob."""
        raw = self.private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        blob = ALG_LEGACY + self.key_id + raw
        return f"untrusted comment: spark test key\n{_b64(blob)}\n"

    def public_key(self) -> PublicKey:
        return unwrap(parse_public_key(self.public_key_file()))

    def verifier(self) -> MinisignVerifier:
        return MinisignVerifier((self.public_key(),))

    def sign(
        self,
        message: bytes,
        *,
        prehashed: bool = True,
        trusted_comment: str = TRUSTED_COMMENT,
        corrupt_signature: bool = False,
        corrupt_global: bool = False,
    ) -> bytes:
        """A ``.minisig`` file for ``message``.

        ``prehashed`` selects the ``ED`` form, which is what current minisign emits; the
        ``Ed`` form is kept because the verifier accepts it and an accepted format that is
        never exercised is an untested branch.
        """
        algorithm = ALG_PREHASHED if prehashed else ALG_LEGACY
        signed = _blake2b(message) if prehashed else message
        signature = self.private.sign(signed)
        if corrupt_signature:
            signature = _flip(signature)
        blob = algorithm + self.key_id + signature
        # The global signature covers signature || trusted comment, which is what makes the
        # comment trustworthy. Corrupting it is how a test states "the file is authentic and
        # its description has been rewritten".
        global_sig = self.private.sign(signature + trusted_comment.encode("utf-8"))
        if corrupt_global:
            global_sig = _flip(global_sig)
        lines = (
            "untrusted comment: signature from spark test",
            _b64(blob),
            f"trusted comment: {trusted_comment}",
            _b64(global_sig),
        )
        return ("\n".join(lines) + "\n").encode("utf-8")


def _blake2b(message: bytes) -> bytes:
    return hashlib.blake2b(message, digest_size=64).digest()


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _flip(raw: bytes) -> bytes:
    """One bit, in the last byte. A signature that differs everywhere proves less: it could
    be caught by a length check rather than by verification."""
    return raw[:-1] + bytes([raw[-1] ^ 0x01])
