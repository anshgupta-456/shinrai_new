"""HTTP limits enforcement.

Rejects excessive body sizes, inflight requests, and enforces timeout deadlines.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import override

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from spark.common.units import Millis, to_nanos
from spark.gateway.dto.responses import ErrorResponse


class LimitsMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app: ASGIApp,
        max_body_bytes: int,
        max_inflight_requests: int,
        request_timeout_ms: int,
    ) -> None:
        super().__init__(app)
        self._max_body_bytes = max_body_bytes
        self._max_inflight = max_inflight_requests
        self._timeout_ms = request_timeout_ms
        self._semaphore = asyncio.Semaphore(max_inflight_requests)

    @override
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        content_length = request.headers.get("Content-Length")
        if content_length is not None:
            try:
                length = int(content_length)
                if length > self._max_body_bytes:
                    return JSONResponse(
                        status_code=413,
                        content=ErrorResponse(
                            code="spark.request.limit_exceeded",
                            message="Request body too large",
                            request_id=getattr(request.state, "request_id", None),
                        ).model_dump(),
                    )
            except ValueError:
                pass

        if self._semaphore.locked():
            return JSONResponse(
                status_code=503,
                content=ErrorResponse(
                    code="spark.request.limit_exceeded",
                    message="Too many inflight requests",
                    request_id=getattr(request.state, "request_id", None),
                ).model_dump(),
            )

        # Set deadline for the request
        now_ns = time.time_ns()
        request.state.deadline_ns = now_ns + to_nanos(Millis(self._timeout_ms))

        async with self._semaphore:
            return await call_next(request)
