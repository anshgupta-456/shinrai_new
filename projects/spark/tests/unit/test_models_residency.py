"""The residency machine: the transition table, the lease guard, and drain.

Two of these tests are worth more than the rest. ``test_no_state_may_reach_absent_while_a_lease
_is_attached`` is the one that keeps the memory ledger honest — a model reaching ``ABSENT`` with
a live reservation would have the budget counting bytes nothing will ever use. And
``test_ready_may_not_go_straight_to_absent`` is the one that stops a well-meaning "stop it now"
admin path from abandoning every in-flight request.

The transition table is also tested as a table: every state must appear, and every edge that is
not listed must be refused. Asserting the edges one by one would mean a state added later gets
whatever behaviour the implementation happens to give it.
"""

from __future__ import annotations

import asyncio

import pytest

from spark.common.clock import FakeClock
from spark.common.context import Deadline
from spark.common.ids import LeaseId, ModelDigest
from spark.common.result import Err, Ok, unwrap
from spark.common.units import Millis
from spark.interfaces.health import ProbeKind, Status
from spark.interfaces.model_manager import ResidencyState
from spark.models.reconcile import Finding
from spark.models.residency import (
    TERMINAL,
    TRANSITIONS,
    InflightTracker,
    Record,
    ResidencyMachine,
    absent,
    await_idle,
    drain_report,
    probe_for,
    quarantine_reason,
    with_lease,
)
from spark.observability.metrics import NullMetricsSink

DIGEST = ModelDigest("sha256:" + "aa" * 32)
OTHER = ModelDigest("sha256:" + "bb" * 32)
LEASE = LeaseId("lease-1")

HOLDS_MEMORY = frozenset(
    {
        ResidencyState.RESERVED,
        ResidencyState.LOADING,
        ResidencyState.WARMING,
        ResidencyState.READY,
        ResidencyState.DRAINING,
    }
)
"""Stated here independently of the enum's own property, so that a state whose memory
semantics change has to change two places — one of which is a test."""


def machine(clock: FakeClock | None = None) -> ResidencyMachine:
    return ResidencyMachine(clock if clock is not None else FakeClock(), NullMetricsSink())


def drive(residency: ResidencyMachine, digest: ModelDigest, *states: ResidencyState) -> Record:
    """Walk a model along a legal path, carrying the lease while it holds memory."""
    record = residency.record(digest)
    for state in states:
        lease = LEASE if state in HOLDS_MEMORY else None
        record = unwrap(residency.transition(digest, state, reason="test", lease=lease))
    return record


def to_ready(residency: ResidencyMachine, digest: ModelDigest = DIGEST) -> Record:
    return drive(
        residency,
        digest,
        ResidencyState.VALIDATING,
        ResidencyState.RESERVED,
        ResidencyState.LOADING,
        ResidencyState.WARMING,
        ResidencyState.READY,
    )


# -- the table ----------------------------------------------------------------------------


def test_every_state_appears_in_the_transition_table() -> None:
    """A state missing from the table cannot be left, so its absence is a deadlock rather
    than a compile error. This is the test the table's own docstring promises."""
    assert set(TRANSITIONS) == set(ResidencyState)


def test_every_declared_transition_is_accepted() -> None:
    """The table is the specification, so it is also the test data. Enumerating the edges by
    hand would let the two drift, and the table would win silently."""
    for source, targets in TRANSITIONS.items():
        for target in targets:
            residency = machine()
            record = _place(residency, source)
            assert record.state is source

            lease = LEASE if target in HOLDS_MEMORY else None
            outcome = residency.transition(DIGEST, target, reason="table", lease=lease)

            assert isinstance(outcome, Ok), f"{source.value} -> {target.value} was refused"


def test_every_undeclared_transition_is_refused() -> None:
    for source, targets in TRANSITIONS.items():
        for target in set(ResidencyState) - targets:
            residency = machine()
            _place(residency, source)

            outcome = residency.transition(DIGEST, target, reason="table", lease=None)

            assert isinstance(outcome, Err), f"{source.value} -> {target.value} was allowed"
            assert outcome.error.code == f"illegal_transition:{source.value}->{target.value}"


def test_ready_may_not_go_straight_to_absent() -> None:
    """The specific edge the table exists to withhold.

    Disabling a serving model without draining it abandons every in-flight request, and it is
    exactly what an admin route spelled "stop it now" would do.
    """
    residency = machine()
    to_ready(residency)

    outcome = residency.transition(DIGEST, ResidencyState.ABSENT, reason="stop_now", lease=None)

    assert isinstance(outcome, Err)
    assert residency.state(DIGEST) is ResidencyState.READY


