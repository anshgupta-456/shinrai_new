"""The OCR endpoint — the first producer of ``ExecuteKind.OCR``.

Structurally the same route as ``/v1/embed``: it builds a ``RequestContext``, an
``ExecuteRequest`` and a ``ScheduledRequest``, and asks admission. OCR returns text through
``execute`` → ``Chunk``, so this route aggregates the stream into one JSON body rather than
SSE — architectural proof, not a product document viewer.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from spark.common.cancel import CancelToken
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import ModelAlias, ModelDigest, RequestId, SessionId
from spark.common.units import Nanos, Tokens
from spark.gateway.cancel_watch import aiter_with_disconnect_watch
from spark.gateway.dto.requests import OcrRequest
from spark.gateway.dto.responses import ErrorResponse, OcrResponse
from spark.gateway.residency import ensure_alias_ready
from spark.interfaces.runner import Chunk, ExecuteKind, ExecuteRequest
from spark.interfaces.scheduler import AdmissionOutcome, DecisionReason
from spark.scheduler.request import build_scheduled_request

router = APIRouter(tags=["ocr"])

_THROTTLED = 429
_UNAVAILABLE = 503
_INTERNAL = 500

_CAPACITY_REASONS = frozenset(
    {
        DecisionReason.QUEUE_FULL,
        DecisionReason.NO_ROUTE,
        DecisionReason.SHUTTING_DOWN,
    }
)

_TOKENS_PER_CHAR = 4
_DEFAULT_MAX_TOKENS = 256


@router.post("/v1/ocr", response_model=None)
async def ocr(request: Request, body: OcrRequest) -> JSONResponse:
    deps = request.app.state.deps

    request_id = RequestId(request.state.request_id)
    ctx = RequestContext(
        request_id=request_id,
        tenant=request.state.tenant,
        session=SessionId(body.session_id) if body.session_id else None,
        workload=WorkloadClass(body.workload_class),
        deadline=Deadline.after(deps.clock, deps.request_timeout_ms),
        received_at_ns=Nanos(deps.clock.now_ns()),
        cancel=CancelToken(),
        attempt=0,
    )

    est_tokens = Tokens(len(body.input) // _TOKENS_PER_CHAR or 1)
    exec_req = ExecuteRequest(
        kind=ExecuteKind.OCR,
        model=ModelDigest(body.model),
        session=ctx.session or SessionId(f"ses-{request_id}"),
        prompt=body.input,
        est_prompt_tokens=est_tokens,
        max_output_tokens=Tokens(_DEFAULT_MAX_TOKENS),
    )

    sched_req = build_scheduled_request(ctx, exec_req, ModelAlias(body.model))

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

    # Same as /v1/generate: QUEUE means admitted-and-enqueued; await the completion.
    if decision.outcome in {AdmissionOutcome.ADMIT, AdmissionOutcome.QUEUE}:
        stream = await future
        parts: list[str] = []
        tokens = 0
        async for result in aiter_with_disconnect_watch(request, ctx.cancel, stream):
            if not isinstance(result, Chunk):
                return _error(
                    request_id, _INTERNAL, "spark.dispatch.mismatch", type(result).__name__
                )
            parts.append(result.text)
            tokens += int(result.tokens)
        if ctx.cancel.cancelled:
            return _error(request_id, _THROTTLED, "spark.request.cancelled", "client_gone")
        if not parts:
            return _error(request_id, _INTERNAL, "spark.dispatch.empty", "no result was produced")
        return JSONResponse(
            status_code=200,
            content=OcrResponse(
                request_id=str(request_id),
                text="".join(parts),
                tokens=tokens,
            ).model_dump(),
        )

    deps.completions.cancel(request_id)
    status = _UNAVAILABLE if decision.reason in _CAPACITY_REASONS else _THROTTLED
    return _error(request_id, status, "spark.request.rejected", decision.reason.value)


def _error(request_id: RequestId, status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=ErrorResponse(code=code, message=message, request_id=str(request_id)).model_dump(),
    )
