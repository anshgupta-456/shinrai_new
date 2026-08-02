"""Shared DAG fixture builders for executor tests."""

from __future__ import annotations

from typing import Any

from sil.dto.dag import DagNode, ExecutionDAG, NodeBudget, NodeOp, SparkModelRef


def make_node(
    node_id: str,
    op: NodeOp,
    *,
    deps: tuple[str, ...] = (),
    inputs: dict[str, Any] | None = None,
    max_tokens: int | None = 64,
    degrade_alternate: str | None = None,
) -> DagNode:
    return DagNode(
        node_id=node_id,
        op=op,
        deps=deps,
        inputs=inputs or {},
        budget=NodeBudget(max_tokens=max_tokens),
        degrade_alternate=degrade_alternate,
        idempotency_key_template="{run_id}:" + node_id,
    )


def make_dag(*nodes: DagNode, recipe_id: str = "fixture.v1") -> ExecutionDAG:
    routing: dict[str, SparkModelRef] = {}
    for n in nodes:
        if n.op.startswith("spark."):
            alias = str(n.inputs.get("model_alias") or "genius")
            routing[n.node_id] = SparkModelRef(alias=alias)
    return ExecutionDAG(
        run_recipe_id=recipe_id,
        recipe_version="1",
        nodes=nodes,
        routing_snapshot=routing,
        tool_allowlist=(),
    )


def fresh_state(run_id: str = "run-1") -> Any:
    from sil.dto.run import RunState

    return RunState(
        run_id=run_id,
        status="pending",
        recipe_id="fixture.v1",
        recipe_version="1",
        intent="chat",
        product="corporate",
        tenant_id="t1",
        user_id="u1",
    )
