"""Unit conversions and the Outcome type."""

from __future__ import annotations

import pytest

from spark.common.errors import UnwrapError
from spark.common.result import Err, Ok, Outcome, is_err, is_ok, unwrap
from spark.common.units import Millis, Nanos, gib, kib, mib, to_millis, to_nanos


def test_size_helpers() -> None:
    assert kib(1) == 1024
    assert mib(1) == 1024 * 1024
    assert gib(1) == 1024 * 1024 * 1024


def test_millis_to_nanos_round_trips() -> None:
    assert to_millis(to_nanos(Millis(1_234))) == 1_234


def test_nanos_to_millis_truncates_rather_than_rounds() -> None:
    """Rounding up would hand out a millisecond of budget that does not exist."""
    assert to_millis(Nanos(1_999_999)) == 1


def test_ok_carries_its_value() -> None:
    outcome: Outcome[int, str] = Ok(7)
    assert is_ok(outcome)
    assert not is_err(outcome)
    assert unwrap(outcome) == 7


def test_err_carries_its_error() -> None:
    outcome: Outcome[int, str] = Err("no capacity")
    assert is_err(outcome)
    assert not is_ok(outcome)


def test_unwrapping_an_err_is_a_programming_error() -> None:
    with pytest.raises(UnwrapError, match="Err"):
        unwrap(Err("denied"))


def test_outcomes_are_immutable() -> None:
    with pytest.raises(AttributeError):
        Ok(1).value = 2  # type: ignore[misc]


def test_outcome_narrows_by_isinstance() -> None:
    """The pattern production code uses instead of unwrap()."""
    outcome: Outcome[int, str] = Err("throttled")
    match outcome:
        case Ok(value):
            raise AssertionError(f"unexpected success: {value}")
        case Err(error):
            assert error == "throttled"
