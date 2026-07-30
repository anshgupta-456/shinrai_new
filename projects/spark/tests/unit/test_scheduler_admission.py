"""Admission pricing: the two-term cost model, applied to the right model's terms.

These tests exist because the defect they cover was invisible. Admission used to price a
request as ``constant x prompt_tokens``, which is correct-looking arithmetic that is
wrong three separate ways — one global rate for every model, no per-sequence constant
term, and no charge for the output the request is about to generate. Every individual
request was admitted correctly; the pool simply ran out sooner than the ledger said it
should, under load, in production, with nothing to point at.

So the assertions here are about *numbers*, not about outcomes. An outcome test would
have passed against the broken implementation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from spark.common.cancel import CancelReason, CancelToken
from spark.common.clock import Clock, FakeClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import LeaseId, ModelAlias, RequestId, TenantId
from spark.common.result import Ok, Outcome
from spark.common.units import Bytes, Millis, Nanos, Tokens
from spark.interfaces.memory import (
    Denial,
    KVSpec,
    MemoryBudgetManager,
    Quarantine,
    Reservation,
    ReservationRequest,
)
from spark.interfaces.runner import ExecuteKind, ExecuteRequest, RequiredCapabilities
from spark.interfaces.scheduler import (
    AdmissionOutcome,
    Cost,
    DecisionReason,
    Priority,
    ScheduledRequest,
)
from spark.memory.budget import InMemoryBudgetManager
from spark.memory.kv_cost import (
    ANCHOR_KV_BYTES_PER_TOKEN,
    ANCHOR_KV_SEQ_CONST_BYTES,
    KVTerms,
    TwoTermKVCostModel,
)
from spark.observability.decisions import StructlogDecisionLog
from spark.observability.metrics import NullMetricsSink
from spark.scheduler.admission import AdmissionController
from spark.scheduler.fairness import TokenBucketFairness
from spark.scheduler.queues import BoundedQueuePolicy
from tests.fixtures.memory import manager, policy

ALIAS: Final = ModelAlias("shinrai-genius")
TENANT: Final = TenantId("desktop-a")


class _Specs:
    """A ``KVSpecSource`` that answers for one alias and nothing else."""

    def __init__(self, spec: KVSpec | None) -> None:
        self._spec = spec
        self.asked: list[ModelAlias] = []

    async def kv_spec(self, alias: ModelAlias) -> KVSpec | None:
        self.asked.append(alias)
        return self._spec


@dataclass
class _RecordingMemory:
    """A budget manager that grants everything and remembers what it was asked for.

    Granting unconditionally is the point: these tests are about the *size* of the
    reservation, and a manager that could refuse would let a wrong number pass as a
    denial.
    """

    requests: list[ReservationRequest]

    async def try_reserve(self, req: ReservationRequest) -> Outcome[Reservation, Denial]:
        self.requests.append(req)
        inner = manager(budget=policy())
        return await inner.try_reserve(req)

    # These signatures mirror `MemoryBudgetManager` exactly rather than widening to `object`.
    # Widening looks harmless on a test double — a parameter that accepts more is usually
    # safe — but `commit` returned `Outcome[None, object]`, and a *return* type may only
    # narrow. That made the class fail to satisfy the Protocol, so every `_controller(...)`
    # call passing it was an unchecked argument: mypy could not verify the double still
    # matched the interface it stands in for, which is the one thing a double must do.
    async def commit(self, lease: LeaseId, actual_bytes: Bytes) -> Outcome[None, Quarantine]:
        del lease, actual_bytes
        return Ok(None)

    async def release(self, lease: LeaseId, *, zeroize: bool) -> None:
        del lease, zeroize

    async def renew(self, lease: LeaseId) -> Outcome[Reservation, Denial]:
        raise NotImplementedError


def _controller(
    spec: KVSpec | None,
    *,
    clock: Clock | None = None,
    memory: MemoryBudgetManager | None = None,
) -> tuple[AdmissionController, _Specs]:
    the_clock = clock if clock is not None else FakeClock()
    specs = _Specs(spec)
    controller = AdmissionController(
        fairness=TokenBucketFairness(
            capacity=Cost(10_000_000), refill_per_second=Cost(10_000_000), clock=the_clock
        ),
        memory=memory
        if memory is not None
        else InMemoryBudgetManager(
            policy(total=Bytes(1 << 40), reserve=Bytes(1 << 20), kv_pool=Bytes(1 << 39)),
            the_clock,
            NullMetricsSink(),
        ),
        queues=BoundedQueuePolicy(depths=dict.fromkeys(WorkloadClass, 64), clock=the_clock),
        decisions=StructlogDecisionLog(NullMetricsSink()),
        metrics=NullMetricsSink(),
        clock=the_clock,
        timeout_ms=Millis(200),
        cost_model=TwoTermKVCostModel(),
        kv_specs=specs,
    )
    return controller, specs


def _request(
    clock: Clock, *, prompt: int, output: int, alias: ModelAlias = ALIAS
) -> ScheduledRequest:
    ctx = RequestContext(
        request_id=RequestId("req-1"),
        tenant=TENANT,
        session=None,
        workload=WorkloadClass.INTERACTIVE,
        deadline=Deadline.after(clock, Millis(30_000)),
        received_at_ns=Nanos(clock.now_ns()),
        cancel=CancelToken(),
        attempt=0,
    )
    payload = ExecuteRequest(
        kind=ExecuteKind.GENERATE,
        model="sha256:" + "a" * 64,  # type: ignore[arg-type]  # a digest-shaped literal
        session=ctx.session or "ses-1",  # type: ignore[arg-type]
        prompt="",
        est_prompt_tokens=Tokens(prompt),
        max_output_tokens=Tokens(output),
    )
    return ScheduledRequest(
        ctx=ctx,
        alias=alias,
        needs=RequiredCapabilities(),
        payload=payload,
        est_prompt_tokens=Tokens(prompt),
        est_output_tokens=Tokens(output),
        cost=Cost(prompt),
        priority=Priority.of(ctx.workload),
    )


# -- the reservation is priced through the cost model -----------------------------------


async def test_the_reservation_is_the_two_term_estimate_not_a_flat_rate() -> None:
    """Both terms, against the anchor's real coefficients.

    The old formula would have reserved ``64 x 1000`` here — 64 KB against an actual
    139 MB. The gap is the constant term, and it is charged once per sequence.
    """
    memory = _RecordingMemory(requests=[])
    controller, _ = _controller(KVTerms.anchor(), memory=memory)

    await controller.evaluate(_request(FakeClock(), prompt=1_000, output=100))

    expected = 1_100 * int(ANCHOR_KV_BYTES_PER_TOKEN) + int(ANCHOR_KV_SEQ_CONST_BYTES)
    assert int(memory.requests[0].requested) == expected


async def test_output_tokens_are_charged_because_kv_grows_into_them() -> None:
    """Charging the prompt alone under-reserves by the length of the answer."""
    memory = _RecordingMemory(requests=[])
    controller, _ = _controller(KVTerms.anchor(), memory=memory)

    await controller.evaluate(_request(FakeClock(), prompt=500, output=0))
    await controller.evaluate(_request(FakeClock(), prompt=500, output=500))

    short, long = (int(req.requested) for req in memory.requests)
    assert long - short == 500 * int(ANCHOR_KV_BYTES_PER_TOKEN)


async def test_the_constant_term_is_charged_once_per_request() -> None:
    """Two sequences cost two constants — the many-small-sessions case.

    This is the shape of load the product creates most of, and the one a total-tokens
    model cannot see: the linear terms are identical and the real footprints differ by a
    whole constant.
    """
    memory = _RecordingMemory(requests=[])
    controller, _ = _controller(KVTerms.anchor(), memory=memory)

    await controller.evaluate(_request(FakeClock(), prompt=2_000, output=0))
    await controller.evaluate(_request(FakeClock(), prompt=1_000, output=0))
    await controller.evaluate(_request(FakeClock(), prompt=1_000, output=0))

    one_long, *two_short = (int(req.requested) for req in memory.requests)
    assert sum(two_short) - one_long == int(ANCHOR_KV_SEQ_CONST_BYTES)


async def test_each_model_is_priced_with_its_own_terms() -> None:
    """A second model must not be priced with the first one's arithmetic."""
    cheap = KVTerms(kv_bytes_per_token=Bytes(10), kv_seq_const_bytes=Bytes(0))
    memory = _RecordingMemory(requests=[])
    controller, _ = _controller(cheap, memory=memory)

    await controller.evaluate(_request(FakeClock(), prompt=100, output=0))

    assert int(memory.requests[0].requested) == 1_000


