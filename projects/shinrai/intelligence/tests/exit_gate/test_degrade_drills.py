"""Honesty / degrade drills (P4-M10)."""

from __future__ import annotations

import pytest
from sil.exec import Executor
from sil.observability.metrics import get_metrics, reset_metrics_for_tests
from sil.runstore import InMemoryRunStore

from tests.helpers.dag_fixtures import fresh_state, make_dag, make_node
from tests.helpers.fake_spark import FakeSparkClient


def test_embed_down_soft_degrades(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sil.exec.retries.sleep_backoff", lambda _s: None)
    reset_metrics_for_tests()
    store = InMemoryRunStore()
    spark = FakeSparkClient()
    spark.fail_embed_times = 99
    spark.generate_text = "ok"
    dag = make_dag(
        make_node(
            "emb",
            "spark.embed",
            inputs={"text": "q", "model_alias": "embed"},
            degrade_alternate="gbrain.lexical_only",
        ),
        make_node(
            "gen",
            "spark.generate",
            deps=("emb",),
            inputs={"prompt": "hi", "model_alias": "genius"},
        ),
    )
    out = Executor(store=store, spark=spark).run(dag, store.create(fresh_state("deg-emb")))
    assert out.status == "completed"
    assert "dense_unused" in out.degraded_flags
    assert "lexical_only" in out.degraded_flags
    assert any(e.get("type") == "degraded" for e in out.events)
    snap = get_metrics().snapshot()
    assert snap["sil_degraded_total"]


def test_rerank_down_soft_degrades(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sil.exec.retries.sleep_backoff", lambda _s: None)
    store = InMemoryRunStore()
    spark = FakeSparkClient()
    spark.fail_rerank_times = 99
    dag = make_dag(
        make_node(
            "rr",
            "spark.rerank",
            inputs={"query": "q", "passages": ["a"], "model_alias": "rerank"},
            degrade_alternate="skip_rerank",
        ),
        make_node(
            "gen",
            "spark.generate",
            deps=("rr",),
            inputs={"prompt": "x", "model_alias": "genius"},
        ),
    )
    out = Executor(store=store, spark=spark).run(dag, store.create(fresh_state("deg-rr")))
    assert out.status == "completed"
    assert "rerank_unused" in out.degraded_flags


def test_rerank_soft_degrade_preserves_upstream_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sil.exec.retries.sleep_backoff", lambda _s: None)
    store = InMemoryRunStore()
    spark = FakeSparkClient()
    spark.fail_rerank_times = 99
    spark.generate_text = "ok [1]"
    dag = make_dag(
        make_node(
            "fts",
            "gbrain.search",
            inputs={"message": "policy"},
        ),
        make_node(
            "rr",
            "spark.rerank",
            deps=("fts",),
            inputs={"model_alias": "rerank"},
            degrade_alternate="skip_rerank",
        ),
        make_node(
            "gen",
            "spark.generate",
            deps=("rr",),
            inputs={"prompt": "x", "model_alias": "genius"},
        ),
    )
    # Seed fts output via a completed run path: use NullRetrieval fixture by wiring
    # Executor with default retrieval (returns synthetic lexical hit).
    out = Executor(store=store, spark=spark).run(dag, store.create(fresh_state("deg-rr-chunks")))
    assert out.status == "completed"
    rr = out.node_results["rr"]
    assert rr.status == "completed"
    assert rr.output.get("degraded") is True
    assert isinstance(rr.output.get("chunks"), list)
    assert len(rr.output["chunks"]) >= 1
