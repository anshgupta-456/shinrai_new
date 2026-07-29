import asyncio
import os
import subprocess
from pathlib import Path

import pytest
from httpx import AsyncClient

PROJECT_ROOT = Path(__file__).parent.parent.parent
COMPOSE_FILE = PROJECT_ROOT / "docker-compose.yml"

@pytest.mark.gpu
@pytest.mark.asyncio
async def test_containers_boot_and_report_health() -> None:
    """A container boot check — the gap that let three defects reach docker-compose.yml.
    
    This test runs `docker compose up -d`, waits for the containers to become healthy,
    and then hits the liveness and readiness endpoints. It is marked with `@pytest.mark.gpu`
    because the compose file reserves a GPU for the engine.
    """
    try:
        # Check if docker is available and unrestricted (DGX restricts direct docker access)
        subprocess.run(["docker", "compose", "version"], check=True, capture_output=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        pytest.skip("Docker Compose is unavailable or restricted by broker (e.g., gpurun) on this node.")
        
    # Start the containers
    subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_FILE), "up", "-d", "--build"],
        check=True,
        cwd=str(PROJECT_ROOT),
    )

    try:
        # Wait for the spark-api to become available (simple poll)
        client = AsyncClient(base_url="http://127.0.0.1:8900", timeout=5.0)
        
        healthy = False
        for _ in range(30):  # Wait up to 30 seconds
            try:
                resp = await client.get("/health/live")
                if resp.status_code == 200:
                    healthy = True
                    break
            except Exception:
                pass
            await asyncio.sleep(1.0)
            
        assert healthy, "spark-api did not become live within the timeout"
        
        # Test readiness
        resp = await client.get("/health/ready")
        # Depending on if a model is loaded, it might be 503 or 200, 
        # but it should respond
        assert resp.status_code in (200, 503)

        # Check that spark-engine container is running and healthy
        engine_status = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.Health.Status}}", "spark-engine"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        
        assert engine_status == "healthy", "spark-engine did not report healthy"
        
    finally:
        subprocess.run(
            ["docker", "compose", "-f", str(COMPOSE_FILE), "down", "-v"],
            check=True,
            cwd=str(PROJECT_ROOT),
        )
