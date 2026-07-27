"""Tests for limits middleware."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse

from spark.gateway.middleware.limits import LimitsMiddleware

app = FastAPI()
app.add_middleware(
    LimitsMiddleware,
    max_body_bytes=10,
    max_inflight_requests=2,
    request_timeout_ms=1000,
)

@app.post("/")
async def route_root(request: Request):
    return PlainTextResponse("ok")

@pytest.fixture
async def client():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

async def test_limits_body_size_ok(client):
    response = await client.post("/", content="12345")
    assert response.status_code == 200

async def test_limits_body_size_too_large(client):
    response = await client.post("/", content="12345678901")
    assert response.status_code == 413
