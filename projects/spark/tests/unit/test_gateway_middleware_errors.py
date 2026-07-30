"""Tests for gateway error middleware."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import NoReturn

import httpx
import pytest
from fastapi import FastAPI, Request

from spark.common.errors import (
    DeadlineExceededError,
    IdentityError,
    LimitExceededError,
    RequestCancelledError,
    SparkError,
)
from spark.gateway.middleware.errors import ErrorMiddleware

app = FastAPI()
app.add_middleware(ErrorMiddleware)


@app.get("/identity", response_model=None)
async def route_identity(_request: Request) -> NoReturn:
    raise IdentityError("unauth")


@app.get("/limit", response_model=None)
async def route_limit(_request: Request) -> NoReturn:
    raise LimitExceededError("limit")


@app.get("/cancel", response_model=None)
async def route_cancel(_request: Request) -> NoReturn:
    raise RequestCancelledError("cancel")


@app.get("/deadline", response_model=None)
async def route_deadline(_request: Request) -> NoReturn:
    raise DeadlineExceededError("deadline")


@app.get("/other", response_model=None)
async def route_other(_request: Request) -> NoReturn:
    raise SparkError("other")


@app.get("/unknown", response_model=None)
async def route_unknown(_request: Request) -> NoReturn:
    raise ValueError("unknown")


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def test_error_mapping_identity(client: httpx.AsyncClient) -> None:
    response = await client.get("/identity")
    assert response.status_code == 401
    data = response.json()
    assert data["code"] == "spark.request.identity"


async def test_error_mapping_limit(client: httpx.AsyncClient) -> None:
    response = await client.get("/limit")
    assert response.status_code == 429
    assert response.headers.get("Retry-After") == "1"
    data = response.json()
    assert data["code"] == "spark.request.limit_exceeded"


async def test_error_mapping_cancel(client: httpx.AsyncClient) -> None:
    response = await client.get("/cancel")
    assert response.status_code == 499


async def test_error_mapping_deadline(client: httpx.AsyncClient) -> None:
    response = await client.get("/deadline")
    assert response.status_code == 504


async def test_error_mapping_other_spark(client: httpx.AsyncClient) -> None:
    response = await client.get("/other")
    assert response.status_code == 500


async def test_error_mapping_unknown(client: httpx.AsyncClient) -> None:
    response = await client.get("/unknown")
    assert response.status_code == 500
    data = response.json()
    assert data["code"] == "spark.unknown"
    assert "unknown" not in data["message"].lower()  # should be content free
