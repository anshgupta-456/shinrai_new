"""Admission control: the single final authority on whether GPU work may proceed.

Every path — including admin — goes through admission. A route that bypasses it is
a route that can exhaust the machine.

The flow is:
1. Check cancellation (free)
2. Price the request through the KV cost model, against the target model's own terms
3. Check fairness (charged against the tenant's token bucket)
4. Reserve the priced bytes
5. Enqueue (bounded depth per workload class)
6. Record the decision
7. On any denial, roll back previous steps

**Step 2 is why this module exists in the shape it does.** An earlier version multiplied
a constructor constant by the prompt length, which is wrong three times over: it charges
one global rate for every model, it omits the per-sequence constant term, and it ignores
the output the request is about to generate. On a model whose local-window constant is
116 MB per sequence, thirty concurrent short sessions under-reserve by several gigabytes
— and the under-reservation is invisible, because every individual request was admitted
correctly. Pricing goes through :class:`KVCostModel` against the specific model's
declared terms, or the request is refused.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.ids import ComponentId
from spark.common.result import Err
from spark.common.units import Bytes, Millis, Tokens
from spark.interfaces.decisions import DecisionSink
from spark.interfaces.engine import EngineState
from spark.interfaces.lifecycle import Component
from spark.interfaces.memory import (
    KVCostModel,
    KVSpecSource,
    MemoryBudgetManager,
    PoolId,
    ReservationRequest,
)
from spark.interfaces.metrics import MetricsSink
from spark.interfaces.scheduler import (
    AdmissionDecision,
    AdmissionOutcome,
    AdmissionPolicy,
    DecisionInputs,
    DecisionReason,
    FairnessPolicy,
    QueuePolicy,
    ScheduledRequest,
)
from spark.observability.logging import get_logger

_log = get_logger("scheduler.admission")


class AdmissionController:
    """Implements :class:`AdmissionPolicy` and :class:`Component`.

    In Phase 1 no alias resolves to a model, so every request is refused with
    ``no_route``. That is the honest answer and not a degradation: a runtime with an
    empty registry cannot price work, and the path that says so is the same path that
    will admit work once a manifest exists.
    """

    def __init__(  # noqa: PLR0913 — nine injected collaborators, no defaults, one caller
        self,
        *,
        fairness: FairnessPolicy,
        memory: MemoryBudgetManager,
        queues: QueuePolicy,
        decisions: DecisionSink,
        metrics: MetricsSink,
        clock: Clock,
        timeout_ms: Millis,
        cost_model: KVCostModel,
        kv_specs: KVSpecSource,
        get_engine_state: Callable[[], EngineState] | None = None,
    ) -> None:
        self._fairness = fairness
        self._memory = memory
        self._queues = queues
        self._decisions = decisions
        self._metrics = metrics
        self._clock = clock
        self._timeout_ms = timeout_ms
        self._cost_model = cost_model
        self._kv_specs = kv_specs
        self._get_engine_state = get_engine_state
        self._id = ComponentId("scheduler.admission")

    @property
    def component_id(self) -> ComponentId:
        return self._id

    async def start(self) -> None:
        _log.info("admission_controller_started")

    async def stop(self, deadline: Deadline) -> None:
        del deadline
        _log.info("admission_controller_stopped")

    async def evaluate(  # noqa: PLR0911 — one return per refusal reason, by design
        self, req: ScheduledRequest
    ) -> AdmissionDecision:
        # --- 1. Cancellation check (free) ---
        if req.ctx.cancel.cancelled:
            return self._record(
                req,
                AdmissionOutcome.REJECT,
                DecisionReason.CANCELLED,
                kv_estimate=Bytes(0),
            )

        tenant = req.ctx.tenant

        # --- 2. Engine state gate (M5) ---
        if self._get_engine_state is not None:
            state = self._get_engine_state()
            if state in {EngineState.LOST, EngineState.ABSENT, EngineState.DRAINING}:
                return self._record(
                    req,
                    AdmissionOutcome.REJECT,
                    DecisionReason.NO_ROUTE,
                    kv_estimate=Bytes(0),
                )

        # --- 3. Price the request, or refuse it ---
        # Before the fairness charge, so that an unpriceable request does not spend a
        # tenant's bucket on work that was never going to be admitted.
        spec = await self._kv_specs.kv_spec(req.alias)
        if spec is None:
            return self._record(
                req,
                AdmissionOutcome.REJECT,
                DecisionReason.NO_ROUTE,
                kv_estimate=Bytes(0),
            )

        # One request is one sequence, so the constant term is charged once — which is
        # the whole reason `admit_estimate` takes a tuple rather than a token total.
        # Output tokens are included because KV grows to prompt + output; charging the
        # prompt alone under-reserves by the length of the answer.
        est_kv = self._cost_model.admit_estimate(
            spec, (Tokens(int(req.est_prompt_tokens) + int(req.est_output_tokens)),)
        )

        # --- 3. Fairness charge ---
        throttle_outcome = self._fairness.try_charge(tenant, req.cost)
        if isinstance(throttle_outcome, Err):
            return self._record(
                req,
                AdmissionOutcome.REJECT,
                DecisionReason.TENANT_THROTTLED,
                kv_estimate=est_kv,
            )

        # --- 4. Memory reservation ---
        res_req = ReservationRequest(
            tenant=tenant,
            pool=PoolId.KV,
            requested=est_kv,
            workload=req.ctx.workload,
            ttl=self._timeout_ms,
        )
        mem_outcome = await self._memory.try_reserve(res_req)
        if isinstance(mem_outcome, Err):
            self._fairness.refund(tenant, req.cost)
            return self._record(
                req,
                AdmissionOutcome.REJECT,
                DecisionReason.MEMORY_DENIED,
                kv_estimate=est_kv,
            )

        reservation = mem_outcome.value

        # --- 5. Enqueue ---
        req = dataclasses.replace(req, lease=reservation.lease, fence=reservation.fence)
        offer_outcome = await self._queues.offer(req)
        if isinstance(offer_outcome, Err):
            await self._memory.release(reservation.lease, zeroize=False)
            self._fairness.refund(tenant, req.cost)
            return self._record(
                req,
                AdmissionOutcome.REJECT,
                DecisionReason.QUEUE_FULL,
                kv_estimate=est_kv,
            )

        ticket = offer_outcome.value
        # Named for what it is: `state` already means the engine's state in this method, and
        # reusing it for the fairness bucket is how a type checker found a bug a reader would
        # not have.
        bucket = self._fairness.snapshot(tenant)
        q_depth = self._queues.depth(ticket.queue)

        inputs = DecisionInputs(
            queue_depth=q_depth,
            inflight=0,
            kv_estimate=est_kv,
            tenant_cost_available=bucket.available,
            predicted_wait_ms=ticket.predicted_start_ms,
        )

        dec = AdmissionDecision(
            outcome=AdmissionOutcome.QUEUE,
            reason=DecisionReason.QUEUED_BEHIND_WORK,
            predicted_start_ms=ticket.predicted_start_ms,
            queue=ticket.queue,
            inputs=inputs,
        )
        self._decisions.record(req, dec)
        return dec

    # --- helpers ---

    def _record(
        self,
        req: ScheduledRequest,
        outcome: AdmissionOutcome,
        reason: DecisionReason,
        *,
        kv_estimate: Bytes,
    ) -> AdmissionDecision:
        bucket = self._fairness.snapshot(req.ctx.tenant)
        inputs = DecisionInputs(
            queue_depth=0,
            inflight=0,
            kv_estimate=kv_estimate,
            tenant_cost_available=bucket.available,
            predicted_wait_ms=Millis(0),
        )
        dec = AdmissionDecision(
            outcome=outcome,
            reason=reason,
            predicted_start_ms=None,
            queue=None,
            inputs=inputs,
        )
        self._decisions.record(req, dec)
        return dec


_adm: type[AdmissionPolicy] = AdmissionController  # structural conformance
_cmp: type[Component] = AdmissionController
