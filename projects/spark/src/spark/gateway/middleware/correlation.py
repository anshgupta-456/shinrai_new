"""Request tracing via IDs.

Mints a unique RequestId and attaches it to response headers.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import override

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from spark.common.clock import Clock, SystemClock
from spark.common.ids import new_request_id


class CorrelationMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, clock: Clock | None = None) -> None:
        super().__init__(app)
        self._clock = clock if clock is not None else SystemClock()

    @override
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = str(new_request_id(self._clock))
        request.state.request_id = request_id

        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response
