"""The residency state machine: what is in memory, and how it got there.

Nine states rather than "loaded / not loaded", because the collapsed version cannot answer the
question that matters during an incident: *is this model holding memory right now?* A model
that is mid-load holds every byte of its reservation and can serve nothing. A model that is
draining holds every byte and is refusing new work. A quarantined model holds nothing and must
not be retried. Those are four different operational situations, and "loading" describes none
of them.

Two rules are enforced here rather than left to the caller.

**Transitions are checked against a table.** An illegal transition is a bug in the caller, and
it is refused rather than applied. The specific one worth protecting against is ``READY`` to
``ABSENT``: disabling a model that is serving, without draining it first, abandons every
in-flight request — and it is exactly what a well-meaning "stop it now" admin path would do.

**Leaving a memory-holding state releases the lease first.** Not as a convention: the machine
refuses the transition while a lease is still attached. Object deletion does not return device
memory (feasibility review B8), so the only thing that actually frees it is releasing the
reservation and, in Phase 2, ending the process. A state machine that let a model reach
``ABSENT`` with a live lease would report free memory that is not free, which is the same
defect as an advisory ledger arriving by a different route.

Phase 1 loads nothing. That does not make this a stub: every transition, every guard and every
piece of accounting is the real policy, and the ``NullRunner`` exercises all of it.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from typing import Any, Final

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.ids import ComponentId, LeaseId, ModelDigest
from spark.common.result import Err, Ok, Outcome
from spark.common.units import Millis, Nanos, to_millis
from spark.health import probes
from spark.interfaces.health import Probe, ProbeKind
from spark.interfaces.metrics import MetricsSink
from spark.interfaces.model_manager import DrainReport, ResidencyState
from spark.models.reconcile import Finding
from spark.observability.logging import get_logger
from spark.observability.metrics import metric_name

COMPONENT: Final = "models.residency"
RESIDENCY_ID: Final = ComponentId(COMPONENT)

RESIDENT: Final = metric_name("plugins", "residency_state")
TRANSITIONS_TOTAL: Final = metric_name("plugins", "residency_transitions_total")
QUARANTINED_TOTAL: Final = metric_name("plugins", "quarantines_total")
ILLEGAL: Final = metric_name("plugins", "illegal_transitions_total")
INFLIGHT: Final = metric_name("plugins", "inflight_requests")
ORPHANED: Final = metric_name("plugins", "orphaned_leases_total")

TRANSITIONS: Final[dict[ResidencyState, frozenset[ResidencyState]]] = {
    ResidencyState.ABSENT: frozenset({ResidencyState.VALIDATING}),
    # Validation is the only stage that can be abandoned for free: nothing is reserved yet,
    # so returning to ABSENT costs nothing and is what a cancelled enable does.
    ResidencyState.VALIDATING: frozenset(
        {
            ResidencyState.RESERVED,
            ResidencyState.ABSENT,
            ResidencyState.FAILED,
            ResidencyState.QUARANTINED,
        }
    ),
    ResidencyState.RESERVED: frozenset(
        {ResidencyState.LOADING, ResidencyState.FAILED, ResidencyState.ABSENT}
    ),
    ResidencyState.LOADING: frozenset(
        {ResidencyState.WARMING, ResidencyState.FAILED, ResidencyState.QUARANTINED}
    ),
    # Warm-up can quarantine: reconciliation runs here, once the runner has reported what it
    # actually took, and that is the last moment before traffic at which a lie is catchable.
    ResidencyState.WARMING: frozenset(
        {ResidencyState.READY, ResidencyState.FAILED, ResidencyState.QUARANTINED}
    ),
    # No READY -> ABSENT edge. Withdrawal goes through DRAINING, always.
    ResidencyState.READY: frozenset(
        {ResidencyState.DRAINING, ResidencyState.FAILED, ResidencyState.QUARANTINED}
    ),
    ResidencyState.DRAINING: frozenset({ResidencyState.ABSENT, ResidencyState.FAILED}),
    # The only way out of quarantine is an operator clearing it. Automatic recovery would
    # mean a plugin that over-runs its declaration cycles through quarantine forever,
    # damaging a different tenant on each pass.
    ResidencyState.QUARANTINED: frozenset({ResidencyState.ABSENT}),
    ResidencyState.FAILED: frozenset({ResidencyState.ABSENT}),
}
"""The legal edges. Complete by construction: a state missing from this table cannot be left,
and ``tests/unit/test_models_residency.py`` asserts every state appears."""

TERMINAL: Final = frozenset({ResidencyState.QUARANTINED, ResidencyState.FAILED})
"""States a model cannot serve from and cannot leave without an operator or a teardown."""


@dataclass(frozen=True, slots=True)
class IllegalTransition:
    """A refused transition, reported rather than raised.

    A value because the caller that attempted it — an admin route, a reconciliation loop — has
    a reasonable response: report the conflict. Raising would turn a lost race between two
    operators into a 500.
    """

    digest: ModelDigest
    from_state: ResidencyState
    to_state: ResidencyState

    @property
    def code(self) -> str:
        return f"illegal_transition:{self.from_state.value}->{self.to_state.value}"


@dataclass(frozen=True, slots=True)
class LeaseStillHeld:
    """A transition out of a memory-holding state was attempted with a live lease."""

    digest: ModelDigest
    lease: LeaseId
    from_state: ResidencyState

    @property
    def code(self) -> str:
        return f"lease_still_held:{self.from_state.value}"


@dataclass(frozen=True, slots=True)
class Record:
    """Everything known about one model's residency. Immutable; replaced, never mutated.

    Replaced rather than mutated so a reader holding a record is looking at a coherent instant
    rather than at fields from either side of a transition.
    """

    digest: ModelDigest
    state: ResidencyState
    generation: int
    """Bumped every time the model leaves ``ABSENT``.

    This is the fence a ``RunnerHandle`` carries. A handle cached across an unload and reload
    is then detectably stale rather than silently pointing at a runner that no longer owns the
    memory it thinks it does."""

    lease: LeaseId | None
    reason: str
    """Why the model is in this state. A stable code, never a message: it reaches an admin API
    and a metric label."""

    since_ns: Nanos
    findings: tuple[Finding, ...] = ()
    """What reconciliation objected to, when the state is ``QUARANTINED``. Kept so an operator
    can tell an over-running plugin from one that loaded the wrong artifact."""

    @property
    def holds_memory(self) -> bool:
        return self.state.holds_memory

    @property
    def can_serve(self) -> bool:
        return self.state.can_serve

    def age(self, clock: Clock) -> Millis:
        """How long the model has been in this state.

        The most useful single number about a residency: a model that has been ``LOADING`` for
        four minutes is stuck, and nothing else in the record says so.
        """
        return to_millis(Nanos(clock.now_ns() - self.since_ns))


def absent(digest: ModelDigest, clock: Clock, *, generation: int = 0) -> Record:
    return Record(
        digest=digest,
        state=ResidencyState.ABSENT,
        generation=generation,
        lease=None,
        reason="not_loaded",
        since_ns=clock.now_ns(),
    )


class ResidencyMachine:
    """The state of every known model, and the guard on every change.

    Synchronous and lock-free on purpose. It is pure bookkeeping with no ``await`` anywhere, so
    an ``asyncio`` caller cannot interleave inside a transition; the controller above owns the
    lock that makes a *multi-step* operation atomic. Keeping the machine free of locks is also
    what lets it be tested exhaustively without an event loop.
    """

    def __init__(self, clock: Clock, metrics: MetricsSink, *, logger: Any | None = None) -> None:
        self._clock = clock
        self._metrics = metrics
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._records: dict[ModelDigest, Record] = {}

    def state(self, digest: ModelDigest) -> ResidencyState:
        record = self._records.get(digest)
        return record.state if record is not None else ResidencyState.ABSENT

    def record(self, digest: ModelDigest) -> Record:
        """The record, defaulting to ``ABSENT`` for a model never seen.

        A default rather than ``None``: "we have no record of this model" and "this model is
        not loaded" are the same fact to every caller, and forcing each one to handle the
        distinction produces a null check that always takes the same branch.
        """
        existing = self._records.get(digest)
        return existing if existing is not None else absent(digest, self._clock)

    def records(self) -> tuple[Record, ...]:
        return tuple(sorted(self._records.values(), key=lambda item: item.digest))

    def resident(self) -> tuple[Record, ...]:
        return tuple(record for record in self.records() if record.holds_memory)

    def transition(
        self,
        digest: ModelDigest,
        to: ResidencyState,
        *,
        reason: str,
        lease: LeaseId | None = None,
        findings: tuple[Finding, ...] = (),
    ) -> Outcome[Record, IllegalTransition | LeaseStillHeld]:
        """Move a model, or refuse and say why.

        ``lease`` is the lease the model holds *after* the transition. Passing ``None`` out of
        a memory-holding state is how the caller states that the reservation has already been
        released — and if it has not, the guard below catches it.
        """
        current = self.record(digest)
        if to not in TRANSITIONS[current.state]:
            self._metrics.counter(ILLEGAL, {"from": current.state.value, "to": to.value}).inc()
            self._log.error(
                "illegal_residency_transition",
                component=COMPONENT,
                digest=digest,
                from_state=current.state.value,
                to_state=to.value,
                reason=reason,
            )
            return Err(IllegalTransition(digest=digest, from_state=current.state, to_state=to))

        if current.holds_memory and not to.holds_memory and lease is not None:
            # The guard that keeps the ledger honest. Reaching ABSENT with a live lease would
            # mean the budget still counts the bytes while every other component believes the
            # model is gone — free memory that is not free.
            self._metrics.counter(ORPHANED, {"state": current.state.value}).inc()
            self._log.error(
                "residency_transition_would_orphan_lease",
                component=COMPONENT,
                digest=digest,
                from_state=current.state.value,
                to_state=to.value,
            )
            return Err(LeaseStillHeld(digest=digest, lease=lease, from_state=current.state))

        generation = (
            current.generation + 1 if current.state is ResidencyState.ABSENT else current.generation
        )
        updated = Record(
            digest=digest,
            state=to,
            generation=generation,
            lease=lease,
            reason=reason,
            since_ns=self._clock.now_ns(),
            findings=findings,
        )
        self._records[digest] = updated
        self._observe(current, updated)
        return Ok(updated)

    def rebind_lease(
        self,
        digest: ModelDigest,
        lease: LeaseId,
        *,
        reason: str = "weight_lease_rebound",
    ) -> Outcome[Record, IllegalTransition]:
        """Replace the lease id on a memory-holding resident without changing state.

        Used when a weights lease expired or was swept while residency stayed READY: the
        manager re-reserves and must attach the new lease id. There is no READY→READY edge
        on purpose (that would reset ``since_ns`` and break idle accounting), so lease
        rebinding is an explicit, narrow operation.
        """
        current = self.record(digest)
        if not current.holds_memory:
            self._log.error(
                "rebind_lease_refused_not_holding",
                component=COMPONENT,
                digest=digest,
                state=current.state.value,
            )
            return Err(
                IllegalTransition(
                    digest=digest, from_state=current.state, to_state=current.state
                )
            )
        updated = replace(current, lease=lease, reason=reason)
        self._records[digest] = updated
        self._log.warning(
            "weight_lease_rebound",
            component=COMPONENT,
            digest=str(digest),
            lease=str(lease),
            reason=reason,
        )
        return Ok(updated)

    def forget(self, digest: ModelDigest) -> None:
        """Drop the record entirely, for a model removed from the registry.

        Only legal from ``ABSENT``, which the caller has already had to reach through a legal
        path. Deliberately not a way out of ``QUARANTINED``: forgetting a quarantined model and
        rediscovering it would be automatic un-quarantine with extra steps.
        """
        record = self._records.get(digest)
        if record is None:
            return
        if record.state is not ResidencyState.ABSENT:
            self._log.warning(
                "residency_forget_refused",
                component=COMPONENT,
                digest=digest,
                state=record.state.value,
            )
            return
        del self._records[digest]
        self._metrics.gauge(RESIDENT, {"digest": digest}).set(0)

    def _observe(self, before: Record, after: Record) -> None:
        self._metrics.counter(
            TRANSITIONS_TOTAL, {"from": before.state.value, "to": after.state.value}
        ).inc()
        # A per-state gauge rather than one gauge carrying a state label as a value: a gauge
        # whose *value* encodes an enum cannot be summed, averaged or alerted on usefully.
        for state in ResidencyState:
            self._metrics.gauge(RESIDENT, {"digest": after.digest, "state": state.value}).set(
                1 if state is after.state else 0
            )
        if after.state is ResidencyState.QUARANTINED:
            self._metrics.counter(QUARANTINED_TOTAL, {"reason": after.reason}).inc()
            self._log.error(
                "model_quarantined",
                component=COMPONENT,
                digest=after.digest,
                reason=after.reason,
                findings=[finding.value for finding in after.findings],
            )
        else:
            self._log.info(
                "residency_transition",
                component=COMPONENT,
                digest=after.digest,
                from_state=before.state.value,
                to_state=after.state.value,
                generation=after.generation,
                reason=after.reason,
            )


class InflightTracker:
    """How many requests each model is currently serving. The input to ``drain``.

    Kept here rather than in the scheduler because drain is a residency question: the
    scheduler knows what it dispatched, but only residency knows whether a model may still be
    withdrawn. Splitting the count across both is how a drain completes while a request is
    still executing.
    """

    def __init__(self, metrics: MetricsSink, clock: Clock) -> None:
        self._counts: dict[ModelDigest, int] = {}
        self._metrics = metrics
        self._clock = clock
        self._idle: dict[ModelDigest, asyncio.Event] = {}
        self._last_idle_ns: dict[ModelDigest, Nanos] = {}

    def enter(self, digest: ModelDigest) -> None:
        self._counts[digest] = self._counts.get(digest, 0) + 1
        self._metrics.gauge(INFLIGHT, {"digest": digest}).set(self._counts[digest])
        self._last_idle_ns.pop(digest, None)

    def leave(self, digest: ModelDigest) -> None:
        remaining = max(0, self._counts.get(digest, 0) - 1)
        self._counts[digest] = remaining
        self._metrics.gauge(INFLIGHT, {"digest": digest}).set(remaining)
        if remaining == 0:
            self._last_idle_ns[digest] = self._clock.now_ns()
            event = self._idle.get(digest)
            if event is not None:
                event.set()

    def last_idle_ns(self, digest: ModelDigest) -> Nanos | None:
        return self._last_idle_ns.get(digest)

    def count(self, digest: ModelDigest) -> int:
        return self._counts.get(digest, 0)

    def idle_event(self, digest: ModelDigest) -> asyncio.Event:
        """An event that fires when the model reaches zero in flight.

        An event rather than a polling loop so that drain finishes the instant the last
        request completes. A drain that polls every 100 ms adds up to 100 ms of held memory to
        every model swap, and a swap is exactly when memory is tightest.
        """
        event = self._idle.get(digest)
        if event is None:
            event = asyncio.Event()
            self._idle[digest] = event
        if self.count(digest) == 0:
            event.set()
        return event

    def reset(self, digest: ModelDigest) -> None:
        self._counts.pop(digest, None)
        self._idle.pop(digest, None)
        self._last_idle_ns.pop(digest, None)
        self._metrics.gauge(INFLIGHT, {"digest": digest}).set(0)


async def await_idle(
    tracker: InflightTracker, digest: ModelDigest, deadline: Deadline, clock: Clock
) -> bool:
    """Wait for a model to go quiet. ``False`` if the deadline arrived first.

    Returns rather than raises, because a drain that hit its deadline with work in flight is a
    fact for the ``DrainReport`` — abandoning requests is worth recording honestly, and an
    exception here would make the report unreachable at exactly the moment it matters.

    The timeout is a race against ``clock.sleep`` rather than ``asyncio.wait_for``. That is not
    a stylistic choice: ``wait_for`` measures against the event loop's clock, so a suite using
    ``FakeClock`` would either wait in real seconds or expire instantly, and the drain deadline
    is precisely the behaviour worth testing deterministically.
    """
    if tracker.count(digest) == 0:
        return True
    idle = asyncio.ensure_future(tracker.idle_event(digest).wait())
    timer = asyncio.ensure_future(clock.sleep(deadline.remaining(clock)))
    try:
        done, _ = await asyncio.wait({idle, timer}, return_when=asyncio.FIRST_COMPLETED)
        return idle in done
    finally:
        for task in (idle, timer):
            task.cancel()


def drain_report(
    digest: ModelDigest, *, completed: int, abandoned: int, took: Millis
) -> DrainReport:
    return DrainReport(digest=digest, completed=completed, abandoned=abandoned, took_ms=took)


def quarantine_reason(findings: tuple[Finding, ...]) -> str:
    """The single most serious finding, for the state's ``reason`` field.

    One code because ``reason`` is a metric label and an unbounded set of joined values would
    make the metric useless. The full list stays on the record.
    """
    for finding in findings:
        if finding.quarantines:
            return finding.value
    return "unknown"


def with_lease(record: Record, lease: LeaseId | None) -> Record:
    """Attach or clear a lease without changing state.

    Needed for exactly one situation: the reservation is granted while the model is already in
    ``RESERVED``, so the lease arrives after the transition that admitted it. Doing it as a
    replace keeps ``Record`` immutable.
    """
    return replace(record, lease=lease)


def probe_for(records: tuple[Record, ...], clock: Clock, kind: ProbeKind) -> Probe:
    """Residency's contribution to health.

    Readiness is the interesting one: a runtime with a model stuck in ``LOADING`` is not ready,
    and one with everything quarantined is not going to become ready without an operator. Both
    are reported as failing rather than degraded, because in both cases sending traffic here
    accomplishes nothing.
    """
    if kind is not ProbeKind.READINESS:
        return probes.ok(clock, probes.RUNNING)
    serving = [record for record in records if record.can_serve]
    if serving:
        return probes.ok(clock, probes.READY, models=len(serving))
    stuck = [record for record in records if record.state in TERMINAL]
    if stuck:
        return probes.failing(clock, quarantine_reason(stuck[0].findings), models=len(records))
    return probes.failing(clock, probes.STARTING, models=len(records))