# -- an unpriceable request is refused, not estimated -----------------------------------


async def test_an_alias_that_resolves_to_nothing_is_refused_with_no_route() -> None:
    controller, specs = _controller(None)

    decision = await controller.evaluate(_request(FakeClock(), prompt=100, output=10))

    assert decision.outcome is AdmissionOutcome.REJECT
    assert decision.reason is DecisionReason.NO_ROUTE
    assert specs.asked == [ALIAS]


async def test_an_unpriceable_request_does_not_reserve_anything() -> None:
    """Fail closed, and fail cheaply.

    A default rate here would be a guess about how much memory to grant a process the
    runtime did not build, and the two ways of guessing wrong are a rejected request
    that would have fit and a kill that takes every other tenant's work with it.
    """
    memory = _RecordingMemory(requests=[])
    controller, _ = _controller(None, memory=memory)

    await controller.evaluate(_request(FakeClock(), prompt=100, output=10))

    assert memory.requests == []


async def test_an_unpriceable_request_does_not_spend_the_tenants_bucket() -> None:
    """Pricing precedes the fairness charge for exactly this reason.

    A tenant whose requests are all being refused for a server-side reason must not also
    find its burst allowance gone when the model finally loads.
    """
    clock = FakeClock()
    fairness = TokenBucketFairness(capacity=Cost(1_000), refill_per_second=Cost(1), clock=clock)
    controller = AdmissionController(
        fairness=fairness,
        memory=InMemoryBudgetManager(policy(), clock, NullMetricsSink()),
        queues=BoundedQueuePolicy(depths=dict.fromkeys(WorkloadClass, 64), clock=clock),
        decisions=StructlogDecisionLog(NullMetricsSink()),
        metrics=NullMetricsSink(),
        clock=clock,
        timeout_ms=Millis(200),
        cost_model=TwoTermKVCostModel(),
        kv_specs=_Specs(None),
    )

    before = fairness.snapshot(TENANT).available
    await controller.evaluate(_request(clock, prompt=500, output=0))

    assert fairness.snapshot(TENANT).available == before


