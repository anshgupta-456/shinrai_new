"""Retry policy tests (design §14)."""

from __future__ import annotations

import pytest
from sil.exec import Executor
from sil.exec.retries import should_retry
from sil.runstore import InMemoryRunStore

from tests.helpers.dag_fixtures import fresh_state, make_dag, make_node
from tests.helpers.fake_spark import FakeSparkClient


def test_embed_retries_on_5xx(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sil.exec.retries.sleep_backoff", lambda _s: None)
    store = InMemoryRunStore()
    spark = FakeSparkClient()
    spark.fail_embed_times = 2
    spark.fail_embed_status = 503
    dag = make_dag(
        make_node("a", "spark.embed", inputs={"text": "x", "model_alias": "embed"}),
    )
    state = store.create(fresh_state("run-retry"))
    out = Executor(store=store, spark=spark).run(dag, state)
    assert out.status == "completed"
    assert spark.embed_calls == 3  # 2 fails + 1 success
    assert out.node_results["a"].attempts == 3


def test_mid_stream_generate_no_auto_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sil.exec.retries.sleep_backoff", lambda _s: None)
    store = InMemoryRunStore()
    spark = FakeSparkClient()
    spark.fail_generate_mid_stream = True
    dag = make_dag(
        make_node(
            "a",
            "spark.generate",
            inputs={"prompt": "hi", "model_alias": "genius"},
        ),
    )
    state = store.create(fresh_state("run-mid"))
    out = Executor(store=store, spark=spark).run(dag, state)
    assert out.status == "failed"
    assert spark.generate_calls == 1
    assert out.node_results["a"].attempts == 1


def test_mint_tool_zero_retries() -> None:
    d = should_retry("tool.invoke", attempt=1, http_status=500, mint_tool=True)
    assert d.retry is False


def test_429_retries_without_blind_storm() -> None:
    d = should_retry("spark.embed", attempt=1, http_status=429)
    assert d.retry is True
    assert d.sleep_s > 0
    d4 = should_retry("spark.embed", attempt=1, http_status=400)
    assert d4.retry is False


def test_idempotency_dedupe_at_node_boundary() -> None:
    store = InMemoryRunStore()
    spark = FakeSparkClient()
    dag = make_dag(
        make_node("a", "spark.embed", inputs={"text": "x", "model_alias": "embed"}),
    )
    state = store.create(fresh_state("run-idem"))
    Executor(store=store, spark=spark).run(dag, state)
    assert spark.embed_calls == 1
    # Re-run same DAG/run_id key space with fresh state but same idempotency keys
    state2 = store.create(fresh_state("run-idem-2"))
    # Pre-seed idempotency from first run
    first = store.get("run-idem")
    assert first is not None
    cached = first.node_results["a"]
    store.put_idempotency(cached.idempotency_key.replace("run-idem", "run-idem-2"), cached)
    # Force same key template resolution: use identical run_id via manual key
    from sil.dto.run import NodeResult

    store.put_idempotency(
        "run-idem-2:a",
        NodeResult(
            node_id="a",
            status="completed",
            output={"cached": True},
            error=None,
            attempts=1,
            idempotency_key="run-idem-2:a",
        ),
    )
    out2 = Executor(store=store, spark=spark).run(dag, state2)
    assert out2.status == "completed"
    assert spark.embed_calls == 1  # no second Spark call
    assert out2.node_results["a"].output.get("cached") is True
