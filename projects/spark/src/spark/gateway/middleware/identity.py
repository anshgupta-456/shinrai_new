"""Request authentication and identity boundary.

Verifies caller credentials and extracts TenantId.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any, Final, Protocol, override

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from spark.common.errors import IdentityError, StartupError
from spark.common.ids import TenantId
from spark.gateway.dto.responses import ErrorResponse

_RDN_PAIR: Final = 2
"""An RDN attribute is ``(key, value)``. Named so the length check reads as a shape assertion
rather than as a magic number."""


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
    """Refuses at construction. Kept for a mode that has material but no implementation.

    Nothing constructs it today — `mutual_tls` is implemented below. It stays because the
    pattern it encodes is the one this file must keep: an identity mode without an
    implementation **refuses to boot** rather than falling back to something permissive. A
    provider that returned a default tenant when it could not authenticate would make every
    later authorization decision meaningless, and it would do so silently.
    """

    def __init__(self) -> None:
        raise StartupError("identity mode has no implementation")

    async def identify(self, request: Request) -> TenantId:
        del request
        raise IdentityError("FailClosedIdentityProvider cannot authenticate requests")


class MutualTlsIdentityProvider:
    """Maps a **TLS-verified** client certificate to a tenant.

    ## What this does and, more importantly, what it does not

    It does **not** verify the certificate. The TLS layer does that, against
    `security.client_ca_file`, before a single byte of HTTP is parsed — and a request that
    failed verification never reaches an ASGI app at all. Re-validating the chain here would be
    a second implementation of the same check, and two implementations of one security decision
    diverge; the one that is wrong is the one nobody is reading.

    What it does is answer *who* the verified peer is, and refuse when it cannot.

    ## Why the certificate is read from the transport and never from a header

    The obvious alternative — trust `X-Client-Cert` from a fronting proxy — is how this class
    would become a way to authenticate as anyone. A header is caller-supplied unless something
    strips it, and "something upstream strips it" is an assumption that holds until a routing
    change. The peer certificate on the connection cannot be forged by the peer, because the
    handshake that produced it is what proved possession of the key.

    A deployment that genuinely terminates TLS upstream needs a different provider with an
    explicit trusted-proxy allowlist. It does not need this one relaxed.

    ## Fail-closed, in every branch

    No connection, no certificate, no subject, an empty common name: every one is an
    `IdentityError`, which the middleware renders as 401. There is no path through this method
    that returns a tenant it did not read from a verified certificate.
    """

    def __init__(self, client_ca_file: Path) -> None:
        # Read at boot rather than per request. An unreadable CA is a configuration error the
        # operator should learn about at startup, not on the first request of the day — and a
        # provider that discovers it later has already accepted traffic it could not verify.
        if not client_ca_file.is_file():
            raise StartupError(f"client_ca_file does not exist: {client_ca_file}")
        try:
            client_ca_file.read_bytes()
        except OSError as exc:
            raise StartupError(f"client_ca_file is unreadable: {client_ca_file}: {exc}") from exc
        self._client_ca_file = client_ca_file

    async def identify(self, request: Request) -> TenantId:
        peercert = self._peer_certificate(request)
        if peercert is None:
            raise IdentityError("no client certificate on the connection")

        common_name = self._common_name(peercert)
        if not common_name:
            raise IdentityError("client certificate carries no usable subject common name")
        return TenantId(common_name)

    @staticmethod
    def _peer_certificate(request: Request) -> Mapping[str, Any] | None:
        """The verified peer certificate, as the TLS layer decoded it.

        Returns ``None`` rather than raising when the plumbing is absent, so that the single
        refusal lives in :meth:`identify` and reads as one decision instead of two.
        """
        transport = request.scope.get("transport")
        extra_info = getattr(transport, "get_extra_info", None)
        if extra_info is None:
            return None
        cert = extra_info("peercert")
        return cert if isinstance(cert, dict) else None

    @staticmethod
    def _common_name(peercert: Mapping[str, Any]) -> str | None:
        """The subject's CN.

        `ssl` hands the subject back as a tuple of relative distinguished names, each itself a
        tuple of ``(key, value)`` pairs — nested because a single RDN may carry several
        attributes. Walking it rather than indexing is what keeps a certificate with an
        unusual-but-legal subject from raising instead of refusing.
        """
        subject = peercert.get("subject")
        if not isinstance(subject, tuple):
            return None
        for rdn in subject:
            if not isinstance(rdn, tuple):
                continue
            for attribute in rdn:
                if (
                    isinstance(attribute, tuple)
                    and len(attribute) == _RDN_PAIR
                    and attribute[0] == "commonName"
                    and isinstance(attribute[1], str)
                    and attribute[1].strip()
                ):
                    return attribute[1].strip()
        return None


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