def test_quarantine_is_left_only_towards_absent() -> None:
    """No automatic recovery. A plugin that over-runs its declaration would otherwise cycle
    through quarantine forever, taking memory from a different tenant on each pass."""
    assert TRANSITIONS[ResidencyState.QUARANTINED] == frozenset({ResidencyState.ABSENT})
    assert ResidencyState.QUARANTINED in TERMINAL
    assert ResidencyState.FAILED in TERMINAL


# -- the lease guard ----------------------------------------------------------------------


def test_no_state_may_reach_absent_while_a_lease_is_attached() -> None:
    """The guard that keeps the ledger honest, over every memory-holding state.

    Reaching ``ABSENT`` with a live lease means the budget still counts the bytes while every
    other component believes the model is gone: free memory that is not free, which is the
    advisory-ledger defect arriving by a different route.
    """
    for source in HOLDS_MEMORY:
        if ResidencyState.ABSENT not in TRANSITIONS[source]:
            continue
        residency = machine()
        _place(residency, source)

        outcome = residency.transition(DIGEST, ResidencyState.ABSENT, reason="x", lease=LEASE)

        assert isinstance(outcome, Err), f"{source.value} released nothing and was allowed out"
        assert outcome.error.code.startswith("lease_still_held")


def test_releasing_the_lease_first_permits_the_transition() -> None:
    residency = machine()
    _place(residency, ResidencyState.DRAINING)

    outcome = residency.transition(DIGEST, ResidencyState.ABSENT, reason="disabled", lease=None)

    assert isinstance(outcome, Ok)
    assert outcome.value.lease is None


def test_a_lease_may_be_attached_after_the_state_that_admitted_it() -> None:
    """The reservation is granted while the model is already ``RESERVED``, so the lease
    arrives one step after the transition that justified it."""
    residency = machine()
    record = drive(residency, DIGEST, ResidencyState.VALIDATING)

    assert with_lease(record, LEASE).lease == LEASE
    assert with_lease(record, LEASE).state is record.state


# -- generations --------------------------------------------------------------------------


def test_the_generation_advances_once_per_residency_not_once_per_transition() -> None:
    """The generation is the fence a ``RunnerHandle`` carries, so it must count *residencies*.
    Bumping per transition would invalidate a handle minted during warm-up the moment the
    model became ready."""
    residency = machine()

    first = to_ready(residency)

    assert first.generation == 1
    for state in (ResidencyState.DRAINING, ResidencyState.ABSENT):
        residency.transition(DIGEST, state, reason="cycle", lease=None)
    second = to_ready(residency)

    assert second.generation == 2


def test_an_unknown_model_is_absent_rather_than_missing() -> None:
    """ "We have no record of this model" and "this model is not loaded" are the same fact to
    every caller, and a ``None`` would produce a null check that always takes one branch."""
    residency = machine()

    record = residency.record(DIGEST)

    assert record.state is ResidencyState.ABSENT
    assert record.generation == 0
    assert residency.records() == ()


def test_records_are_immutable() -> None:
    residency = machine()
    record = to_ready(residency)

    with pytest.raises(AttributeError):
        record.state = ResidencyState.ABSENT  # type: ignore[misc]


def test_the_age_of_a_state_is_measured_on_the_injected_clock() -> None:
    """A model that has been ``LOADING`` for four minutes is stuck, and nothing else in the
    record says so."""
    clock = FakeClock()
    residency = machine(clock)
    record = drive(residency, DIGEST, ResidencyState.VALIDATING, ResidencyState.RESERVED)

    clock.advance(Millis(4 * 60 * 1000))

    assert record.age(clock) == Millis(240_000)


# -- quarantine bookkeeping ---------------------------------------------------------------


def test_quarantine_retains_the_findings_that_caused_it() -> None:
    """An operator has to be able to tell an over-running plugin from one that loaded the
    wrong artifact; the response to each is completely different."""
    residency = machine()
    _place(residency, ResidencyState.WARMING)

    record = unwrap(
        residency.transition(
            DIGEST,
            ResidencyState.QUARANTINED,
            reason=quarantine_reason((Finding.OVER_RUN,)),
            lease=None,
            findings=(Finding.OVER_RUN, Finding.UNDER_RUN),
        )
    )

    assert record.reason == "over_run"
    assert record.findings == (Finding.OVER_RUN, Finding.UNDER_RUN)
    assert not record.can_serve


def test_the_quarantine_reason_is_the_first_serious_finding() -> None:
    """One code, because ``reason`` is a metric label and joined values make it useless."""
    assert quarantine_reason((Finding.UNDER_RUN, Finding.OVER_RUN)) == "over_run"
    assert quarantine_reason(()) == "unknown"
    assert quarantine_reason((Finding.UNDER_RUN,)) == "unknown"


