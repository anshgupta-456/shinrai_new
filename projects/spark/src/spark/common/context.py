"""``RequestContext``: what every call receives, and the privacy invariant it encodes.

The type carries identity and intent. It cannot carry content. That is not a
convention — ``tests/architecture/test_no_content.py`` resolves every annotation on
the dataclass and fails if one is not an id, an enum, or a number. Adding a
``prompt: str`` field breaks the build.

The reason for the strictness: this object is bound into the logging context for the
whole request, so anything it can hold, a log record can hold, and a log record
outlives the request. Keeping content structurally impossible is cheaper than
auditing every log call for it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from spark.common.cancel import CancelToken
from spark.common.clock import Clock
from spark.common.ids import RequestId, SessionId, TenantId
from spark.common.units import Millis, Nanos, to_millis, to_nanos


class WorkloadClass(StrEnum):
    """What the caller is waiting on, which is what scheduling priority means."""

    INTERACTIVE = "interactive"
    """A user is watching. Latency-critical; never preempted."""

    BULK = "bulk"
    """Ingest, embedding backfill. Throughput-oriented; may wait."""

    MAINTENANCE = "maintenance"
    """Warmup, eval, graph capture. Preemptible without notice."""


@dataclass(frozen=True, slots=True, order=True)
class Deadline:
    """An instant on the monotonic clock, past which work is pointless.

    Absolute rather than a remaining duration, so that passing it through four layers
    does not accumulate the cost of each hop as extra budget.
    """

    at_ns: Nanos

    @classmethod
    def after(cls, clock: Clock, budget: Millis) -> Deadline:
        return cls(at_ns=Nanos(clock.now_ns() + to_nanos(budget)))

    @classmethod
    def never(cls) -> Deadline:
        """For components with no meaningful bound, such as a test harness.

        Deliberately not the default anywhere: an unbounded deadline is how a hung
        shutdown becomes possible.
        """
        return cls(at_ns=Nanos(2**63 - 1))

    def expired(self, clock: Clock) -> bool:
        return clock.now_ns() >= self.at_ns

    def remaining(self, clock: Clock) -> Millis:
        """Never negative: callers treat zero as 'no budget left'."""
        return to_millis(Nanos(max(0, self.at_ns - clock.now_ns())))

    def earliest(self, other: Deadline) -> Deadline:
        """Combine two bounds. The tighter one always wins."""
        return self if self.at_ns <= other.at_ns else other


@dataclass(frozen=True, slots=True)
class RequestContext:
    """Threaded through every call. Carries identity and intent — never content.

    Privacy invariant: this type has no field capable of holding user text, filenames,
    or answers. ``tests/architecture/test_no_content.py`` asserts that every field is
    an id, an enum, or a number. Adding a ``str`` payload field fails CI.
    """

    request_id: RequestId
    tenant: TenantId
    session: SessionId | None
    workload: WorkloadClass
    deadline: Deadline
    received_at_ns: Nanos
    cancel: CancelToken
    attempt: int = 0

    def elapsed(self, clock: Clock) -> Millis:
        return to_millis(Nanos(clock.now_ns() - self.received_at_ns))

    def retry(self) -> RequestContext:
        """The same request, one attempt later.

        A new attempt keeps the original deadline: a retry that resets the budget can
        outlive the client that is waiting for it.
        """
        return RequestContext(
            request_id=self.request_id,
            tenant=self.tenant,
            session=self.session,
            workload=self.workload,
            deadline=self.deadline,
            received_at_ns=self.received_at_ns,
            cancel=self.cancel,
            attempt=self.attempt + 1,
        )
