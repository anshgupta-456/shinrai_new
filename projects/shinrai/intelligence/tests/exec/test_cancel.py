"""Cancel stops dependents + invokes Spark cancel."""

from __future__ import annotations

from sil.exec import Executor
from sil.runstore import InMemoryRunStore

from tests.helpers.dag_fixtures import fresh_state, make_dag, make_node
from tests.helpers.fake_spark import FakeSparkClient


def test_cancel_stops_dependents_and_invokes_spark_cancel() -> None:
    import threading

    spark = FakeSparkClient()
    cancel = threading.Event()

    class WatchingStore(InMemoryRunStore):
        def append_event(self, run_id: str, event: dict[str, object]) -> None:
            super().append_event(run_id, event)
            if event.get("type") == "node_finished" and event.get("node_id") == "a":
                cancel.set()

    store = WatchingStore()
    dag = make_dag(
        make_node(
            "a",
            "spark.embed",
            inputs={"text": "x", "model_alias": "embed"},
        ),
        make_node(
            "b",
            "spark.generate",
            deps=("a",),
            inputs={"model_alias": "genius", "prompt": "hi"},
        ),
        make_node("c", "respond.stream", deps=("b",)),
    )
    state = store.create(fresh_state("run-cancel"))
    out = Executor(store=store, spark=spark).run(dag, state, cancel=cancel)
    assert out.status == "cancelled"
    assert out.node_results["a"].status == "completed"
    assert out.node_results["b"].status in {"cancelled", "skipped"}
    assert out.node_results["c"].status in {"cancelled", "skipped"}
    assert spark.cancel_calls  # best-effort cancel of a's request_id
    assert spark.generate_calls == 0
