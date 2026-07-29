"""The metrics endpoint.

Exposes Prometheus format metrics.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse, Response

router = APIRouter(tags=["metrics"])


@router.get("/metrics", response_model=None)
async def metrics(request: Request) -> Response:
    deps = request.app.state.deps
    sink = deps.metrics_sink

    if hasattr(sink, "render"):
        payload, content_type = sink.render()
        return Response(content=payload, media_type=content_type)

    return PlainTextResponse(
        status_code=501, content="Metrics rendering not supported by current sink"
    )
