"""The reranking endpoint — the first producer of ``ExecuteKind.RERANK``.

Structurally the same route as ``/v1/embed`` and deliberately so: it builds a
``RequestContext``, an ``ExecuteRequest`` and a ``ScheduledRequest``, and asks admission. There is
no path from here to a runner that skips that, because *"a route that bypasses admission is a
route that can exhaust the machine"* — and a reranking request costs real device memory whether
or not it streams.

## The differences from embedding, and they are in the request and response

**It carries passages.** A cross-encoder scores a query against each passage, so both must arrive
together. ``ExecuteRequest.passages`` carries them — the additive field ABI v3 introduced rather
than a second request type.

**Its response carries scores, not vectors.** ``RerankResult`` is narrowed here — the one place
that narrows, as with embedding — and the scores are returned in passage order (index-aligned),
because ranking is a presentation concern that belongs to the caller.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from spark.common.cancel import CancelToken
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import ModelAlias, ModelDigest, RequestId, SessionId
from spark.common.units import Nanos, Tokens
from spark.gateway.cancel_watch import aiter_with_disconnect_watch
from spark.gateway.dto.requests import RerankRequest
from spark.gateway.dto.responses import (
    ErrorResponse,
    RerankResponse,
    RerankResultItem,
)
from spark.gateway.residency import ensure_alias_ready
from spark.interfaces.runner import ExecuteKind, ExecuteRequest, RerankResult
from spark.interfaces.scheduler import AdmissionOutcome, DecisionReason
from spark.scheduler.request import build_scheduled_request

router = APIRouter(tags=["rerank"])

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
"""Rejections that are a property of the server, not of the caller — as in ``/v1/generate``.

503 rather than 429 for all three, for the same reason: 429 tells a client it asked too often,
which invites a faster retry, and none of these is fixable by pacing.
"""

_TOKENS_PER_CHAR = 4
"""The same crude estimate ``/v1/generate`` uses. A real count needs the model's tokenizer, which
`runtime.tokenizer` now names but nothing loads yet; until then both routes estimate the same way,
so neither is priced against a different ruler."""


@router.post("/v1/rerank", response_model=None)
async def rerank(request: Request, body: RerankRequest) -> JSONResponse:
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

    est_tokens = Tokens(
        (len(body.query) + sum(len(p) for p in body.passages)) // _TOKENS_PER_CHAR or 1
    )
    exec_req = ExecuteRequest(
        kind=ExecuteKind.RERANK,
        model=ModelDigest(body.model),
        session=ctx.session or SessionId(f"ses-{request_id}"),
        prompt=body.query,
        passages=tuple(body.passages),
        est_prompt_tokens=est_tokens,
        # Nothing is generated. Declaring a non-zero ceiling would reserve output capacity this
        # request will never use, and admission would refuse traffic the device could serve.
        max_output_tokens=Tokens(0),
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

    # Same as /v1/generate and /v1/embed: QUEUE means admitted-and-enqueued, not "come back later".
    if decision.outcome in {AdmissionOutcome.ADMIT, AdmissionOutcome.QUEUE}:
        stream = await future
        async for result in aiter_with_disconnect_watch(request, ctx.cancel, stream):
            if not isinstance(result, RerankResult):
                # The dispatcher for RERANK yields RerankResult. Anything else means the
                # registry resolved the wrong dispatcher, which is a wiring fault and not
                # something to render — reporting it as a reranking would hide it.
                return _error(
                    request_id, _INTERNAL, "spark.dispatch.mismatch", type(result).__name__
                )
            return JSONResponse(
                status_code=200,
                content=RerankResponse(
                    request_id=str(request_id),
                    results=[
                        RerankResultItem(index=item.index, relevance_score=item.score)
                        for item in result.scores
                    ],
                    tokens=int(result.tokens),
                ).model_dump(),
            )
        if ctx.cancel.cancelled:
            return _error(request_id, _THROTTLED, "spark.request.cancelled", "client_gone")
        return _error(request_id, _INTERNAL, "spark.dispatch.empty", "no result was produced")

    # Rejected. Discard the future, or a rejected request leaves an entry nothing will resolve
    # and a second request reusing the id is refused as already registered.
    deps.completions.cancel(request_id)
    status = _UNAVAILABLE if decision.reason in _CAPACITY_REASONS else _THROTTLED
    return _error(request_id, status, "spark.request.rejected", decision.reason.value)


def _error(request_id: RequestId, status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=ErrorResponse(code=code, message=message, request_id=str(request_id)).model_dump(),
    )
