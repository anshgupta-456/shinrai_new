"""The ASGI application factory.

Assembles middlewares, routing, and binds the SparkDependencies object to the state.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI

from spark.common.clock import Clock
from spark.gateway.middleware.correlation import CorrelationMiddleware
from spark.gateway.middleware.errors import ErrorMiddleware
from spark.gateway.middleware.identity import IdentityMiddleware, IdentityProvider
from spark.gateway.middleware.limits import LimitsMiddleware
from spark.gateway.routes import admin, embed, generate, health, metrics, ocr, rerank, status
from spark.health.registry import HealthRegistry
from spark.interfaces.engine import EngineState
from spark.interfaces.metrics import MetricsSink
from spark.interfaces.model_manager import ModelAdmin
from spark.interfaces.scheduler import AdmissionPolicy
from spark.scheduler.dispatch import CompletionRegistry


@dataclass(frozen=True, slots=True)
class SparkDependencies:
    admission: AdmissionPolicy
    health_registry: HealthRegistry
    metrics_sink: MetricsSink
    identity_provider: IdentityProvider
    clock: Clock
    completions: CompletionRegistry
    model_manager_handle: ModelAdmin | None

    engine_state: Callable[[], EngineState]
    """The engine's state, for the diagnostics route.

    A callable rather than a value: the state changes under a running gateway, and a snapshot
    captured at wiring time would report the engine healthy long after it had died.
    """
    status_builder: Callable[[], dict[str, Any]] | None
    """B2: builds the ``/v1/status`` payload. ``None`` only if wiring failed."""

    request_path_residency: bool
    admin_enabled: bool
    admin_requires_auth: bool
    max_body_bytes: int
    max_inflight: int
    request_timeout_ms: int
    status_refresh: Callable[[], Awaitable[Any]] | None = None
    """Optional pre-status hook (e.g. remote ledger SNAPSHOT refresh)."""


def create_app(deps: SparkDependencies) -> FastAPI:
    app = FastAPI(title="Spark Runtime")
    app.state.deps = deps

    # Include routes first
    app.include_router(generate.router)
    app.include_router(embed.router)
    app.include_router(rerank.router)
    app.include_router(ocr.router)
    app.include_router(health.router)
    app.include_router(metrics.router)
    app.include_router(admin.router)
    app.include_router(status.router)

    # Middlewares (Starlette wraps last-added outermost, so ErrorMiddleware
    # is added last to catch all)
    app.add_middleware(CorrelationMiddleware, clock=deps.clock)
    app.add_middleware(IdentityMiddleware, provider=deps.identity_provider)
    app.add_middleware(
        LimitsMiddleware,
        max_body_bytes=deps.max_body_bytes,
        max_inflight_requests=deps.max_inflight,
        request_timeout_ms=deps.request_timeout_ms,
    )
    app.add_middleware(ErrorMiddleware)

    return app
