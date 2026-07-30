"""Tests for gateway identity middleware."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from spark.common.ids import TenantId
from spark.gateway.middleware.errors import ErrorMiddleware
from spark.gateway.middleware.identity import IdentityMiddleware, TokenIdentityProvider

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
