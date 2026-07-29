"""Top-level error handler.

Catches all domain exceptions and maps them to HTTP status codes.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Final, override

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from spark.common.errors import (
    DeadlineExceededError,
    IdentityError,
    LimitExceededError,
    RequestCancelledError,
    SparkError,
)
from spark.gateway.dto.errors import error_response
from spark.gateway.dto.responses import ErrorResponse

_HTTP_TOO_MANY_REQUESTS: Final = 429


class ErrorMiddleware(BaseHTTPMiddleware):
    @override
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            return await call_next(request)
        except SparkError as e:
            request_id = getattr(request.state, "request_id", None)
            status_code = self._map_status(e)

            headers = {"X-Request-Id": request_id} if request_id else {}
            if status_code == _HTTP_TOO_MANY_REQUESTS:
                headers["Retry-After"] = "1"

            return JSONResponse(
                status_code=status_code,
                content=error_response(e, request_id).model_dump(),
                headers=headers,
            )
        except Exception:
            request_id = getattr(request.state, "request_id", None)
            headers = {"X-Request-Id": request_id} if request_id else {}

            # Unknown exceptions -> 500 with content-free message
            body = ErrorResponse(
                code="spark.unknown",
                message="Internal server error",
                request_id=request_id,
            )
            return JSONResponse(
                status_code=500,
                content=body.model_dump(),
                headers=headers,
            )

    def _map_status(self, error: SparkError) -> int:
        if isinstance(error, IdentityError):
            return 401
        if isinstance(error, LimitExceededError):
            return 429
        if isinstance(error, RequestCancelledError):
            return 499
        if isinstance(error, DeadlineExceededError):
            return 504
        return 500
