"""The decision log: one record per admission decision, and a counter beside it.

Both, not either. The counter answers "how often are we rejecting, and why" at a
glance and cheaply; the record answers "what was true when *this* request was decided",
which is the only thing that helps when a specific user reports that the system felt
broken at 14:07.

Every field written here is an id, an enum, or a number, so the record survives
redaction intact. That is a property of ``AdmissionDecision`` and ``DecisionInputs``
rather than care taken at this call site.
"""

from __future__ import annotations

from typing import Any, Final

from spark.interfaces.metrics import MetricsSink
from spark.interfaces.scheduler import AdmissionDecision, ScheduledRequest
from spark.observability.logging import get_logger
from spark.observability.metrics import metric_name

COMPONENT: Final = "scheduler.decisions"
DECISIONS_TOTAL: Final = metric_name("scheduler", "decisions_total")


class StructlogDecisionLog:
    """The only implementation. There is deliberately no null variant."""

    def __init__(self, metrics: MetricsSink, logger: Any | None = None) -> None:
        self._log = logger if logger is not None else get_logger(COMPONENT)
        self._metrics = metrics

    def record(self, req: ScheduledRequest, decision: AdmissionDecision) -> None:
        inputs = decision.inputs
        self._log.info(
            "admission_decision",
            outcome=decision.outcome.value,
            reason=decision.reason.value,
            predicted_start_ms=decision.predicted_start_ms,
            queue=decision.queue,
            model_alias=req.alias,
            workload=req.ctx.workload.value,
            cost=int(req.cost),
            tokens=int(req.est_prompt_tokens),
            depth=inputs.queue_depth,
            inflight=inputs.inflight,
            bytes=int(inputs.kv_estimate),
        )
        # Labels are the decision's shape, never its subject: outcome, reason and
        # workload are three small closed sets, so the series count stays bounded.
        self._metrics.counter(
            DECISIONS_TOTAL,
            {
                "outcome": decision.outcome.value,
                "reason": decision.reason.value,
                "workload": req.ctx.workload.value,
            },
        ).inc()
