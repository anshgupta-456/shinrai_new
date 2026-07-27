"""The health endpoints.

Rolls up liveness and readiness statuses from the registry.
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from spark.gateway.dto.responses import HealthResponse
from spark.interfaces.health import ProbeKind, Status

router = APIRouter(tags=["health"])

@router.get("/health", response_model=None)
async def health_root(request: Request) -> JSONResponse:
    return await _health(request, ProbeKind.READINESS)

@router.get("/health/live", response_model=None)
async def health_live(request: Request) -> JSONResponse:
    return await _health(request, ProbeKind.LIVENESS)

@router.get("/health/ready", response_model=None)
async def health_ready(request: Request) -> JSONResponse:
    return await _health(request, ProbeKind.READINESS)

async def _health(request: Request, kind: ProbeKind) -> JSONResponse:
    deps = request.app.state.deps
    registry = deps.health_registry

    system_health = await registry.check(kind)

    status_code = 200 if system_health.status in (Status.OK, Status.DEGRADED) else 503

    components = {
        comp_id: probe.status.value
        for comp_id, probe in system_health.components.items()
    }

    res = HealthResponse(
        status=system_health.status.value,
        components=components,
    )

    return JSONResponse(status_code=status_code, content=res.model_dump())