def test_a_quarantined_model_cannot_be_forgotten() -> None:
    """Forgetting a quarantined model and rediscovering it on the next scan would be
    automatic un-quarantine with extra steps."""
    residency = machine()
    _place(residency, ResidencyState.QUARANTINED)

    residency.forget(DIGEST)

    assert residency.state(DIGEST) is ResidencyState.QUARANTINED


def test_an_absent_model_may_be_forgotten() -> None:
    residency = machine()
    drive(residency, DIGEST, ResidencyState.VALIDATING, ResidencyState.ABSENT)

    residency.forget(DIGEST)

    assert residency.records() == ()


# -- what is holding memory ---------------------------------------------------------------


def test_resident_reports_exactly_the_memory_holding_states() -> None:
    """The question that matters during an incident is not "is it loaded" but "is it holding
    memory right now", and a model mid-load holds every byte while serving nothing."""
    for state in ResidencyState:
        residency = machine()
        _place(residency, state)

        holding = {record.digest for record in residency.resident()}

        assert (DIGEST in holding) == (state in HOLDS_MEMORY), state.value


def test_records_are_sorted_so_an_admin_listing_is_stable() -> None:
    residency = machine()
    to_ready(residency, OTHER)
    to_ready(residency, DIGEST)

    assert [record.digest for record in residency.records()] == sorted([DIGEST, OTHER])


# -- in-flight accounting and drain -------------------------------------------------------


def test_inflight_counts_up_and_down_and_never_below_zero() -> None:
    """A double-leave is a bug elsewhere, and clamping is the right response: a negative
    count would make a busy model look idle and let drain complete over live work."""
    tracker = InflightTracker(NullMetricsSink(), FakeClock())

    tracker.enter(DIGEST)
    tracker.enter(DIGEST)
    tracker.leave(DIGEST)
    tracker.leave(DIGEST)
    tracker.leave(DIGEST)

    assert tracker.count(DIGEST) == 0


def test_inflight_records_last_idle_time_when_count_reaches_zero() -> None:
    clock = FakeClock()
    tracker = InflightTracker(NullMetricsSink(), clock)

    assert tracker.last_idle_ns(DIGEST) is None

    tracker.enter(DIGEST)
    clock.advance(Millis(100))
    tracker.leave(DIGEST)

    assert tracker.last_idle_ns(DIGEST) == clock.now_ns()


def test_inflight_clears_last_idle_time_when_re_entering() -> None:
    clock = FakeClock()
    tracker = InflightTracker(NullMetricsSink(), clock)

    tracker.enter(DIGEST)
    tracker.leave(DIGEST)
    assert tracker.last_idle_ns(DIGEST) is not None

    tracker.enter(DIGEST)
    assert tracker.last_idle_ns(DIGEST) is None


@pytest.mark.asyncio
async def test_await_idle_returns_immediately_when_nothing_is_in_flight() -> None:
    clock = FakeClock()
    tracker = InflightTracker(NullMetricsSink(), clock)

    assert await await_idle(tracker, DIGEST, Deadline.after(clock, Millis(1000)), clock)


@pytest.mark.asyncio
async def test_await_idle_returns_the_instant_the_last_request_completes() -> None:
    """An event, not a poll. A drain that polled every 100 ms would add up to 100 ms of held
    memory to every model swap — and a swap is exactly when memory is tightest."""
    clock = FakeClock()
    tracker = InflightTracker(NullMetricsSink(), clock)
    tracker.enter(DIGEST)
    waiter = asyncio.ensure_future(
        await_idle(tracker, DIGEST, Deadline.after(clock, Millis(60_000)), clock)
    )
    await asyncio.sleep(0)

    tracker.leave(DIGEST)

    assert await waiter is True
    assert clock.now_ns() == 0, "the drain must not have consumed any of its deadline"


@pytest.mark.asyncio
async def test_await_idle_gives_up_at_the_deadline_and_says_so() -> None:
    """Returned rather than raised: a drain that timed out with work in flight is a fact for
    the report, and an exception would make the report unreachable exactly when it matters."""
    clock = FakeClock()
    tracker = InflightTracker(NullMetricsSink(), clock)
    tracker.enter(DIGEST)
    waiter = asyncio.ensure_future(
        await_idle(tracker, DIGEST, Deadline.after(clock, Millis(5_000)), clock)
    )
    while clock.sleepers == 0:
        await asyncio.sleep(0)

    clock.advance(Millis(5_000))

    assert await waiter is False
    assert tracker.count(DIGEST) == 1


