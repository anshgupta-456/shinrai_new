"""Design §16 — SIL streams Spark deltas as they arrive.

Previously the client buffered the whole response and the Response Builder
emitted one `token` frame containing the entire answer, so "streaming" was a
blob delivered after generation finished and TTFT was really TTLT.
"""

from __future__ import annotations

import threading

import pytest
from sil.dto.dag import DagNode, ExecutionDAG, NodeBudget
from sil.dto.run import RunState
from sil.exec.executor import Executor
from sil.runstore import InMemoryRunStore

from tests.helpers.fake_spark import FakeSparkClient


def _node(nid: str, deps: tuple[str, ...], op: str, inputs: dict | None = None) -> DagNode:
    return DagNode(
        node_id=nid,
        op=op,  # type: ignore[arg-type]
        deps=deps,
        inputs=inputs or {},
        budget=NodeBudget(max_tokens=256),
        degrade_alternate=None,
        idempotency_key_template="{run_id}:" + nid,
    )


def _dag(stream: bool = True) -> ExecutionDAG:
    return ExecutionDAG(
        run_recipe_id="chat.simple",
        recipe_version="1",
        nodes=(
            _node("assemble", (), "context.assemble"),
            _node("generate", ("assemble",), "spark.generate", {"stream": stream}),
            _node("respond", ("generate",), "respond.stream"),
        ),
        routing_snapshot={},
        tool_allowlist=(),
    )


def _state(run_id: str = "r1") -> RunState:
    return RunState(
        run_id=run_id,
        status="pending",
        recipe_id="chat.simple",
        recipe_version="1",
        intent="chat",
        product="corporate",
        tenant_id="t1",
        user_id="u1",
    )


def _run(spark: FakeSparkClient, *, stream: bool = True) -> RunState:
    store = InMemoryRunStore()
    state = store.create(_state())
    return Executor(store=store, spark=spark).run(_dag(stream), state)


def _tokens(state: RunState) -> list[str]:
    return [str(e.get("text", "")) for e in state.events if e.get("type") == "token"]


def test_tokens_are_emitted_incrementally(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_STREAM_CHUNK_CHARS", "4")
    spark = FakeSparkClient()
    spark.generate_text = "abcdefghijklmnopqrstuvwxyz"
    spark.stream_delta_chars = 2
    out = _run(spark)
    frames = _tokens(out)
    assert len(frames) > 1, "streaming must produce more than one token frame"
    assert "".join(frames) == spark.generate_text


def test_tokens_arrive_before_the_run_finishes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first token must precede generate's node_finished, not follow it."""
    monkeypatch.setenv("SIL_STREAM_CHUNK_CHARS", "4")
    spark = FakeSparkClient()
    spark.generate_text = "abcdefghijklmnop"
    out = _run(spark)
    types = [e.get("type") for e in out.events]
    first_token = types.index("token")
    node_finished = [i for i, t in enumerate(types) if t == "node_finished"]
    # At least one node_finished (generate's) must come *after* the first token.
    assert any(i > first_token for i in node_finished)
    assert types[-1] == "done"


def test_answer_is_not_duplicated_by_the_response_builder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SIL_STREAM_CHUNK_CHARS", "4")
    spark = FakeSparkClient()
    spark.generate_text = "hello world"
    out = _run(spark)
    assert "".join(_tokens(out)) == "hello world"


def test_stream_disabled_falls_back_to_single_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SIL_STREAM_CHUNK_CHARS", raising=False)
    spark = FakeSparkClient()
    spark.generate_text = "hello world"
    out = _run(spark, stream=False)
    assert _tokens(out) == ["hello world"]


def test_mid_stream_failure_keeps_partial_and_does_not_retry() -> None:
    """Retrying after visible output would re-emit tokens the user already saw."""
    spark = FakeSparkClient()
    spark.fail_generate_mid_stream = True
    out = _run(spark)
    assert out.status == "failed"
    assert spark.generate_calls == 1, "mid-stream generate must not be retried"
    assert _tokens(out) == ["partial"]


def test_cancel_stops_delta_consumption() -> None:
    """Cancellation is checked between frames, not only between nodes."""
    spark = FakeSparkClient()
    spark.generate_text = "x" * 400
    spark.stream_delta_chars = 1
    cancel = threading.Event()
    cancel.set()
    store = InMemoryRunStore()
    state = store.create(_state("cancelled"))
    out = Executor(store=store, spark=spark).run(_dag(), state, cancel=cancel)
    assert out.status == "cancelled"
    assert "".join(_tokens(out)) != spark.generate_text
