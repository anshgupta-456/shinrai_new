"""Tests for gateway identity middleware."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from spark.common.errors import IdentityError, StartupError
from spark.common.ids import TenantId
from spark.gateway.middleware.errors import ErrorMiddleware
from spark.gateway.middleware.identity import (
    IdentityMiddleware,
    MutualTlsIdentityProvider,
    TokenIdentityProvider,
)

provider = TokenIdentityProvider({"secret": TenantId("tenant_abc")})

app = FastAPI()
app.add_middleware(ErrorMiddleware)
app.add_middleware(IdentityMiddleware, provider=provider)


@app.get("/")
async def route_root(request: Request) -> JSONResponse:
    return JSONResponse(content={"tenant": str(request.state.tenant)})


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def test_identity_valid_token(client: httpx.AsyncClient) -> None:
    response = await client.get("/", headers={"Authorization": "Bearer secret"})
    assert response.status_code == 200
    assert response.json()["tenant"] == "tenant_abc"


async def test_identity_missing_token(client: httpx.AsyncClient) -> None:
    response = await client.get("/")
    assert response.status_code == 401


async def test_identity_invalid_token(client: httpx.AsyncClient) -> None:
    response = await client.get("/", headers={"Authorization": "Bearer wrong"})
    assert response.status_code == 401


async def test_identity_malformed_token(client: httpx.AsyncClient) -> None:
    response = await client.get("/", headers={"Authorization": "secret"})
    assert response.status_code == 401


# -- S3-M5: mTLS ----------------------------------------------------------------------------


class _Transport:
    """Stands in for the ASGI transport, which is where uvicorn puts the verified peer cert."""

    def __init__(self, peercert: object) -> None:
        self._peercert = peercert

    def get_extra_info(self, name: str) -> object:
        return self._peercert if name == "peercert" else None


def _request(peercert: object, *, with_transport: bool = True) -> Request:
    scope: dict[str, object] = {"type": "http", "headers": [], "method": "GET", "path": "/"}
    if with_transport:
        scope["transport"] = _Transport(peercert)
    return Request(scope)  # type: ignore[arg-type]


def _ca(tmp_path: Path) -> Path:
    ca = tmp_path / "clients.pem"
    ca.write_bytes(b"-----BEGIN CERTIFICATE-----\nnot-parsed-here\n-----END CERTIFICATE-----\n")
    return ca


def test_a_missing_ca_file_refuses_at_boot_not_at_the_first_request(tmp_path: Path) -> None:
    """An unreadable CA is a configuration error the operator should learn about at startup.

    A provider that discovered it on the first request would already have accepted traffic it
    could not verify.
    """
    with pytest.raises(StartupError, match="does not exist"):
        MutualTlsIdentityProvider(tmp_path / "absent.pem")


@pytest.mark.asyncio
async def test_a_verified_certificate_identifies_its_common_name(tmp_path: Path) -> None:
    provider = MutualTlsIdentityProvider(_ca(tmp_path))
    peercert = {"subject": ((("countryName", "JP"),), (("commonName", "desk-17"),))}

    assert await provider.identify(_request(peercert)) == TenantId("desk-17")


@pytest.mark.asyncio
async def test_no_certificate_is_refused_rather_than_defaulted(tmp_path: Path) -> None:
    """**The property the whole class exists for.**

    A provider that returned a default tenant when it could not authenticate would make every
    later authorization decision meaningless, and would do it silently.
    """
    provider = MutualTlsIdentityProvider(_ca(tmp_path))

    with pytest.raises(IdentityError, match="no client certificate"):
        await provider.identify(_request(None))


@pytest.mark.asyncio
async def test_a_connection_with_no_transport_is_refused(tmp_path: Path) -> None:
    provider = MutualTlsIdentityProvider(_ca(tmp_path))

    with pytest.raises(IdentityError, match="no client certificate"):
        await provider.identify(_request(None, with_transport=False))


@pytest.mark.asyncio
async def test_a_certificate_without_a_common_name_is_refused(tmp_path: Path) -> None:
    provider = MutualTlsIdentityProvider(_ca(tmp_path))
    peercert = {"subject": ((("organizationName", "Shristyverse"),),)}

    with pytest.raises(IdentityError, match="no usable subject"):
        await provider.identify(_request(peercert))


@pytest.mark.asyncio
async def test_a_blank_common_name_is_refused(tmp_path: Path) -> None:
    """Whitespace is not an identity. Without this, `TenantId("   ")` becomes a real tenant."""
    provider = MutualTlsIdentityProvider(_ca(tmp_path))

    with pytest.raises(IdentityError, match="no usable subject"):
        await provider.identify(_request({"subject": ((("commonName", "   "),),)}))


@pytest.mark.asyncio
async def test_a_header_supplied_certificate_is_ignored(tmp_path: Path) -> None:
    """**The spoofing case, asserted rather than assumed.**

    Trusting `X-Client-Cert` from a fronting proxy is how this provider would become a way to
    authenticate as anyone: a header is caller-supplied unless something upstream strips it,
    and that assumption holds only until a routing change.
    """
    provider = MutualTlsIdentityProvider(_ca(tmp_path))
    scope: dict[str, object] = {
        "type": "http",
        "headers": [(b"x-client-cert", b"CN=admin"), (b"x-ssl-client-s-dn", b"CN=admin")],
        "method": "GET",
        "path": "/",
    }

    with pytest.raises(IdentityError, match="no client certificate"):
        await provider.identify(Request(scope))  # type: ignore[arg-type]
