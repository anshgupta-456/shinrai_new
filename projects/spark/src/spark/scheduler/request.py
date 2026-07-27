"""Cost estimation and ``ScheduledRequest`` building.

Takes the raw inputs from the gateway and produces the value object that scheduling
operates on. The ``cost`` field is prompt-token count in Phase 1; a FLOP estimate
requires a manifest-level model of compute, which Phase 2 introduces.
"""

from __future__ import annotations

from spark.common.context import RequestContext
from spark.common.ids import ModelAlias
from spark.interfaces.runner import ExecuteRequest, RequiredCapabilities
from spark.interfaces.scheduler import Cost, Priority, ScheduledRequest


def build_scheduled_request(
    ctx: RequestContext,
    payload: ExecuteRequest,
    alias: ModelAlias,
    *,
    needs: RequiredCapabilities | None = None,
) -> ScheduledRequest:
    """Build a ``ScheduledRequest`` from gateway inputs.

    ``cost`` is prompt tokens — the simplest honest proxy for prefill work. A
    manifest-derived FLOP estimate is a Phase 2 concern.
    """
    est_prompt = payload.est_prompt_tokens
    est_output = payload.max_output_tokens
    return ScheduledRequest(
        ctx=ctx,
        alias=alias,
        needs=needs if needs is not None else RequiredCapabilities(),
        payload=payload,
        est_prompt_tokens=est_prompt,
        est_output_tokens=est_output,
        cost=Cost(int(est_prompt)),
        priority=Priority.of(ctx.workload),
    )
