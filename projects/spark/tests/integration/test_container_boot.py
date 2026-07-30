"""A container boot check — the gap that let three defects reach ``docker-compose.yml``.

Marked ``gpu`` because the compose file reserves a device for the engine, so this never runs
in the default suite. It is the only test that exercises the image itself: the base, the
mounts, the entrypoint and the healthchecks are invisible to every in-process test.
"""

from __future__ import annotations

import asyncio
import shutil
from http import HTTPStatus
from pathlib import Path

import httpx
import pytest
from httpx import AsyncClient

PROJECT_ROOT = Path(__file__).parent.parent.parent
COMPOSE_FILE = PROJECT_ROOT / "docker-compose.yml"

LIVE_TIMEOUT_S = 30
"""How long ``spark-api`` gets to answer ``/health/live`` after compose returns."""


async def _run(*argv: str) -> tuple[int, str]:
    """Run a command without blocking the event loop, returning ``(code, stdout)``.

    ``subprocess.run`` would stall the loop for the whole call, and one of the calls here is
    ``docker compose up --build`` — which now compiles llama.cpp from source and can take
    minutes. Blocking through that also freezes the very polling this test does afterwards.
    """
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(PROJECT_ROOT),
    )
    stdout, _ = await process.communicate()
    return process.returncode or 0, stdout.decode(errors="replace").strip()


@pytest.mark.gpu
@pytest.mark.asyncio
async def test_containers_boot_and_report_health() -> None:
    # Resolved to an absolute path rather than trusting PATH lookup, and it doubles as the
    # availability probe: the DGX broker restricts direct docker access, so "not on PATH" and
    # "not permitted" both have to end in a skip rather than a failure.
    docker = shutil.which("docker")
    if docker is None:
        pytest.skip("docker is not on PATH on this node.")

    code, _ = await _run(docker, "compose", "version")
    if code != 0:
        pytest.skip(
            "Docker Compose is unavailable or restricted by broker (e.g. gpurun) on this node."
        )

    code, output = await _run(docker, "compose", "-f", str(COMPOSE_FILE), "up", "-d", "--build")
    assert code == 0, f"compose up failed: {output}"

    try:
        client = AsyncClient(base_url="http://127.0.0.1:8900", timeout=5.0)

        healthy = False
        for _ in range(LIVE_TIMEOUT_S):
            try:
                resp = await client.get("/health/live")
            except httpx.HTTPError:
                # The container is still coming up; a refused connection is expected here and
                # is not the failure this test reports. Anything that is NOT a transport error
                # propagates, so a genuine bug does not get swallowed by a bare `except`.
                await asyncio.sleep(1.0)
                continue
            if resp.status_code == HTTPStatus.OK:
                healthy = True
                break
            await asyncio.sleep(1.0)

        assert healthy, "spark-api did not become live within the timeout"

        # Either answer is acceptable — readiness depends on whether a model is resident — but
        # it must answer, which is what distinguishes a booted plane from a hung one.
        resp = await client.get("/health/ready")
        assert resp.status_code in (HTTPStatus.OK, HTTPStatus.SERVICE_UNAVAILABLE)

        code, engine_status = await _run(
            docker, "inspect", "--format", "{{.State.Health.Status}}", "spark-engine"
        )
        assert code == 0, f"docker inspect failed: {engine_status}"
        assert engine_status == "healthy", f"spark-engine reported {engine_status!r}"

    finally:
        await _run(docker, "compose", "-f", str(COMPOSE_FILE), "down", "-v")
