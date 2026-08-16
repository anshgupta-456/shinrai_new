"""The generation endpoint.

Delegates generation via admission policy and streams chunks using SSE.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from spark.common.cancel import CancelToken
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import ModelAlias, ModelDigest, RequestId, SessionId
from spark.common.units import Nanos, Tokens
from spark.gateway.cancel_watch import aiter_with_disconnect_watch
from spark.gateway.dto.requests import GenerateRequest
from spark.gateway.dto.responses import ErrorResponse, GenerateChunkSSE
from spark.gateway.residency import ensure_alias_ready
from spark.interfaces.runner import ExecuteKind, ExecuteRequest, RequiredCapabilities
from spark.interfaces.scheduler import (
    AdmissionOutcome,
    Cost,
    DecisionReason,
    Priority,
    ScheduledRequest,
)

router = APIRouter(tags=["generate"])

_THROTTLED = 429
_UNAVAILABLE = 503

_CAPACITY_REASONS = frozenset(
    {
        DecisionReason.QUEUE_FULL,
        DecisionReason.NO_ROUTE,
        DecisionReason.SHUTTING_DOWN,
    }
)
"""Rejections that are a property of the server, not of the caller.

503 rather than 429 for all three. ``429`` tells a client it asked too often, which
invites the one behaviour that makes each of these worse — a faster retry. A runtime
with no model loaded, a full queue, or one that is shutting down has a problem the
caller cannot fix by pacing itself.
"""


@router.post("/v1/generate", response_model=None)
async def generate(request: Request, body: GenerateRequest) -> StreamingResponse | JSONResponse:
    deps = request.app.state.deps

    request_id = RequestId(request.state.request_id)
    tenant = request.state.tenant

    deadline = Deadline.after(deps.clock, deps.request_timeout_ms)

    ctx = RequestContext(
        request_id=request_id,
        tenant=tenant,
        session=SessionId(body.session_id) if body.session_id else None,
        workload=WorkloadClass(body.workload_class),
        deadline=deadline,
        received_at_ns=Nanos(deps.clock.now_ns()),
        cancel=CancelToken(),
        attempt=0,
    )

    exec_req = ExecuteRequest(
        kind=ExecuteKind.GENERATE,
        model=ModelDigest(body.model),
        session=ctx.session or SessionId(f"ses-{request_id}"),
        prompt=body.prompt,
        est_prompt_tokens=Tokens(len(body.prompt) // 4 or 1),
        max_output_tokens=Tokens(body.max_tokens),
        stop=tuple(body.stop),
    )

    sched_req = ScheduledRequest(
        ctx=ctx,
        alias=ModelAlias(body.model),
        needs=RequiredCapabilities(),
        payload=exec_req,
        est_prompt_tokens=exec_req.est_prompt_tokens,
        est_output_tokens=exec_req.max_output_tokens,
        cost=Cost(int(exec_req.est_prompt_tokens)),
        priority=Priority.of(ctx.workload),
    )

    future = deps.completions.register(request_id, body.model)

    residency_err = await ensure_alias_ready(
        manager=deps.model_manager_handle,
        enabled=deps.request_path_residency,
        alias=ModelAlias(body.model),
        request_id=request_id,
    )
    if residency_err is not None:
        deps.completions.cancel(request_id)
        return residency_err

    decision = await deps.admission.evaluate(sched_req)

    # AdmissionController enqueues successfully admitted work and returns QUEUE (never ADMIT
    # today). The completion registry is what bridges that async dispatch back to this HTTP
    # call: wait for the scheduler to resolve the future, then stream. Returning 202 on QUEUE
    # abandons the future and makes SSE unreachable for every successful generate.
    if decision.outcome in {AdmissionOutcome.ADMIT, AdmissionOutcome.QUEUE}:

        async def event_generator() -> AsyncIterator[str]:
            chunks = await future

            async def mapped() -> AsyncIterator[str]:
                async for chunk in chunks:
                    sse = GenerateChunkSSE(
                        request_id=str(request_id),
                        sequence=chunk.sequence,
                        text=chunk.text,
                        tokens=int(chunk.tokens),
                        finish_reason=chunk.finish.value if chunk.finish else None,
                    )
                    yield f"data: {sse.model_dump_json()}\n\n"

            async for line in aiter_with_disconnect_watch(request, ctx.cancel, mapped()):
                yield line

        return StreamingResponse(event_generator(), media_type="text/event-stream")

    # Rejected. Discard the future registered above, or a rejected request leaves an
    # entry in the completion registry that nothing will ever resolve — and a second
    # request reusing the id would then be refused as already registered.
    deps.completions.cancel(request_id)

    status = _UNAVAILABLE if decision.reason in _CAPACITY_REASONS else _THROTTLED
    err = ErrorResponse(
        code="spark.request.rejected",
        message=decision.reason.value,
        request_id=str(request_id),
    )
    return JSONResponse(status_code=status, content=err.model_dump())
