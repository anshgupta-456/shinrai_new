"""Minisign verification: whether an artifact on the mount is one we published.

The registry reads a directory. Anything that can write to that directory can otherwise
introduce a model, and a manifest is a memory-safety input — the whole point of the strictness
in :mod:`spark.models.manifest` is that its numbers govern how many bytes a foreign process is
granted. Validating the *shape* of a document while accepting it from anywhere would be
checking the spelling of an instruction without asking who wrote it.

Minisign rather than a homegrown scheme, for the ordinary reason: it is a small, specified
format that operators already have a tool for, so signing is a real step in a real release
process rather than a function only this codebase can call. And ed25519 verification comes
from ``cryptography``; nothing in this module implements arithmetic on a curve.

The format (`jedisct1/minisign`), for the reader who should not have to go and find it:

    untrusted comment: <text>
    base64( algorithm[2] || key_id[8] || signature[64] )
    trusted comment: <text>
    base64( global_signature[64] )

``algorithm`` is ``Ed`` for a signature over the raw file, or ``ED`` for one over its
BLAKE2b-512 hash. The *global* signature covers the first signature concatenated with the
trusted comment, which is what makes the trusted comment trustworthy — a verifier that skips
it has verified the file while letting an attacker rewrite the human-readable description of
what the file is. This module checks it.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final, Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from spark.common.errors import ConfigurationError
from spark.common.result import Err, Ok, Outcome
from spark.interfaces.plugin import SignatureError

ALG_LEGACY: Final = b"Ed"
"""Signature over the raw file bytes."""

ALG_PREHASHED: Final = b"ED"
"""Signature over BLAKE2b-512 of the file. What current minisign produces, and the only
form that is safe for large files, since it does not require the whole artifact in memory."""

_ALG_LEN: Final = 2
_KEY_ID_LEN: Final = 8
_SIGNATURE_LEN: Final = 64
_PUBLIC_KEY_LEN: Final = 32
_PREHASH_BYTES: Final = 64

_SIGNATURE_BLOB_LEN: Final = _ALG_LEN + _KEY_ID_LEN + _SIGNATURE_LEN
_PUBLIC_KEY_BLOB_LEN: Final = _ALG_LEN + _KEY_ID_LEN + _PUBLIC_KEY_LEN

_MIN_SIGNATURE_LINES: Final = 4
_UNTRUSTED_PREFIX: Final = "untrusted comment:"
_TRUSTED_PREFIX: Final = "trusted comment:"


class SigningFailure(StrEnum):
    """Why verification failed, in a form the registry can act on.

    Never says *which* byte differed, which key was tried, or how far parsing got before it
    gave up. A verifier that distinguishes "wrong key" from "wrong signature" from "wrong
    length" for an attacker is an oracle, and the operator's action is identical in every
    case: the artifact is not one we published, so do not load it.
    """

    MALFORMED_KEY = "malformed_public_key"
    """A configuration problem rather than an artifact problem — the only failure here whose
    cause is on our side of the boundary, which is why it is distinguished."""

    MALFORMED_SIGNATURE = "malformed_signature"
    UNKNOWN_KEY = "unknown_key"
    UNSUPPORTED_ALGORITHM = "unsupported_algorithm"
    BAD_SIGNATURE = "bad_signature"
    BAD_TRUSTED_COMMENT = "bad_trusted_comment"
    """The file is authentic and its description is not. Distinguished because it means
    something quite specific: someone had write access to the signature file."""


@dataclass(frozen=True, slots=True)
class PublicKey:
    key_id: bytes
    key: Ed25519PublicKey

    @property
    def key_id_hex(self) -> str:
        """For logs. The key id is public by design — it is in every signature file."""
        return self.key_id.hex()


@dataclass(frozen=True, slots=True)
class Signature:
    algorithm: bytes
    key_id: bytes
    signature: bytes
    trusted_comment: str
    global_signature: bytes


class SignatureVerifier(Protocol):
    """Verification as an interface, so a registry can be given a policy.

    Two implementations ship: this module's real one, and ``RefuseUnsigned`` for the
    deployment that has no keys configured yet. The second exists so that "we have not set
    up signing" is a startup-visible posture rather than a quietly disabled check.
    """

    def verify(self, message: bytes, signature: bytes) -> Outcome[None, SignatureError]:
        """Over the exact bytes that were parsed, never over a re-serialisation.

        Re-serialising a parsed document and verifying *that* is a signature check on the
        parser's output rather than on the file, and the two differ the moment a key order
        or a quoting rule changes.
        """


def parse_public_key(raw: str) -> Outcome[PublicKey, SignatureError]:
    """Parse a minisign public key file or a bare base64 key line."""
    lines = [line.strip() for line in raw.strip().splitlines() if line.strip()]
    if not lines:
        return _fail(SigningFailure.MALFORMED_KEY)
    blob = _decode(lines[-1])
    if blob is None or len(blob) != _PUBLIC_KEY_BLOB_LEN:
        return _fail(SigningFailure.MALFORMED_KEY)
    if blob[:_ALG_LEN] != ALG_LEGACY:
        # A public key is always tagged `Ed`; the `ED`/`Ed` distinction lives in the
        # signature, not the key. Anything else is a different algorithm entirely.
        return _fail(SigningFailure.MALFORMED_KEY)
    try:
        key = Ed25519PublicKey.from_public_bytes(blob[_ALG_LEN + _KEY_ID_LEN :])
    except ValueError:
        return _fail(SigningFailure.MALFORMED_KEY)
    return Ok(PublicKey(key_id=blob[_ALG_LEN : _ALG_LEN + _KEY_ID_LEN], key=key))


def parse_signature(raw: bytes) -> Outcome[Signature, SignatureError]:
    """Parse a ``.minisig`` file. Structure only — no cryptography here."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return _fail(SigningFailure.MALFORMED_SIGNATURE)

    lines = text.splitlines()
    if len(lines) < _MIN_SIGNATURE_LINES:
        return _fail(SigningFailure.MALFORMED_SIGNATURE)
    if not lines[0].startswith(_UNTRUSTED_PREFIX) or not lines[2].startswith(_TRUSTED_PREFIX):
        return _fail(SigningFailure.MALFORMED_SIGNATURE)

    blob = _decode(lines[1].strip())
    global_sig = _decode(lines[3].strip())
    if blob is None or len(blob) != _SIGNATURE_BLOB_LEN:
        return _fail(SigningFailure.MALFORMED_SIGNATURE)
    if global_sig is None or len(global_sig) != _SIGNATURE_LEN:
        return _fail(SigningFailure.MALFORMED_SIGNATURE)

    return Ok(
        Signature(
            algorithm=blob[:_ALG_LEN],
            key_id=blob[_ALG_LEN : _ALG_LEN + _KEY_ID_LEN],
            signature=blob[_ALG_LEN + _KEY_ID_LEN :],
            trusted_comment=lines[2][len(_TRUSTED_PREFIX) :].strip(),
            global_signature=global_sig,
        )
    )


