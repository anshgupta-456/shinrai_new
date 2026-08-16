"""P5-M5 / SIL-BUG-04 — idempotent resume after crash mid-node."""

from __future__ import annotations

from sil.dto.run import NodeResult
from sil.exec import Executor
from sil.observability.metrics import get_metrics, reset_metrics_for_tests
from sil.runstore import InMemoryRunStore
from sil.spark_client.types import SparkRequestMeta

from tests.helpers.dag_fixtures import fresh_state, make_dag, make_node
from tests.helpers.fake_spark import FakeSparkClient


def test_write_ahead_running_before_spark() -> None:
    store = InMemoryRunStore(retention_days=0)
    seen: list[str | None] = []

    class SpySpark(FakeSparkClient):
        def embed(self, text: str, meta: SparkRequestMeta):  # type: ignore[override]
            cached = store.get_by_idempotency(meta.idempotency_key)
            seen.append(cached.status if cached is not None else None)
            return super().embed(text, meta)

    spark = SpySpark()
    dag = make_dag(
        make_node("a", "spark.embed", inputs={"text": "x", "model_alias": "embed"}),
    )
    state = store.create(fresh_state("run-wa"))
    out = Executor(store=store, spark=spark).run(dag, state)
    assert out.status == "completed"
    assert seen == ["running"]
    final = store.get_by_idempotency("run-wa:a")
    assert final is not None
    assert final.status == "completed"


def test_resume_skips_completed_nodes_no_extra_spark() -> None:
    store = InMemoryRunStore(retention_days=0)
    spark = FakeSparkClient()
    dag = make_dag(
        make_node("a", "spark.embed", inputs={"text": "x", "model_alias": "embed"}),
        make_node(
            "b",
            "spark.generate",
            deps=("a",),
            inputs={"prompt": "hi", "model_alias": "genius"},
        ),
    )
    state = store.create(fresh_state("run-done"))
    out1 = Executor(store=store, spark=spark).run(dag, state)
    assert out1.status == "completed"
    assert spark.embed_calls == 1
    assert spark.generate_calls == 1

    # Crash-resume of same durable state: completed nodes must not re-hit Spark.
    out2 = Executor(store=store, spark=spark).run(dag, out1)
    assert out2.status == "completed"
    assert spark.embed_calls == 1
    assert spark.generate_calls == 1


def test_crash_between_success_and_commit_resumes_with_same_key() -> None:
    """Simulate SIL-BUG-04: durable running left behind; resume finishes once."""
    reset_metrics_for_tests()
    store = InMemoryRunStore(retention_days=0)
    spark = FakeSparkClient()
    dag = make_dag(
        make_node("a", "spark.embed", inputs={"text": "x", "model_alias": "embed"}),
    )
    state = store.create(fresh_state("run-crash"))
    idem = "run-crash:a"
    running = NodeResult(
        node_id="a",
        status="running",
        output={},
        error=None,
        attempts=0,
        idempotency_key=idem,
    )
    state.node_results["a"] = running
    store.append_node(state.run_id, running)
    store.put_idempotency(idem, running)
    state.status = "running"
    store.save(state)

    out = Executor(store=store, spark=spark).run(dag, state)
    assert out.status == "completed"
    assert spark.embed_calls == 1
    assert out.node_results["a"].status == "completed"
    assert out.node_results["a"].idempotency_key == idem
    snap = get_metrics().snapshot()
    resumes = snap.get("sil_idempotent_resume_total")
    assert isinstance(resumes, dict)
    assert resumes.get("spark.embed", 0) >= 1

    # Second resume: completed → no more Spark.
    out2 = Executor(store=store, spark=spark).run(dag, out)
    assert out2.status == "completed"
    assert spark.embed_calls == 1
