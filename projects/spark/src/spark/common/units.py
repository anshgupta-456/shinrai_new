"""Physical units as distinct types.

Bare ``int`` in a signature invites the bug where a byte count is passed where a
token count was meant, which type-checks perfectly and is discovered in production.
These are ``NewType`` wrappers, so they cost nothing at runtime and are unassignable
to one another under mypy.
"""

from __future__ import annotations

from typing import Final, NewType

Bytes = NewType("Bytes", int)
Tokens = NewType("Tokens", int)
Millis = NewType("Millis", int)

# Monotonic nanoseconds. Distinct from Millis so a duration and an instant cannot be
# confused, and distinct from wall-clock time, which is never used for deadlines.
Nanos = NewType("Nanos", int)

KIB: Final = 1024
MIB: Final = 1024 * KIB
GIB: Final = 1024 * MIB

NANOS_PER_MILLI: Final = 1_000_000


def kib(n: int) -> Bytes:
    return Bytes(n * KIB)


def mib(n: int) -> Bytes:
    return Bytes(n * MIB)


def gib(n: int) -> Bytes:
    return Bytes(n * GIB)


def to_nanos(duration: Millis) -> Nanos:
    return Nanos(duration * NANOS_PER_MILLI)


def to_millis(duration: Nanos) -> Millis:
    """Truncates. A sub-millisecond remainder is never rounded up into a budget."""
    return Millis(duration // NANOS_PER_MILLI)
