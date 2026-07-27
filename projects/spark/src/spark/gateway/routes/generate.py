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
from spark.gateway.dto.requests import GenerateRequest
from spark.gateway.dto.responses import AdmissionResponse, ErrorResponse, GenerateChunkSSE
from spark.interfaces.runner import ExecuteKind, ExecuteRequest, RequiredCapabilities
from spark.interfaces.scheduler import AdmissionOutcome, Cost, Priority, ScheduledRequest

router = APIRouter(tags=["generate"])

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

    future = deps.completions.register(request_id)
    decision = await deps.admission.evaluate(sched_req)

    if decision.outcome == AdmissionOutcome.ADMIT:
        async def event_generator() -> AsyncIterator[str]:
            chunks = await future
            async for chunk in chunks:
                sse = GenerateChunkSSE(
                    request_id=str(request_id),
                    sequence=chunk.sequence,
                    text=chunk.text,
                    tokens=int(chunk.tokens),
                    finish_reason=chunk.finish.value if chunk.finish else None,
                )
                yield f"data: {sse.model_dump_json()}\n\n"

        return StreamingResponse(event_generator(), media_type="text/event-stream")
    if decision.outcome == AdmissionOutcome.QUEUE:
        res = AdmissionResponse(
            request_id=str(request_id),
            outcome=decision.outcome.value,
            predicted_start_ms=decision.predicted_start_ms,
            reason=decision.reason.value,
        )
        return JSONResponse(status_code=202, content=res.model_dump())
    status = 503 if decision.reason.value == "queue_full" else 429
    err = ErrorResponse(
        code="spark.request.rejected",
        message=decision.reason.value,
        request_id=str(request_id),
    )
    return JSONResponse(status_code=status, content=err.model_dump())
