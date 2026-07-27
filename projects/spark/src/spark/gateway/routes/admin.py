"""The administrative endpoints.

Handles mutable commands like flipping model aliases.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from spark.gateway.dto.responses import ErrorResponse

router = APIRouter(tags=["admin"])

@router.post("/admin/models/{digest}/enable", response_model=None)
async def admin_enable(request: Request, digest: str) -> JSONResponse:
    del digest
    deps = request.app.state.deps
    if not deps.admin_enabled:
        return _disabled(request)

    return JSONResponse(status_code=501, content={"message": "Not implemented"})

@router.post("/admin/models/{digest}/disable", response_model=None)
async def admin_disable(request: Request, digest: str) -> JSONResponse:
    del digest
    deps = request.app.state.deps
    if not deps.admin_enabled:
        return _disabled(request)

    return JSONResponse(status_code=501, content={"message": "Not implemented"})

@router.post("/admin/aliases/{alias}/flip", response_model=None)
async def admin_flip(request: Request, alias: str, body: dict[str, Any]) -> JSONResponse:
    del alias, body
    deps = request.app.state.deps
    if not deps.admin_enabled:
        return _disabled(request)

    return JSONResponse(status_code=501, content={"message": "Not implemented"})

@router.post("/admin/aliases/{alias}/rollback", response_model=None)
async def admin_rollback(request: Request, alias: str) -> JSONResponse:
    del alias
    deps = request.app.state.deps
    if not deps.admin_enabled:
        return _disabled(request)

    return JSONResponse(status_code=501, content={"message": "Not implemented"})

def _disabled(request: Request) -> JSONResponse:
    err = ErrorResponse(
        code="spark.admin.disabled",
        message="Admin endpoints are disabled",
        request_id=getattr(request.state, "request_id", None),
    )
    return JSONResponse(status_code=403, content=err.model_dump())
