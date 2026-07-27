"""``Outcome``: an expected failure is a value, not an exception.

Denial, quarantine, throttling and a routing miss are ordinary control flow in a
scheduler. Raising for them would bury the happy path in handlers and — worse — make
each one easy to swallow with a broad ``except``. Returning them forces the caller to
name the case.

Unexpected failures still raise; see :mod:`spark.common.errors` for that boundary.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeGuard

from spark.common.errors import UnwrapError


@dataclass(frozen=True, slots=True)
class Ok[T]:
    value: T


@dataclass(frozen=True, slots=True)
class Err[E]:
    error: E


type Outcome[T, E] = Ok[T] | Err[E]


def is_ok[T, E](outcome: Outcome[T, E]) -> TypeGuard[Ok[T]]:
    """Narrowing helper. ``isinstance`` works too; this reads better in a condition."""
    return isinstance(outcome, Ok)


def is_err[T, E](outcome: Outcome[T, E]) -> TypeGuard[Err[E]]:
    return isinstance(outcome, Err)


def unwrap[T, E](outcome: Outcome[T, E]) -> T:
    """Return the value, or raise.

    Intended for tests and for call sites that have already established success.
    Production code should match on the outcome instead: the point of this type is
    that the failure case is visible.
    """
    if isinstance(outcome, Ok):
        return outcome.value
    raise UnwrapError(f"unwrap() on Err({type(outcome.error).__name__})")
