"""Phase 1 Exit Gate Integration Test (§1.1 and §8.2).

Assembles the full object graph via ``build_runtime()`` under test configuration,
starts all components, and executes end-to-end API traversal tests against the FastAPI app.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from spark.bootstrap.container import SparkRuntime, build_runtime
from spark.bootstrap.shutdown import ordered_shutdown
from spark.common.context import Deadline
from spark.common.units import Millis
from spark.config.loader import load_settings

CONFIG_DIR = Path(__file__).parent.parent.parent / "config"


@pytest.fixture
async def runtime() -> AsyncIterator[SparkRuntime]:
    settings = load_settings(config_dir=CONFIG_DIR, environment="testing")
    rt = build_runtime(settings)

    for comp in rt.components:
        await comp.start()

    yield rt

    deadline = Deadline.after(rt.clock, Millis(5000))
    await ordered_shutdown(rt.components, deadline, rt.clock)


async def test_health_live_endpoint(runtime: SparkRuntime) -> None:
    transport = ASGITransport(app=runtime.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health/live")
        assert resp.status_code == 200
        data = resp.json()
        assert "status" in data


async def test_health_ready_endpoint(runtime: SparkRuntime) -> None:
    transport = ASGITransport(app=runtime.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health/ready")
        assert resp.status_code in (200, 503)


async def test_generate_request_flow(runtime: SparkRuntime) -> None:
    transport = ASGITransport(app=runtime.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "model": "default",
            "prompt": "Hello Spark",
            "max_tokens": 50,
            "stream": False,
            "workload_class": "interactive",
        }
        resp = await client.post("/v1/generate", json=payload)
        # 404 = unbound/unknown alias (B2 ensure_ready fail-closed before admission)
        assert resp.status_code in (200, 202, 404, 429, 503, 501), (
            f"Unexpected status code {resp.status_code}: {resp.text}"
        )
        assert "X-Request-Id" in resp.headers


async def test_metrics_endpoint(runtime: SparkRuntime) -> None:
    transport = ASGITransport(app=runtime.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/metrics")
        # B2: NullMetricsSink.render() — never 501 when metrics_enabled=false
        assert resp.status_code == 200
        assert "spark" in resp.text.lower() or resp.text.startswith("#")


async def test_v1_status_endpoint(runtime: SparkRuntime) -> None:
    transport = ASGITransport(app=runtime.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/v1/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["spark"]["alive"] is True
        assert "gpu" in data
        assert data["gpu"]["capability"] == "ledger_only"
        assert "models" in data
        assert "aliases" in data
        assert "token" not in resp.text.lower()
        assert "secret" not in resp.text.lower()


async def test_admin_engine_endpoint(runtime: SparkRuntime) -> None:
    transport = ASGITransport(app=runtime.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/admin/engine")
        assert resp.status_code in (200, 403, 501)
        if resp.status_code == 200:
            data = resp.json()
            assert "state" in data
