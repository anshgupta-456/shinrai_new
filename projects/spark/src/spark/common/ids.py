"""Identifiers, and the ULID encoder that mints the time-ordered ones.

Every id is a ``NewType`` over ``str``, so a tenant cannot be passed where a session
was meant. That distinction matters more here than usual: ``TenantId`` is the
isolation *and* fairness key, so confusing it with another id is a privacy bug rather
than a typo.

ULIDs rather than UUID4 for request and lease ids: they sort lexicographically by
creation time, which makes a log or a queue dump readable in arrival order without a
separate timestamp column. Encoded here in ~20 lines rather than taken as a
dependency.
"""

from __future__ import annotations

import secrets
from typing import Final, NewType

from spark.common.clock import Clock

RequestId = NewType("RequestId", str)
TenantId = NewType("TenantId", str)
SessionId = NewType("SessionId", str)
LeaseId = NewType("LeaseId", str)
ComponentId = NewType("ComponentId", str)
QueueId = NewType("QueueId", str)

# A model is identified on the data path by an alias ("chat-default"); only the model
# manager resolves an alias to an immutable content digest. A client naming a digest
# directly would pin itself to a version it cannot be migrated off.
ModelAlias = NewType("ModelAlias", str)
ModelDigest = NewType("ModelDigest", str)

# Crockford base32: no I, L, O or U, so a transcribed id cannot be misread.
_CROCKFORD32: Final = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_ULID_CHARS: Final = 26
_ULID_RANDOM_BYTES: Final = 10
_TIMESTAMP_MAX: Final = (1 << 48) - 1


def encode_ulid(timestamp_ms: int, randomness: bytes) -> str:
    """48 bits of timestamp then 80 bits of randomness, base32 into 26 characters.

    Split out from the minting helpers so it can be tested against a known vector
    rather than only against itself.
    """
    if not 0 <= timestamp_ms <= _TIMESTAMP_MAX:
        raise ValueError(f"timestamp out of ULID range: {timestamp_ms}")
    if len(randomness) != _ULID_RANDOM_BYTES:
        raise ValueError(f"expected {_ULID_RANDOM_BYTES} random bytes, got {len(randomness)}")

    value = (timestamp_ms << 80) | int.from_bytes(randomness, "big")
    # 26 characters x 5 bits = 130 bits for a 128-bit value: the top two bits of the
    # first character are always zero, which is the standard encoding.
    return "".join(_CROCKFORD32[(value >> shift) & 0x1F] for shift in range(125, -1, -5))


def decode_ulid_timestamp(ulid: str) -> int:
    """Recover the millisecond timestamp. Used by tests and by log forensics."""
    if len(ulid) != _ULID_CHARS:
        raise ValueError(f"expected a {_ULID_CHARS}-character ULID, got {len(ulid)}")
    value = 0
    for char in ulid:
        index = _CROCKFORD32.find(char)
        if index < 0:
            raise ValueError("ULID contains a character outside Crockford base32")
        value = (value << 5) | index
    return value >> 80


def _mint(clock: Clock) -> str:
    return encode_ulid(clock.wall_ms(), secrets.token_bytes(_ULID_RANDOM_BYTES))


def new_request_id(clock: Clock) -> RequestId:
    return RequestId(_mint(clock))


def new_lease_id(clock: Clock) -> LeaseId:
    return LeaseId(_mint(clock))


def new_session_id(clock: Clock) -> SessionId:
    """An ephemeral handle on a KV allocation — not a stored user session.

    Nothing about it survives the request that created it.
    """
    return SessionId(_mint(clock))
