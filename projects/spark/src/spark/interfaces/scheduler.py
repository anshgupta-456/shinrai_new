"""Scheduling: admission, fairness, queueing, routing.

``ScheduledRequest`` lives here rather than in ``scheduler/request.py`` as originally
sketched, because it appears in the signature of every protocol below and
``interfaces`` must not import a concrete module. ``scheduler/request.py`` owns
*building* one — cost estimation and priority derivation — which is policy and
therefore belongs outside the contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import NewType, Protocol

from spark.common.context import RequestContext, WorkloadClass
from spark.common.ids import LeaseId, ModelAlias, QueueId, TenantId
from spark.common.result import Outcome
from spark.common.units import Bytes, Millis, Tokens
from spark.interfaces.model_manager import RunnerHandle
from spark.interfaces.runner import ExecuteRequest, RequiredCapabilities

Cost = NewType("Cost", int)
"""Prefill-equivalent work units.

Fairness is charged over prefill cost specifically, not over request count and not
over token count: a request's claim on the machine is dominated by how much prompt it
makes the GPU read, and counting requests lets one tenant submit 200k-token prompts
at the same "rate" as another sending 200-token ones.
"""


class Priority(IntEnum):
    """Lower value dispatches first. Derived from workload class, never client-supplied.

    A client-supplied priority is a client-supplied denial of service.
    """

    INTERACTIVE = 0
    BULK = 10
    MAINTENANCE = 20

    @classmethod
    def of(cls, workload: WorkloadClass) -> Priority:
        return _PRIORITY_BY_CLASS[workload]


_PRIORITY_BY_CLASS = {
    WorkloadClass.INTERACTIVE: Priority.INTERACTIVE,
    WorkloadClass.BULK: Priority.BULK,
    WorkloadClass.MAINTENANCE: Priority.MAINTENANCE,
}


class AdmissionOutcome(StrEnum):
    ADMIT = "admit"
    QUEUE = "queue"
    REJECT = "reject"


class DecisionReason(StrEnum):
    """Why admission decided as it did. Always populated, including on success.

    A decision log that records only failures cannot answer "why was this admitted
    when the machine was full", which is the question asked after an incident.
    """

    CAPACITY_AVAILABLE = "capacity_available"
    QUEUED_BEHIND_WORK = "queued_behind_work"
    TENANT_THROTTLED = "tenant_throttled"
    MEMORY_DENIED = "memory_denied"
    QUEUE_FULL = "queue_full"
    DEADLINE_UNREACHABLE = "deadline_unreachable"
    """Rejected because the predicted wait already exceeds the caller's deadline.
    Admitting it would burn GPU time on an answer nobody will read."""
    NO_ROUTE = "no_route"
    CANCELLED = "cancelled"
    SHUTTING_DOWN = "shutting_down"


class ThrottleReason(StrEnum):
    BUCKET_EMPTY = "bucket_empty"
    BURST_EXCEEDED = "burst_exceeded"


class RejectReason(StrEnum):
    QUEUE_FULL = "queue_full"
    DEADLINE_UNREACHABLE = "deadline_unreachable"
    SHUTTING_DOWN = "shutting_down"


class RoutingFailure(StrEnum):
    UNKNOWN_ALIAS = "unknown_alias"
    NO_READY_RUNNER = "no_ready_runner"
    CAPABILITY_UNMET = "capability_unmet"


@dataclass(frozen=True, slots=True)
class ScheduledRequest:
    """A request with everything scheduling needs, and nothing it does not.

    ``payload`` is the only member that can hold content; the scheduler never reads
    it, and passes it through to the runner untouched.
    """

    ctx: RequestContext
    alias: ModelAlias
    needs: RequiredCapabilities
    payload: ExecuteRequest
    est_prompt_tokens: Tokens
    est_output_tokens: Tokens
    cost: Cost
    priority: Priority
    lease: LeaseId | None = None
    fence: int | None = None


@dataclass(frozen=True, slots=True)
class DecisionInputs:
    """What was true at the moment of the decision.

    Captured as a value rather than re-read when the record is written, because by
    then the machine has moved on and the log would describe a different instant.
    """

    queue_depth: int
    inflight: int
    kv_estimate: Bytes
    tenant_cost_available: Cost
    predicted_wait_ms: Millis


@dataclass(frozen=True, slots=True)
class AdmissionDecision:
    outcome: AdmissionOutcome
    reason: DecisionReason
    predicted_start_ms: Millis | None
    """Surfaced to the desktop so a queued request can say "about 4 seconds" instead of
    appearing to have hung. None only when the request was rejected outright."""
    queue: QueueId | None
    inputs: DecisionInputs


@dataclass(frozen=True, slots=True)
class Throttled:
    reason: ThrottleReason
    retry_after_ms: Millis


@dataclass(frozen=True, slots=True)
class BucketState:
    tenant: TenantId
    available: Cost
    capacity: Cost
    refill_per_second: Cost


@dataclass(frozen=True, slots=True)
class QueueTicket:
    queue: QueueId
    position: int
    predicted_start_ms: Millis


@dataclass(frozen=True, slots=True)
class Rejected:
    reason: RejectReason
    retry_after_ms: Millis | None


@dataclass(frozen=True, slots=True)
class DispatchBudget:
    """How much work the loop may take on this tick.

    Bounded in three dimensions at once, because any single bound is gameable: a token
    budget alone admits one enormous prompt, a count alone admits fifty tiny ones that
    each cost a scheduler round-trip.
    """

    max_requests: int
    max_prefill_tokens: Tokens
    max_cost: Cost

    max_batch_width: int | None = None
    """The MoE latency lever, from ``policy.max_batch_width`` — Arch Rev **C4**.

    Optional, because a model that declares no width has no knee to stay below and a default
    would be a guess about a property of somebody else's artefact.

    ⚠ **A latency control, not a throughput one, and the distinction is the finding.** GPU OS
    §1.4 measured an MoE model at roughly 2.2 GB/step at batch 1 and about 15 GB/step once the
    expert union closes near batch 32. Widening the batch past that point buys aggregate
    throughput and costs every individual stream its time-to-token — so a scheduler maximising
    admitted work will walk straight through the knee and report success while every user waits
    longer.

    Before this field ``DispatchBudget`` was global, which C4 names: *"`max_concurrent_sequences`
    is declared and unconsumed; `DispatchBudget` is global."*"""

    def admits(self, current_batch_width: int) -> bool:
        """Whether another sequence may join the batch.

        Refused rather than clamped. Clamping would silently serve a narrower batch than the
        caller asked for and leave nothing to observe; a refusal is a decision the queue can
        act on and the metrics can count.
        """
        if self.max_batch_width is None:
            return True
        return current_batch_width < self.max_batch_width