# -- the estimate reaches the decision record -------------------------------------------


async def test_the_decision_records_the_estimate_it_decided_on() -> None:
    """An admission decision whose inputs are not recorded cannot be reviewed later.

    The estimate is the single most useful number in the record: it is what the ledger
    was told, and an incident is usually the discovery that it was wrong.
    """
    controller, _ = _controller(KVTerms.anchor())

    decision = await controller.evaluate(_request(FakeClock(), prompt=1_000, output=100))

    expected = 1_100 * int(ANCHOR_KV_BYTES_PER_TOKEN) + int(ANCHOR_KV_SEQ_CONST_BYTES)
    assert int(decision.inputs.kv_estimate) == expected


# -- a denied reservation still rolls the tenant back -----------------------------------


async def test_a_memory_denial_refunds_the_fairness_charge() -> None:
    clock = FakeClock()
    fairness = TokenBucketFairness(capacity=Cost(1_000_000), refill_per_second=Cost(1), clock=clock)
    tiny = InMemoryBudgetManager(
        policy(total=Bytes(4_096), reserve=Bytes(1_024), kv_pool=Bytes(2_048)),
        clock,
        NullMetricsSink(),
    )
    controller = AdmissionController(
        fairness=fairness,
        memory=tiny,
        queues=BoundedQueuePolicy(depths=dict.fromkeys(WorkloadClass, 64), clock=clock),
        decisions=StructlogDecisionLog(NullMetricsSink()),
        metrics=NullMetricsSink(),
        clock=clock,
        timeout_ms=Millis(200),
        cost_model=TwoTermKVCostModel(),
        kv_specs=_Specs(KVTerms.anchor()),
    )

    before = fairness.snapshot(TENANT).available
    decision = await controller.evaluate(_request(clock, prompt=1_000, output=0))

    assert decision.reason is DecisionReason.MEMORY_DENIED
    assert fairness.snapshot(TENANT).available == before


async def test_a_cancelled_request_is_refused_before_anything_is_asked() -> None:
    """Cancellation stays first, because it is the only check that costs nothing.

    Pricing now sits at step two, so the ordering is worth pinning: a client that has
    already gone should not cause a registry lookup, let alone a reservation.
    """
    memory = _RecordingMemory(requests=[])
    controller, specs = _controller(KVTerms.anchor(), memory=memory)
    req = _request(FakeClock(), prompt=100, output=0)
    req.ctx.cancel.cancel(CancelReason.CLIENT_GONE)

    decision = await controller.evaluate(req)

    assert decision.reason is DecisionReason.CANCELLED
    assert specs.asked == []
    assert memory.requests == []


async def test_a_live_request_is_priced_rather_than_refused() -> None:
    """The control for the test above: without cancellation, the lookup does happen."""
    memory = _RecordingMemory(requests=[])
    controller, specs = _controller(KVTerms.anchor(), memory=memory)

    decision = await controller.evaluate(_request(FakeClock(), prompt=100, output=0))

    assert decision.reason is not DecisionReason.CANCELLED
    assert specs.asked == [ALIAS]
    assert len(memory.requests) == 1
