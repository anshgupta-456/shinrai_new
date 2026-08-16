"""The deployment configuration assembles a runtime that answers.

The Phase 1 exit gate builds the object graph from the *testing* profile, which proves
the graph is sound and proves nothing about the configuration anyone deploys. That gap
is how ``docker-compose.yml`` came to ship in a state that could not boot: it named two
workload classes that do not exist and an identity mode its own profile forbids, and no
test read it.

This test closes the half of that gap which does not need a daemon. It merges the
compose files the way ``docker compose -f a -f b`` does, resolves the result through the
real loader, builds the real object graph, and asks it for health. What it still cannot
prove is the container itself — the base image, the mounts, the entrypoint — which is
why a container boot belongs in the Phase 2 entry gate.

The production profile is deliberately absent here. It fails closed at identity until
mTLS ships (§14 Q4), so "does not boot" is its correct behaviour and
``test_compose_stateless.py`` already asserts its *configuration* resolves.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
import yaml
from httpx import ASGITransport, AsyncClient

from spark.bootstrap.container import build_runtime
from spark.bootstrap.shutdown import ordered_shutdown
from spark.common.context import Deadline
from spark.common.units import Millis
from spark.config.loader import load_settings

PROJECT_ROOT = Path(__file__).parent.parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
SERVICE = "spark-api"

LIVE = 200
NOT_READY = 503


def _merged_environment() -> dict[str, str]:
    """The environment `docker compose -f base -f overlay` produces for the service."""
    merged: dict[str, str] = {}
    for name in ("docker-compose.yml", "docker-compose.dev.yml"):
        document: dict[str, Any] = yaml.safe_load((PROJECT_ROOT / name).read_text(encoding="utf-8"))
        declared = document["services"][SERVICE].get("environment", {})
        merged.update({str(key): str(value) for key, value in declared.items()})
    return merged


@pytest.fixture
async def deployed(monkeypatch: pytest.MonkeyPatch) -> Any:
    for name in [key for key in os.environ if key.startswith("SPARK_")]:
        monkeypatch.delenv(name, raising=False)
    for key, value in _merged_environment().items():
        monkeypatch.setenv(key, value)

    settings = load_settings(config_dir=CONFIG_DIR)
    runtime = build_runtime(settings)
    for component in runtime.components:
        await component.start()

    yield runtime

    await ordered_shutdown(
        runtime.components, Deadline.after(runtime.clock, Millis(5_000)), runtime.clock
    )


async def test_the_development_deployment_starts_and_reports_live(deployed: Any) -> None:
    transport = ASGITransport(app=deployed.app)
    async with AsyncClient(transport=transport, base_url="http://spark") as client:
        response = await client.get("/health/live")

    assert response.status_code == LIVE


async def test_the_deployment_is_live_but_not_ready_with_an_empty_registry(
    deployed: Any,
) -> None:
    """Up and unable to serve is a state readiness must be able to express.

    Conflating it with liveness is how a runtime with no model keeps receiving traffic.
    """
    transport = ASGITransport(app=deployed.app)
    async with AsyncClient(transport=transport, base_url="http://spark") as client:
        response = await client.get("/health/ready")

    assert response.status_code == NOT_READY


async def test_a_request_against_an_empty_registry_is_refused_honestly(
    deployed: Any,
) -> None:
    """404 unknown alias — not 429, and not a priced reservation against a guess.

    B2 request-path residency fails closed before admission when the alias is unbound /
    unknown. 429 would tell the desktop it asked too often, which invites a faster retry
    against a runtime whose problem the caller cannot fix.
    """
    transport = ASGITransport(app=deployed.app)
    async with AsyncClient(transport=transport, base_url="http://spark") as client:
        response = await client.post(
            "/v1/generate",
            json={
                "model": "shinrai-genius",
                "prompt": "hello",
                "max_tokens": 16,
                "stream": False,
                "workload_class": "interactive",
            },
        )

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "MODEL_RESIDENCY_UNAVAILABLE"
    assert "unknown" in body["message"]
    assert "X-Request-Id" in response.headers


async def test_the_deployed_memory_budget_fits_the_declared_device(deployed: Any) -> None:
    """Every declared ceiling, summed, against the device — the R5/R6 check, deployed.

    Asserted on the settings the deployment actually resolves rather than on the file,
    because an environment variable can override a file and this is the number the
    budget manager was built with.
    """
    memory = deployed.settings.memory

    claimed = (
        memory.reserve_bytes
        + memory.kv_pool_bytes
        + (memory.weights_pool_bytes or 0)
        + (memory.activation_pool_bytes or 0)
    )
    assert claimed <= memory.total_device_bytes
    assert memory.unallocated_bytes >= 0
