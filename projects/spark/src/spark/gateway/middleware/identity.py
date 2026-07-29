"""Request authentication and identity boundary.

Verifies caller credentials and extracts TenantId.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol, override

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from spark.common.errors import IdentityError, StartupError
from spark.common.ids import TenantId
from spark.gateway.dto.responses import ErrorResponse


class IdentityProvider(Protocol):
    async def identify(self, request: Request) -> TenantId: ...


class FakeIdentityProvider:
    async def identify(self, request: Request) -> TenantId:
        del request
        return TenantId("dev-tenant")


class TokenIdentityProvider:
    def __init__(self, tokens: dict[str, TenantId]) -> None:
        self._tokens = tokens

    async def identify(self, request: Request) -> TenantId:
        auth = request.headers.get("Authorization")
        if not auth or not auth.startswith("Bearer "):
            raise IdentityError("Missing or invalid token")
        token = auth[len("Bearer ") :]
        tenant = self._tokens.get(token)
        if not tenant:
            raise IdentityError("Unrecognised token")
        return tenant


class FailClosedIdentityProvider:
    def __init__(self) -> None:
        raise StartupError("mTLS not implemented")

    async def identify(self, request: Request) -> TenantId:
        del request
        raise IdentityError("FailClosedIdentityProvider cannot authenticate requests")


class IdentityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, provider: IdentityProvider) -> None:
        super().__init__(app)
        self._provider = provider

    @override
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            tenant = await self._provider.identify(request)
            request.state.tenant = tenant
            return await call_next(request)
        except IdentityError as err:
            request_id = getattr(request.state, "request_id", None)
            headers = {"X-Request-Id": request_id} if request_id else {}
            return JSONResponse(
                status_code=401,
                content=ErrorResponse(
                    code=err.code,
                    message=str(err),
                    request_id=request_id,
                ).model_dump(),
                headers=headers,
            )
