"""Admission control: the single final authority on whether GPU work may proceed.

Every path — including admin — goes through admission. A route that bypasses it is
a route that can exhaust the machine.

The flow is:
1. Check cancellation (free)
2. Check fairness (charged against the tenant's token bucket)
3. Reserve memory (est KV bytes via kv_bytes_per_token x prompt tokens)
4. Enqueue (bounded depth per workload class)
5. Record the decision
6. On any denial, roll back previous steps
"""

from __future__ import annotations

from spark.common.clock import Clock
from spark.common.context import Deadline
from spark.common.ids import ComponentId
from spark.common.result import Err
from spark.common.units import Bytes, Millis
from spark.interfaces.decisions import DecisionSink
from spark.interfaces.lifecycle import Component
from spark.interfaces.memory import MemoryBudgetManager, PoolId, ReservationRequest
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

    Phase 1 uses ``kv_bytes_per_token=0`` since NullRunner has no real KV. The
    memory reservation is then zero — honest, because Phase 1 has no GPU memory
    to partition.
    """

    def __init__(
        self,
        *,
        fairness: FairnessPolicy,
        memory: MemoryBudgetManager,
        queues: QueuePolicy,
        decisions: DecisionSink,
        metrics: MetricsSink,
        clock: Clock,
        timeout_ms: Millis,
        kv_bytes_per_token: Bytes = Bytes(64),
    ) -> None:
        self._fairness = fairness
        self._memory = memory
        self._queues = queues
        self._decisions = decisions
        self._metrics = metrics
        self._clock = clock
        self._timeout_ms = timeout_ms
        self._kv_bytes_per_token = kv_bytes_per_token
        self._id = ComponentId("scheduler.admission")

    @property
    def component_id(self) -> ComponentId:
        return self._id

    async def start(self) -> None:
        _log.info("admission_controller_started")

    async def stop(self, deadline: Deadline) -> None:
        del deadline
        _log.info("admission_controller_stopped")

    async def evaluate(self, req: ScheduledRequest) -> AdmissionDecision:
        # --- 1. Cancellation check (free) ---
        if req.ctx.cancel.cancelled:
            return self._record(
                req,
                AdmissionOutcome.REJECT,
                DecisionReason.CANCELLED,
                kv_estimate=Bytes(0),
            )

        tenant = req.ctx.tenant

        # --- 2. Fairness charge ---
        throttle_outcome = self._fairness.try_charge(tenant, req.cost)
        if isinstance(throttle_outcome, Err):
            return self._record(
                req,
                AdmissionOutcome.REJECT,
                DecisionReason.TENANT_THROTTLED,
                kv_estimate=Bytes(0),
            )

        # --- 3. Memory reservation ---
        est_kv = Bytes(int(self._kv_bytes_per_token) * int(req.est_prompt_tokens))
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

        # --- 4. Enqueue ---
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
        state = self._fairness.snapshot(tenant)
        q_depth = self._queues.depth(ticket.queue)

        inputs = DecisionInputs(
            queue_depth=q_depth,
            inflight=0,
            kv_estimate=est_kv,
            tenant_cost_available=state.available,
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
        state = self._fairness.snapshot(req.ctx.tenant)
        inputs = DecisionInputs(
            queue_depth=0,
            inflight=0,
            kv_estimate=kv_estimate,
            tenant_cost_available=state.available,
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
