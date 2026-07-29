"""The embedding endpoint.

Currently returns 501 Not Implemented.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from spark.gateway.dto.responses import ErrorResponse

router = APIRouter(tags=["embed"])


@router.post("/v1/embed", response_model=None)
async def embed(request: Request) -> JSONResponse:
    err = ErrorResponse(
        code="spark.not_implemented",
        message="Embedding is not implemented yet",
        request_id=getattr(request.state, "request_id", None),
    )
    return JSONResponse(status_code=501, content=err.model_dump())
