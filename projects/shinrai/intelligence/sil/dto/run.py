"""Run DTOs (P4-M5 / P5-M1 timestamps)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

RunStatus = Literal[
    "pending",
    "running",
    "completed",
    "failed",
    "cancelled",
    "clarifying",
]

NodeStatus = Literal[
    "pending",
    "running",
    "completed",
    "failed",
    "cancelled",
    "skipped",
]


@dataclass(frozen=True, slots=True)
class NodeResult:
    node_id: str
    status: NodeStatus
    output: dict[str, Any]
    error: str | None
    attempts: int
    idempotency_key: str


@dataclass
class RunState:
    run_id: str
    status: RunStatus
    recipe_id: str
    recipe_version: str
    intent: str
    product: str
    tenant_id: str
    user_id: str = ""
    node_results: dict[str, NodeResult] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    degraded_flags: list[str] = field(default_factory=list)
    spark_request_ids: list[str] = field(default_factory=list)
    error: str | None = None
    budgets_consumed: dict[str, int] = field(default_factory=dict)
    # P5-M1 — ISO-8601 UTC timestamps for retention GC
    created_at: str = ""
    updated_at: str = ""
