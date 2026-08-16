"""The embedding endpoint — the first producer of ``ExecuteKind.EMBED``.

Structurally the same route as ``/v1/generate`` and deliberately so: it builds a
``RequestContext``, an ``ExecuteRequest`` and a ``ScheduledRequest``, and asks admission. There is
no path from here to a runner that skips that, because *"a route that bypasses admission is a
route that can exhaust the machine"* — and an embedding request costs real device memory whether
or not it streams.

## The two differences from generation, and both are in the response

**It does not stream.** The vectors do not exist until the forward pass completes, so an SSE
stream would promise incrementality the model cannot provide. The dispatcher yields one item and
this route awaits it.

**It narrows the result.** Everything between dispatch and here carries
``AsyncIterator[ExecutionResult]`` without knowing which kind produced it. This route asked for
embeddings, so it is the correct — and only — place that knows what it will get back.

## Cost comes from the scheduler, not from here

`build_scheduled_request` prices the request, exactly as it does for generation. An earlier draft
of this route computed its own linear cost on the reasoning that the quadratic prefill term
describes attention growth an embedding pass does not have. **That reasoning was wrong**: an
encoder with `attention: full` is quadratic in input length for the same reason a decoder's
prefill is. Charging it linearly would have under-priced long inputs — which is C2's defect,
reintroduced in a new place by a route that decided it knew better than the cost model.

Cost logic belongs to the scheduler layer. A route that carries its own is a second pricing
authority, and the two drift.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from spark.common.cancel import CancelToken
from spark.common.context import Deadline, RequestContext, WorkloadClass
from spark.common.ids import ModelAlias, ModelDigest, RequestId, SessionId
from spark.common.units import Nanos, Tokens
from spark.gateway.cancel_watch import aiter_with_disconnect_watch
from spark.gateway.dto.requests import EmbedRequest
from spark.gateway.dto.responses import EmbedResponse, ErrorResponse
from spark.gateway.residency import ensure_alias_ready
from spark.interfaces.runner import EmbeddingResult, ExecuteKind, ExecuteRequest
from spark.interfaces.scheduler import AdmissionOutcome, DecisionReason
from spark.scheduler.request import build_scheduled_request

router = APIRouter(tags=["embed"])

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


@router.post("/v1/embed", response_model=None)
async def embed(request: Request, body: EmbedRequest) -> JSONResponse:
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
        kind=ExecuteKind.EMBED,
        model=ModelDigest(body.model),
        session=ctx.session or SessionId(f"ses-{request_id}"),
        prompt=body.input,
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

    # AdmissionController enqueues successful work and returns QUEUE (never ADMIT today),
    # same as /v1/generate. Returning 202 on QUEUE abandons the future and leaves clients
    # with a request_id and zero vectors — the H200 P5 smoke failure mode.
    if decision.outcome in {AdmissionOutcome.ADMIT, AdmissionOutcome.QUEUE}:
        stream = await future
        async for result in aiter_with_disconnect_watch(request, ctx.cancel, stream):
            if not isinstance(result, EmbeddingResult):
                # The dispatcher for EMBED yields EmbeddingResult. Anything else means the
                # registry resolved the wrong dispatcher, which is a wiring fault and not
                # something to render — reporting it as an embedding would hide it.
                return _error(
                    request_id, _INTERNAL, "spark.dispatch.mismatch", type(result).__name__
                )
            return JSONResponse(
                status_code=200,
                content=EmbedResponse(
                    request_id=str(request_id),
                    dimensions=result.dimensions,
                    embeddings=[list(item.vector) for item in result.embeddings],
                    tokens=sum(int(item.tokens) for item in result.embeddings),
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