class MinisignVerifier:
    """The real verifier. Accepts a signature from any of the configured keys.

    Several keys rather than one, because key rotation otherwise requires re-signing every
    artifact in the same window as swapping the key — and a rotation that has to be atomic is
    a rotation that gets postponed until it is an incident.
    """

    def __init__(self, keys: tuple[PublicKey, ...]) -> None:
        if not keys:
            raise ConfigurationError(
                "MinisignVerifier requires at least one public key; construct RefuseUnsigned "
                "if this deployment has no signing keys yet"
            )
        self._keys = {key.key_id: key for key in keys}

    @classmethod
    def from_key_files(cls, paths: tuple[Path, ...]) -> MinisignVerifier:
        keys: list[PublicKey] = []
        for path in paths:
            outcome = parse_public_key(path.read_text(encoding="utf-8"))
            if isinstance(outcome, Err):
                # Fail at startup, not at first use. A malformed key discovered during
                # discovery would look identical to an unsigned artifact, which is exactly
                # the confusion the distinct failure code exists to prevent.
                raise ConfigurationError(f"public key at {path} is not a minisign key")
            keys.append(outcome.value)
        return cls(tuple(keys))

    @property
    def key_ids(self) -> tuple[str, ...]:
        return tuple(sorted(key.key_id_hex for key in self._keys.values()))

    def verify(self, message: bytes, signature: bytes) -> Outcome[None, SignatureError]:
        parsed = parse_signature(signature)
        if isinstance(parsed, Err):
            return parsed
        sig = parsed.value

        key = self._keys.get(sig.key_id)
        if key is None:
            return _fail(SigningFailure.UNKNOWN_KEY)
        if sig.algorithm not in (ALG_LEGACY, ALG_PREHASHED):
            return _fail(SigningFailure.UNSUPPORTED_ALGORITHM)

        signed = (
            hashlib.blake2b(message, digest_size=_PREHASH_BYTES).digest()
            if sig.algorithm == ALG_PREHASHED
            else message
        )
        try:
            key.key.verify(sig.signature, signed)
        except InvalidSignature:
            return _fail(SigningFailure.BAD_SIGNATURE)

        try:
            # The global signature covers signature || trusted_comment. Without this check
            # the trusted comment is merely a comment, and it is the field release tooling
            # puts the version and build provenance in.
            key.key.verify(
                sig.global_signature,
                sig.signature + sig.trusted_comment.encode("utf-8"),
            )
        except InvalidSignature:
            return _fail(SigningFailure.BAD_TRUSTED_COMMENT)

        return Ok(None)


class RefuseUnsigned:
    """A ``SignatureVerifier`` that refuses everything, for a deployment with no keys.

    The fail-closed default. It is tempting to make the no-keys case "skip verification",
    and that is the version of this code that ships an unsigned model to a client site: the
    check appears to be present, the tests pass, and the posture is decided by whether a
    configuration file happened to list a key.

    Development explicitly opts out instead, by configuring a development key or by using
    ``AcceptUnsigned`` — which cannot be constructed in the production profile.
    """

    def verify(self, message: bytes, signature: bytes) -> Outcome[None, SignatureError]:
        del message, signature
        return _fail(SigningFailure.UNKNOWN_KEY)


class AcceptUnsigned:
    """Accepts anything. Constructible only with an explicit acknowledgement.

    Exists because the development profile has to be able to run against a manifest an
    engineer just wrote, and requiring a signing ceremony for that would mean everyone
    develops with verification disabled some other way — usually by editing the registry.

    The required argument is not ceremony. It makes every construction site grep-able, and it
    means a production wiring change that reaches for this has to state, in code, that it is
    disabling signature verification.
    """

    def __init__(self, *, i_accept_unsigned_models: bool) -> None:
        if not i_accept_unsigned_models:
            raise ConfigurationError(
                "AcceptUnsigned must be constructed with i_accept_unsigned_models=True"
            )

    def verify(self, message: bytes, signature: bytes) -> Outcome[None, SignatureError]:
        del message, signature
        return Ok(None)


def _decode(line: str) -> bytes | None:
    try:
        return base64.b64decode(line, validate=True)
    except (binascii.Error, ValueError):
        return None


def _fail(failure: SigningFailure) -> Err[SignatureError]:
    return Err(SignatureError(code=failure))
