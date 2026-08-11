"""The administrative endpoints.

Handles mutable commands like flipping model aliases.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from spark.common.context import Deadline
from spark.common.ids import ModelAlias, ModelDigest
from spark.common.result import Err
from spark.common.units import Millis
from spark.gateway.dto.responses import ErrorResponse
from spark.interfaces.model_manager import ConflictError, EnableError

router = APIRouter(tags=["admin"])

_ADMIN_DRAIN_GRACE: Millis = Millis(5_000)


def _enable_err_payload(error: EnableError | ConflictError) -> dict[str, Any]:
    """Serialize manager errors without assuming a ``.message`` field.

    ``EnableError`` is ``{failure, code}`` only. Reading ``.message`` raised AttributeError
    and the gateway middleware turned every honest enable refusal into ``spark.unknown`` 500.
    """
    if isinstance(error, EnableError):
        return {
            "code": error.code,
            "message": error.failure.value,
            "failure": error.failure.value,
        }
    return {
        "code": "alias_flip_conflict",
        "message": "alias flip lost a race",
        "expected_fence": error.expected_fence,
        "actual_fence": error.actual_fence,
    }


@router.post("/admin/registry/scan", response_model=None)
async def admin_registry_scan(request: Request) -> JSONResponse:
    """Re-scan the plugin mount. Needed when an operator stages a new plugin or
    a development ``.minisig`` after Spark has already started (catalog otherwise
    keeps ``signed=False`` and enable refuses unsigned).
    """
    deps = request.app.state.deps
    if not deps.admin_enabled:
        return _disabled(request)

    manager = deps.model_manager_handle
    report = await manager.rescan_registry()
    return JSONResponse(
        status_code=200,
        content={
            "status": "scanned",
            "usable": report.usable,
            "rejected": len(report.rejections),
        },
    )


@router.post("/admin/models/{digest}/enable", response_model=None)
async def admin_enable(request: Request, digest: str) -> JSONResponse:
    deps = request.app.state.deps
    if not deps.admin_enabled:
        return _disabled(request)

    manager = deps.model_manager_handle
    result = await manager.enable(ModelDigest(digest))
    if isinstance(result, Err):
        return JSONResponse(
            status_code=400,
            content=_enable_err_payload(result.error),
        )

    return JSONResponse(status_code=200, content={"status": "enabled"})


@router.post("/admin/models/{digest}/disable", response_model=None)
async def admin_disable(request: Request, digest: str) -> JSONResponse:
    """Drain then disable.

    Residency law forbids READY→ABSENT. Eviction already goes DRAINING→ABSENT; the
    admin path must do the same or ``disable`` is a silent no-op / illegal transition.
    """
    deps = request.app.state.deps
    if not deps.admin_enabled:
        return _disabled(request)

    manager = deps.model_manager_handle
    model = ModelDigest(digest)
    grace = getattr(getattr(manager, "_policy", None), "evict_drain_grace", None)
    deadline = Deadline.after(
        deps.clock,
        grace if isinstance(grace, Millis) else _ADMIN_DRAIN_GRACE,
    )
    report = await manager.drain(model, deadline)
    await manager.disable(model)
    return JSONResponse(
        status_code=200,
        content={
            "status": "disabled",
            "drain": {
                "completed": report.completed,
                "abandoned": report.abandoned,
                "took_ms": int(report.took_ms),
                "clean": report.clean,
            },
        },
    )


@router.post("/admin/aliases/{alias}/flip", response_model=None)
async def admin_flip(request: Request, alias: str, body: dict[str, Any]) -> JSONResponse:
    deps = request.app.state.deps
    if not deps.admin_enabled:
        return _disabled(request)

    new_digest = body.get("new_digest")
    if not new_digest:
        return JSONResponse(status_code=400, content={"message": "missing new_digest"})

    manager = deps.model_manager_handle
    # Two arguments, not three. The alias table's fence is read inside `swap`, from the
    # binding it is about to replace — a fence supplied by an HTTP body would be a
    # compare-and-swap against a number the caller guessed.
    result = await manager.swap(ModelAlias(alias), ModelDigest(new_digest))
    if isinstance(result, Err):
        return JSONResponse(
            status_code=400,
            content=_enable_err_payload(result.error),
        )

    return JSONResponse(status_code=200, content={"status": "flipped"})


@router.post("/admin/aliases/{alias}/rollback", response_model=None)
async def admin_rollback(request: Request, alias: str) -> JSONResponse:
    deps = request.app.state.deps
    if not deps.admin_enabled:
        return _disabled(request)

    manager = deps.model_manager_handle
    result = await manager.rollback(ModelAlias(alias))
    if isinstance(result, Err):
        return JSONResponse(
            status_code=400,
            content=_enable_err_payload(result.error),
        )

    return JSONResponse(status_code=200, content={"status": "rolled_back"})


@router.get("/admin/engine", response_model=None)
async def admin_engine(request: Request) -> JSONResponse:
    deps = request.app.state.deps
    if not deps.admin_enabled:
        return _disabled(request)

    state = deps.engine_state()
    return JSONResponse(status_code=200, content={"state": state.value})


def _disabled(request: Request) -> JSONResponse:
    err = ErrorResponse(
        code="spark.admin.disabled",
        message="Admin endpoints are disabled",
        request_id=getattr(request.state, "request_id", None),
    )
    return JSONResponse(status_code=403, content=err.model_dump())
