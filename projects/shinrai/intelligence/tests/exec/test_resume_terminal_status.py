"""P5-M5 resume honesty: a drained DAG is not automatically a completed run.

On the resume path, nodes journalled as failed/cancelled are seeded into the
failed set before the loop and their dependents are skipped inside it. That can
empty `pending` without a single node executing — and the executor used to fall
through to `status = "completed"` and emit `done: completed` for a run where
nothing succeeded.
"""

from __future__ import annotations

import pytest
from sil.dto.dag import DagNode, ExecutionDAG, NodeBudget
from sil.dto.run import NodeResult, RunState
from sil.exec.executor import Executor
from sil.runstore import InMemoryRunStore


def _dag() -> ExecutionDAG:
    def node(nid: str, deps: tuple[str, ...], op: str) -> DagNode:
        return DagNode(
            node_id=nid,
            op=op,  # type: ignore[arg-type]
            deps=deps,
            inputs={},
            budget=NodeBudget(),
            degrade_alternate=None,
            idempotency_key_template="{run_id}:" + nid,
        )

    return ExecutionDAG(
        run_recipe_id="chat.simple",
        recipe_version="1",
        nodes=(
            node("assemble", (), "context.assemble"),
            node("respond", ("assemble",), "respond.stream"),
        ),
        routing_snapshot={},
        tool_allowlist=(),
    )


def _resume(prior_status: str) -> RunState:
    store = InMemoryRunStore()
    state = RunState(
        run_id=f"r-{prior_status}",
        status="pending",
        recipe_id="chat.simple",
        recipe_version="1",
        intent="chat",
        product="corporate",
        tenant_id="t1",
        user_id="u1",
    )
    store.create(state)
    state.node_results["assemble"] = NodeResult(
        node_id="assemble",
        status=prior_status,  # type: ignore[arg-type]
        output={},
        error="spark_down",
        attempts=3,
        idempotency_key=f"r-{prior_status}:assemble",
    )
    return Executor(store=store).run(_dag(), state)


def _done_statuses(state: RunState) -> list[str]:
    return [str(e.get("status")) for e in state.events if e.get("type") == "done"]


def test_resume_with_journalled_failure_reports_failed() -> None:
    out = _resume("failed")
    assert out.status == "failed"
    assert out.error
    assert _done_statuses(out) == ["failed"]


def test_resume_with_journalled_cancel_reports_cancelled() -> None:
    """A skipped dependent must not upgrade a cancel into a failure."""
    out = _resume("cancelled")
    assert out.status == "cancelled"
    assert _done_statuses(out) == ["cancelled"]


@pytest.mark.parametrize("prior", ["failed", "cancelled", "skipped"])
def test_resume_never_claims_completed(prior: str) -> None:
    out = _resume(prior)
    assert out.status != "completed"
    assert "completed" not in _done_statuses(out)


def test_clean_run_still_completes() -> None:
    store = InMemoryRunStore()
    state = RunState(
        run_id="clean",
        status="pending",
        recipe_id="chat.simple",
        recipe_version="1",
        intent="chat",
        product="corporate",
        tenant_id="t1",
        user_id="u1",
    )
    store.create(state)
    out = Executor(store=store).run(_dag(), state)
    assert out.status == "completed"
    assert _done_statuses(out) == ["completed"]
    assert {n.status for n in out.node_results.values()} == {"completed"}
