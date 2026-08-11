"""B2 request-path residency helper for inference routes.

Calls ``ModelManager.ensure_ready`` before admission. Does not create a second
scheduler or queue. Unknown aliases and capacity failures map to deterministic
HTTP errors with ``retry_after_ms`` when capacity is the cause.
"""

from __future__ import annotations

from fastapi.responses import JSONResponse

from spark.common.ids import ModelAlias, RequestId
from spark.common.result import Err
from spark.gateway.dto.responses import ErrorResponse
from spark.interfaces.model_manager import EnableFailure, ModelAdmin

_CAPACITY = frozenset(
    {
        EnableFailure.NO_MEMORY,
        EnableFailure.CAPACITY_EXCEEDED,
    }
)


async def ensure_alias_ready(
    *,
    manager: ModelAdmin | None,
    enabled: bool,
    alias: ModelAlias,
    request_id: RequestId,
) -> JSONResponse | None:
    """Return an error response if promotion fails; ``None`` if ready to admit."""
    if not enabled or manager is None:
        return None

    outcome = await manager.ensure_ready(alias)
    if not isinstance(outcome, Err):
        return None

    err = outcome.error
    if err.failure in _CAPACITY:
        code = "RESOURCE_EXHAUSTED"
        status = 503
        retry = 5_000
    elif err.failure is EnableFailure.UNKNOWN_DIGEST:
        code = "MODEL_RESIDENCY_UNAVAILABLE"
        status = 404
        retry = None
    else:
        code = "MODEL_RESIDENCY_UNAVAILABLE"
        status = 503
        retry = None

    return JSONResponse(
        status_code=status,
        content=ErrorResponse(
            code=code,
            message=f"{err.failure.value}:{err.code}",
            request_id=str(request_id),
            retry_after_ms=retry,
        ).model_dump(),
    )
