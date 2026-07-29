"""Error mapping envelope.

Maps internal SparkErrors to outward ErrorResponse schemas.
"""

from __future__ import annotations

from spark.common.errors import SparkError
from spark.common.ids import RequestId
from spark.gateway.dto.responses import ErrorResponse


def error_response(error: SparkError, request_id: RequestId | None) -> ErrorResponse:
    return ErrorResponse(
        code=error.code,
        message=str(error) or "An error occurred.",
        request_id=request_id,
        retry_after_ms=None,
    )
