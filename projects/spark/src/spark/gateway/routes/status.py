"""B2 status surface — residency, budget ledger, queues (not inference)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["status"])


@router.get("/v1/status", response_model=None)
async def v1_status(request: Request) -> JSONResponse:
    """Operator status: alive/ready, aliases, residency, ledger budget, queues."""
    deps = request.app.state.deps
    refresher = getattr(deps, "status_refresh", None)
    if refresher is not None:
        try:
            await refresher()
        except Exception:  # noqa: BLE001 — status must not raise
            pass
    builder = deps.status_builder
    if builder is None:
        return JSONResponse(
            status_code=501,
            content={"code": "spark.status.unavailable", "message": "status builder not wired"},
        )
    return JSONResponse(status_code=200, content=builder())


@router.get("/admin/status", response_model=None)
async def admin_status(request: Request) -> JSONResponse:
    deps = request.app.state.deps
    if not deps.admin_enabled:
        return JSONResponse(
            status_code=403,
            content={"code": "spark.admin.disabled", "message": "Admin endpoints are disabled"},
        )
    return await v1_status(request)
