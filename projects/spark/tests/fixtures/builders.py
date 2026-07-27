"""Builders for the value objects that appear in most tests.

Every parameter has a default, so a test states only the field it is about. A test that
has to spell out eight unrelated fields to assert one of them hides its own subject.
"""

from __future__ import annotations

from spark.common.cancel import CancelToken
from spark.common.clock import Clock, FakeClock
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import (
    ModelAlias,
    ModelDigest,
    QueueId,
    RequestId,
    SessionId,
    TenantId,
    new_request_id,
)
from spark.common.units import Bytes, Millis, Tokens
from spark.interfaces.runner import (
    ExecuteKind,
    ExecuteRequest,
    RequiredCapabilities,
)
from spark.interfaces.scheduler import (
    AdmissionDecision,
    AdmissionOutcome,
    Cost,
    DecisionInputs,
    DecisionReason,
    Priority,
    ScheduledRequest,
)

DIGEST = ModelDigest("sha256:" + "ab" * 32)
ALIAS = ModelAlias("chat-default")


def make_context(
    clock: Clock | None = None,
    *,
    tenant: str = "tenant-a",
    workload: WorkloadClass = WorkloadClass.INTERACTIVE,
    budget: Millis = Millis(30_000),
    session: str | None = None,
    attempt: int = 0,
    request_id: str | None = None,
) -> RequestContext:
    the_clock = clock if clock is not None else FakeClock()
    return RequestContext(
        request_id=RequestId(request_id) if request_id else new_request_id(the_clock),
        tenant=TenantId(tenant),
        session=SessionId(session) if session else None,
        workload=workload,
        deadline=Deadline.after(the_clock, budget),
        received_at_ns=the_clock.now_ns(),
        cancel=CancelToken(),
        attempt=attempt,
    )


def make_execute_request(
    *,
    kind: ExecuteKind = ExecuteKind.GENERATE,
    prompt: str = "hello",
    prompt_tokens: int = 128,
    max_output_tokens: int = 256,
    session: str = "01SESSION0000000000000000",
) -> ExecuteRequest:
    return ExecuteRequest(
        kind=kind,
        model=DIGEST,
        session=SessionId(session),
        prompt=prompt,
        est_prompt_tokens=Tokens(prompt_tokens),
        max_output_tokens=Tokens(max_output_tokens),
    )


def make_scheduled_request(
    ctx: RequestContext | None = None,
    *,
    alias: ModelAlias = ALIAS,
    prompt_tokens: int = 128,
    output_tokens: int = 256,
    cost: int | None = None,
    needs: RequiredCapabilities | None = None,
) -> ScheduledRequest:
    context = ctx if ctx is not None else make_context()
    return ScheduledRequest(
        ctx=context,
        alias=alias,
        needs=needs if needs is not None else RequiredCapabilities(),
        payload=make_execute_request(prompt_tokens=prompt_tokens),
        est_prompt_tokens=Tokens(prompt_tokens),
        est_output_tokens=Tokens(output_tokens),
        cost=Cost(cost if cost is not None else prompt_tokens),
        priority=Priority.of(context.workload),
    )


def make_decision(
    *,
    outcome: AdmissionOutcome = AdmissionOutcome.QUEUE,
    reason: DecisionReason = DecisionReason.QUEUED_BEHIND_WORK,
    predicted_start_ms: int | None = 0,
    queue: str | None = "interactive",
) -> AdmissionDecision:
    return AdmissionDecision(
        outcome=outcome,
        reason=reason,
        predicted_start_ms=Millis(predicted_start_ms) if predicted_start_ms is not None else None,
        queue=QueueId(queue) if queue else None,
        inputs=DecisionInputs(
            queue_depth=1,
            inflight=2,
            kv_estimate=Bytes(3 * 1024 * 1024),
            tenant_cost_available=Cost(1024),
            predicted_wait_ms=Millis(0),
        ),
    )


class RecordingDecisionSink:
    """Collects decisions so a test can assert on the reason directly."""

    def __init__(self) -> None:
        self.records: list[tuple[ScheduledRequest, AdmissionDecision]] = []

    def record(self, req: ScheduledRequest, decision: AdmissionDecision) -> None:
        self.records.append((req, decision))

    @property
    def reasons(self) -> list[DecisionReason]:
        return [decision.reason for _, decision in self.records]
