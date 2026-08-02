"""Topological execution order tests."""

from __future__ import annotations

from sil.exec import Executor
from sil.runstore import InMemoryRunStore

from tests.helpers.dag_fixtures import fresh_state, make_dag, make_node
from tests.helpers.fake_spark import FakeSparkClient


def test_topo_order_linear() -> None:
    store = InMemoryRunStore()
    spark = FakeSparkClient()
    dag = make_dag(
        make_node("a", "context.assemble", inputs={"message": "hello"}),
        make_node(
            "b",
            "spark.generate",
            deps=("a",),
            inputs={"model_alias": "genius"},
        ),
        make_node("c", "respond.stream", deps=("b",)),
    )
    state = store.create(fresh_state())
    out = Executor(store=store, spark=spark).run(dag, state)
    assert out.status == "completed"
    order = [
        e["node_id"]
        for e in out.events
        if e.get("type") == "node_finished" and "node_id" in e
    ]
    assert order == ["a", "b", "c"]
    assert spark.generate_calls == 1


def test_upstream_failure_skips_dependents() -> None:
    store = InMemoryRunStore()
    dag = make_dag(
        make_node("a", "control.fail", inputs={"message": "boom"}),
        make_node("b", "respond.stream", deps=("a",)),
    )
    state = store.create(fresh_state("run-fail"))
    out = Executor(store=store, spark=FakeSparkClient()).run(dag, state)
    assert out.status == "failed"
    assert out.node_results["a"].status == "failed"
    assert out.node_results["b"].status == "skipped"
