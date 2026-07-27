"""Deadlines and request context."""

from __future__ import annotations

from spark.common.cancel import CancelToken
from spark.common.clock import FakeClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import RequestId, TenantId
from spark.common.units import Millis, Nanos


def _context(clock: FakeClock, *, budget: Millis = Millis(1_000)) -> RequestContext:
    return RequestContext(
        request_id=RequestId("01JZZZZZZZZZZZZZZZZZZZZZZZ"),
        tenant=TenantId("tenant-a"),
        session=None,
        workload=WorkloadClass.INTERACTIVE,
        deadline=Deadline.after(clock, budget),
        received_at_ns=clock.now_ns(),
        cancel=CancelToken(),
    )


def test_deadline_counts_down_as_the_clock_advances() -> None:
    clock = FakeClock()
    deadline = Deadline.after(clock, Millis(500))

    assert deadline.remaining(clock) == 500
    clock.advance(Millis(300))
    assert deadline.remaining(clock) == 200
    assert not deadline.expired(clock)


def test_remaining_clamps_at_zero_rather_than_going_negative() -> None:
    """Callers treat zero as 'no budget'; a negative would read as a huge budget."""
    clock = FakeClock()
    deadline = Deadline.after(clock, Millis(10))
    clock.advance(Millis(50))

    assert deadline.remaining(clock) == 0
    assert deadline.expired(clock)


def test_a_deadline_is_absolute_not_a_refreshing_budget() -> None:
    """Passing a deadline through layers must not grant extra time at each hop."""
    clock = FakeClock()
    deadline = Deadline.after(clock, Millis(100))
    clock.advance(Millis(60))

    handed_on = deadline  # what a downstream layer receives
    assert handed_on.remaining(clock) == 40


def test_earliest_keeps_the_tighter_bound() -> None:
    clock = FakeClock()
    tight = Deadline.after(clock, Millis(10))
    loose = Deadline.after(clock, Millis(10_000))

    assert tight.earliest(loose) is tight
    assert loose.earliest(tight) is tight


def test_never_is_effectively_unbounded() -> None:
    clock = FakeClock()
    clock.advance(Millis(10**9))
    assert not Deadline.never().expired(clock)


def test_elapsed_measures_from_arrival() -> None:
    clock = FakeClock()
    ctx = _context(clock)
    clock.advance(Millis(42))
    assert ctx.elapsed(clock) == 42


def test_retry_bumps_the_attempt_and_keeps_the_original_deadline() -> None:
    """A retry that resets the budget can outlive the client waiting for it."""
    clock = FakeClock()
    first = _context(clock, budget=Millis(1_000))
    clock.advance(Millis(400))

    second = first.retry()

    assert second.attempt == first.attempt + 1
    assert second.deadline == first.deadline
    assert second.deadline.remaining(clock) == 600
    assert second.request_id == first.request_id


def test_retry_shares_the_cancellation_scope() -> None:
    clock = FakeClock()
    first = _context(clock)
    assert first.retry().cancel is first.cancel


def test_context_is_immutable() -> None:
    clock = FakeClock()
    ctx = _context(clock)
    try:
        ctx.attempt = 5  # type: ignore[misc]
    except AttributeError:
        return
    raise AssertionError("RequestContext must be frozen")


def test_deadlines_are_comparable() -> None:
    """Ordering is used to pick the tightest bound in a set of pending requests."""
    clock = FakeClock()
    assert Deadline(Nanos(10)) < Deadline(Nanos(20))
    assert (
        min(Deadline.after(clock, Millis(5)), Deadline.after(clock, Millis(1))).remaining(clock)
        == 1
    )