@dataclass(frozen=True, slots=True)
class RoutingError:
    failure: RoutingFailure
    alias: ModelAlias


class AdmissionPolicy(Protocol):
    """The single final authority on whether GPU work may proceed.

    Every path — including admin — goes through this. A route that bypasses admission
    is a route that can exhaust the machine.
    """

    async def evaluate(self, req: ScheduledRequest) -> AdmissionDecision: ...


class FairnessPolicy(Protocol):
    """Per-tenant token bucket over prefill cost.

    Deliberately not dominant-resource fairness: DRF needs a credible measure of every
    scarce resource, and on a single-GPU node with one engine the honest measures are
    prefill work and KV bytes. A bucket over the first, with the memory manager
    enforcing the second, is enforceable today. DRF would be theatre.
    """

    def try_charge(self, tenant: TenantId, cost: Cost) -> Outcome[None, Throttled]: ...

    def refund(self, tenant: TenantId, cost: Cost) -> None:
        """Charged at admission, refunded on cancellation or rejection.

        Without the refund, a tenant whose requests are dropped pays for work that
        never ran, and their throughput degrades for reasons they cannot see.
        """

    def snapshot(self, tenant: TenantId) -> BucketState: ...


class QueuePolicy(Protocol):
    async def offer(self, req: ScheduledRequest) -> Outcome[QueueTicket, Rejected]:
        """Bounded. A queue that grows without limit converts a capacity problem into
        a latency problem and then into an out-of-memory problem."""

    async def take(self, budget: DispatchBudget) -> tuple[ScheduledRequest, ...]: ...

    def depth(self, queue: QueueId) -> int: ...


class Router(Protocol):
    async def resolve(
        self, alias: ModelAlias, needs: RequiredCapabilities
    ) -> Outcome[RunnerHandle, RoutingError]: ...
