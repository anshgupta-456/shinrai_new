"""Tests for correlation middleware."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from spark.gateway.middleware.correlation import CorrelationMiddleware

app = FastAPI()
app.add_middleware(CorrelationMiddleware)


@app.get("/")
async def route_root(request: Request) -> JSONResponse:
    return JSONResponse(content={"req_id": request.state.request_id})


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def test_correlation_adds_request_id(client: httpx.AsyncClient) -> None:
    response = await client.get("/")
    assert response.status_code == 200
    req_id = response.headers.get("X-Request-Id")
    assert req_id is not None
    assert response.json()["req_id"] == req_id
