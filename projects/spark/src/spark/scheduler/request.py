"""Cost estimation and ``ScheduledRequest`` building.

Takes the raw inputs from the gateway and produces the value object that scheduling operates
on. ``cost`` is what the per-tenant fairness bucket is charged, so it decides who gets throttled
and when.

## Why cost is not prompt-token count

It was, through Phase 2, and the Architecture Revision named the consequence in finding **C2**:

> *"`Cost` is prompt tokens, not the FLOP estimate. Prefill is quadratic; a token-linear bucket
> **undercharges long contexts, which is the exact case the bucket exists to control**."* At a
> 256K context window the error is large. (The family the revision names is elided here on
> purpose: `test_no_model_family_is_named_in_the_runtime` scans this file, and it caught the
> first version of this docstring.)

Attention is quadratic in sequence length. A 200k prompt does not cost a hundred times a 2k
prompt — it costs far more, and a linear bucket lets the one request the bucket was built to
restrain pass as though it were a hundred ordinary ones.

That matters more here than it would elsewhere, because of what the selected engine cannot do.
With no paged KV there is **no page-level preemption**: a long generation cannot be evicted
mid-flight to admit a short one. Admission is therefore the only place fairness can be enforced
at all, which is what turns this from an accounting nicety into the mechanism.
"""

from __future__ import annotations

from typing import Final

from spark.common.context import RequestContext
from spark.common.ids import ModelAlias
from spark.interfaces.runner import ExecuteRequest, RequiredCapabilities
from spark.interfaces.scheduler import Cost, Priority, ScheduledRequest

_QUADRATIC_SCALE_TOKENS: Final = 1_000
"""The length at which the quadratic term contributes as much as one linear token.

Expressed as a length rather than as a coefficient so the shape is legible: below ~1k tokens
cost stays close to Phase 2's numbers, and by 200k the quadratic term dominates — which is the
regime C2 is about.

⚠ **A scale, not a measurement.** The honest prefill model is per-model: it depends on layer
count, head geometry and what the engine actually does during prefill, and it belongs in the
manifest beside the KV coefficients, measured the way M5b measured those. This constant makes
the *shape* right, which is the part that was wrong. It does not make the magnitude
authoritative and nothing should treat it as though it did.
"""


def prefill_cost(est_prompt_tokens: int) -> Cost:
    """What prefilling this prompt costs, in bucket units.

    ``n + n²/scale``. The linear term keeps short prompts priced roughly as they were, so this
    does not silently re-tune throttling for ordinary traffic; the quadratic term is what makes
    a 200k prompt cost more than a hundred 2k prompts.

    A negative estimate clamps to zero rather than raising. A malformed estimate is the
    gateway's to reject, and a cost function that raised would turn a bad request into a
    scheduler fault.
    """
    tokens = max(0, est_prompt_tokens)
    return Cost(tokens + (tokens * tokens) // _QUADRATIC_SCALE_TOKENS)


def build_scheduled_request(
    ctx: RequestContext,
    payload: ExecuteRequest,
    alias: ModelAlias,
    *,
    needs: RequiredCapabilities | None = None,
) -> ScheduledRequest:
    """Build a ``ScheduledRequest`` from gateway inputs."""
    est_prompt = payload.est_prompt_tokens
    est_output = payload.max_output_tokens
    return ScheduledRequest(
        ctx=ctx,
        alias=alias,
        needs=needs if needs is not None else RequiredCapabilities(),
        payload=payload,
        est_prompt_tokens=est_prompt,
        est_output_tokens=est_output,
        cost=prefill_cost(int(est_prompt)),
        priority=Priority.of(ctx.workload),
    )