@pytest.mark.asyncio
async def test_the_deadline_is_measured_on_the_injected_clock_not_the_event_loop() -> None:
    """The reason ``await_idle`` races ``clock.sleep`` instead of using ``asyncio.wait_for``.

    Under ``wait_for`` this test would either wait five real seconds or expire instantly, and
    the drain deadline is precisely the behaviour worth testing deterministically.
    """
    clock = FakeClock()
    tracker = InflightTracker(NullMetricsSink(), clock)
    tracker.enter(DIGEST)
    waiter = asyncio.ensure_future(
        await_idle(tracker, DIGEST, Deadline.after(clock, Millis(5_000)), clock)
    )
    while clock.sleepers == 0:
        await asyncio.sleep(0)

    clock.advance(Millis(4_999))
    await asyncio.sleep(0)

    assert not waiter.done()
    clock.advance(Millis(1))
    assert await waiter is False


def test_a_drain_report_states_what_was_abandoned() -> None:
    report = drain_report(DIGEST, completed=3, abandoned=2, took=Millis(120))

    assert not report.clean
    assert drain_report(DIGEST, completed=3, abandoned=0, took=Millis(120)).clean


# -- health -------------------------------------------------------------------------------


def test_readiness_is_failing_while_nothing_can_serve() -> None:
    clock = FakeClock()
    residency = machine(clock)
    _place(residency, ResidencyState.LOADING)

    probe = probe_for(residency.records(), clock, ProbeKind.READINESS)

    assert probe.status is not Status.OK


def test_readiness_reports_a_quarantine_reason_rather_than_starting() -> None:
    """A node with everything quarantined is not going to become ready without an operator,
    and reporting it as "starting" would leave that waiting to be noticed."""
    clock = FakeClock()
    residency = machine(clock)
    _place(residency, ResidencyState.WARMING)
    residency.transition(
        DIGEST,
        ResidencyState.QUARANTINED,
        reason="over_run",
        lease=None,
        findings=(Finding.OVER_RUN,),
    )

    probe = probe_for(residency.records(), clock, ProbeKind.READINESS)

    assert probe.status is not Status.OK
    assert probe.detail.code == "over_run"


def test_readiness_is_ok_once_one_model_can_serve() -> None:
    clock = FakeClock()
    residency = machine(clock)
    to_ready(residency)

    assert probe_for(residency.records(), clock, ProbeKind.READINESS).status is Status.OK


def test_liveness_does_not_depend_on_any_model() -> None:
    """Conflating the two is how a process with no model gets restarted forever."""
    clock = FakeClock()

    assert probe_for((), clock, ProbeKind.LIVENESS).status is Status.OK


def test_an_absent_record_is_constructible_for_a_never_seen_model() -> None:
    clock = FakeClock()

    record = absent(DIGEST, clock)

    assert record.state is ResidencyState.ABSENT
    assert not record.holds_memory


# -- helpers ------------------------------------------------------------------------------

_PATHS: dict[ResidencyState, tuple[ResidencyState, ...]] = {
    ResidencyState.ABSENT: (),
    ResidencyState.VALIDATING: (ResidencyState.VALIDATING,),
    ResidencyState.RESERVED: (ResidencyState.VALIDATING, ResidencyState.RESERVED),
    ResidencyState.LOADING: (
        ResidencyState.VALIDATING,
        ResidencyState.RESERVED,
        ResidencyState.LOADING,
    ),
    ResidencyState.WARMING: (
        ResidencyState.VALIDATING,
        ResidencyState.RESERVED,
        ResidencyState.LOADING,
        ResidencyState.WARMING,
    ),
    ResidencyState.READY: (
        ResidencyState.VALIDATING,
        ResidencyState.RESERVED,
        ResidencyState.LOADING,
        ResidencyState.WARMING,
        ResidencyState.READY,
    ),
    ResidencyState.DRAINING: (
        ResidencyState.VALIDATING,
        ResidencyState.RESERVED,
        ResidencyState.LOADING,
        ResidencyState.WARMING,
        ResidencyState.READY,
        ResidencyState.DRAINING,
    ),
    ResidencyState.QUARANTINED: (ResidencyState.VALIDATING, ResidencyState.QUARANTINED),
    ResidencyState.FAILED: (ResidencyState.VALIDATING, ResidencyState.FAILED),
}
"""How to reach each state legally.

Every fixture walks a real path rather than assigning a state, so no test can assert something
about a state the machine cannot actually be in.
"""


def _place(residency: ResidencyMachine, state: ResidencyState) -> Record:
    return drive(residency, DIGEST, *_PATHS[state])
