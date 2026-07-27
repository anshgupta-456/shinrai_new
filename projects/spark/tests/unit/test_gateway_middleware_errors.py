"""Tests for gateway error middleware."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse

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

@app.get("/identity")
async def route_identity(request: Request):
    raise IdentityError("unauth")

@app.get("/limit")
async def route_limit(request: Request):
    raise LimitExceededError("limit")

@app.get("/cancel")
async def route_cancel(request: Request):
    raise RequestCancelledError("cancel")

@app.get("/deadline")
async def route_deadline(request: Request):
    raise DeadlineExceededError("deadline")

@app.get("/other")
async def route_other(request: Request):
    raise SparkError("other")

@app.get("/unknown")
async def route_unknown(request: Request):
    raise ValueError("unknown")

@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

async def test_error_mapping_identity(client):
    response = await client.get("/identity")
    assert response.status_code == 401
    data = response.json()
    assert data["code"] == "spark.request.identity"

async def test_error_mapping_limit(client):
    response = await client.get("/limit")
    assert response.status_code == 429
    assert response.headers.get("Retry-After") == "1"
    data = response.json()
    assert data["code"] == "spark.request.limit_exceeded"

async def test_error_mapping_cancel(client):
    response = await client.get("/cancel")
    assert response.status_code == 499

async def test_error_mapping_deadline(client):
    response = await client.get("/deadline")
    assert response.status_code == 504

async def test_error_mapping_other_spark(client):
    response = await client.get("/other")
    assert response.status_code == 500

async def test_error_mapping_unknown(client):
    response = await client.get("/unknown")
    assert response.status_code == 500
    data = response.json()
    assert data["code"] == "spark.unknown"
    assert "unknown" not in data["message"].lower() # should be content free
