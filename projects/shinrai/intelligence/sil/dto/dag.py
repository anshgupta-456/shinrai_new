"""DAG / recipe DTOs (P4-M4). Alias-only routing — never digests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Literal

NodeOp = Literal[
    "spark.generate",
    "spark.embed",
    "spark.rerank",
    "spark.ocr",
    "product.ocr",
    "gbrain.search",
    "gbrain.index_check",
    "memory.recall",
    "memory.write",
    "tool.invoke",
    "context.assemble",
    "respond.stream",
    "control.clarify",
    "control.fail",
]

NODE_OPS: Final[frozenset[str]] = frozenset(
    {
        "spark.generate",
        "spark.embed",
        "spark.rerank",
        "spark.ocr",
        "product.ocr",
        "gbrain.search",
        "gbrain.index_check",
        "memory.recall",
        "memory.write",
        "tool.invoke",
        "context.assemble",
        "respond.stream",
        "control.clarify",
        "control.fail",
    }
)


@dataclass(frozen=True, slots=True)
class NodeBudget:
    max_tokens: int | None = None
    timeout_ms: int | None = None
    max_steps: int | None = None


@dataclass(frozen=True, slots=True)
class SparkModelRef:
    """Spark model reference — alias only (never GGUF path / digest)."""

    alias: str


@dataclass(frozen=True, slots=True)
class DagNode:
    node_id: str
    op: NodeOp
    deps: tuple[str, ...]
    inputs: dict[str, Any]
    budget: NodeBudget
    degrade_alternate: str | None
    idempotency_key_template: str


@dataclass(frozen=True, slots=True)
class WorkflowRecipe:
    recipe_id: str
    version: str
    required_capabilities: tuple[str, ...]
    default_generate_alias: str
    nodes: tuple[DagNode, ...]


@dataclass(frozen=True, slots=True)
class ExecutionDAG:
    run_recipe_id: str
    recipe_version: str
    nodes: tuple[DagNode, ...]
    routing_snapshot: dict[str, SparkModelRef]
    tool_allowlist: tuple[str, ...]
