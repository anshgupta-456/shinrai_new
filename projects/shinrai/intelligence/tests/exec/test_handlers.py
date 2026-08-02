"""The eight node handlers no test ever executed.

`tests/exec/` drives the real `_HANDLERS` table, so `spark.embed`, `spark.generate`,
`respond.stream`, `context.assemble`, `tool.invoke` and `control.fail` were covered incidentally
by the topology, retry and cancellation suites. The other eight never ran: `spark.rerank`,
`spark.ocr`, `product.ocr`, `gbrain.search`, `gbrain.index_check`, `memory.recall`,
`memory.write` and `control.clarify` — among them the two that persist state and the one that
reaches the retrieval backend.

Driven through `Executor` rather than by calling handlers directly. A handler invoked in
isolation would not prove it is *reachable*: the op string in `_HANDLERS`, the dependency wiring
and the `node_outputs` plumbing are as much a part of the contract as the function body, and a
typo'd op key is exactly the kind of thing a direct call cannot catch.
"""

from __future__ import annotations

from typing import Any

from sil.dto.memory import (
    ConversationWindow,
    MemoryBlock,
    MemoryNamespace,
    MemoryRecallResult,
)
from sil.exec import Executor
from sil.runstore import InMemoryRunStore

from tests.helpers.dag_fixtures import fresh_state, make_dag, make_node
from tests.helpers.fake_spark import FakeSparkClient


class _Retrieval:
    """A retrieval port that answers, and can report itself degraded like the real adapter."""

    def __init__(self, *, hits: list[dict[str, Any]] | None = None, lexical_only: bool = False):
        self.hits = hits if hits is not None else []
        self.lexical_only = lexical_only
        self.last_degraded: list[str] = ["gbrain_http_down"] if lexical_only else []
        self.searched: list[tuple[str, list[str] | None]] = []
        self.checked: list[list[str]] = []

    def search(self, query: str, *, doc_ids: list[str] | None = None) -> list[dict[str, Any]]:
        self.searched.append((query, doc_ids))
        return self.hits

    def index_check(self, doc_ids: list[str]) -> dict[str, bool]:
        self.checked.append(list(doc_ids))
        return {d: d != "missing" for d in doc_ids}


class _Memory:
    """A duck-typed MemoryPort that records writes and can be told to degrade."""

    def __init__(self, *, degraded: bool = False, raise_on_write: bool = False) -> None:
        self.degraded = degraded
        self.raise_on_write = raise_on_write
        self.turns: list[Any] = []
        self.facts: list[Any] = []
        self.summarized = 0

    def recall_conversation(self, ns: MemoryNamespace) -> ConversationWindow:
        del ns
        return ConversationWindow(turns=(), summary="earlier: the user likes tea")

    def recall_workspace(self, ns: MemoryNamespace) -> MemoryRecallResult:
        del ns
        if self.degraded:
            return MemoryRecallResult(
                blocks=(), degraded_flags=("memory_workspace_down",), ok=False
            )
        return MemoryRecallResult(
            blocks=(MemoryBlock(lane="workspace", text="project=spark", source_key="k"),),
            degraded_flags=(),
            ok=True,
        )

    def recall_semantic(
        self, ns: MemoryNamespace, *, query: str, top_k: int = 5
    ) -> MemoryRecallResult:
        del ns, query, top_k
        return MemoryRecallResult(blocks=(), degraded_flags=(), ok=True)

    def write_conversation_turn(self, ns: MemoryNamespace, turn: Any) -> None:
        del ns
        if self.raise_on_write:
            raise RuntimeError("store unreachable")
        self.turns.append(turn)

    def write_workspace_fact(self, ns: MemoryNamespace, fact: Any) -> None:
        del ns
        if self.raise_on_write:
            raise RuntimeError("store unreachable")
        self.facts.append(fact)

    def write_semantic_fact(self, ns: MemoryNamespace, fact: Any) -> None:
        del ns
        if self.raise_on_write:
            raise RuntimeError("store unreachable")
        self.facts.append(fact)

    def maybe_summarize(self, ns: MemoryNamespace) -> ConversationWindow:
        del ns
        self.summarized += 1
        return ConversationWindow(turns=(), summary="")


def _run(*nodes: Any, **kw: Any) -> Any:
    store = InMemoryRunStore()
    dag = make_dag(*nodes)
    state = store.create(fresh_state())
    return Executor(store=store, **kw).run(dag, state)


def _output(state: Any, node_id: str) -> dict[str, Any]:
    return dict(state.node_results[node_id].output)


# -- spark.rerank ---------------------------------------------------------------------------------


def test_spark_rerank_scores_every_passage() -> None:
    spark = FakeSparkClient()

    out = _run(
        make_node(
            "r",
            "spark.rerank",
            inputs={"query": "which one", "passages": ["a", "bb", "ccc"], "model_alias": "rerank"},
        ),
        spark=spark,
    )

    assert out.status == "completed"
    assert spark.rerank_calls == 1
    results = _output(out, "r")["results"]
    assert [hit["index"] for hit in results] == [0, 1, 2], "index-aligned to the passages sent"


def test_spark_rerank_takes_passages_from_an_upstream_search() -> None:
    """The wiring that makes search → rerank a two-node recipe rather than a special case."""
    spark = FakeSparkClient()
    retrieval = _Retrieval(
        hits=[{"text": "alpha", "doc_id": "d1"}, {"text": "beta", "doc_id": "d2"}]
    )

    out = _run(
        make_node("s", "gbrain.search", inputs={"query": "q"}),
        make_node("r", "spark.rerank", deps=("s",), inputs={"query": "q"}),
        spark=spark,
        retrieval=retrieval,
    )

    assert out.status == "completed"
    assert len(_output(out, "r")["results"]) == 2, "both retrieved chunks were scored"


# -- spark.ocr ------------------------------------------------------------------------------------


def test_spark_ocr_returns_text_and_records_the_request() -> None:
    spark = FakeSparkClient()

    out = _run(make_node("o", "spark.ocr", inputs={"input": "a scanned page"}), spark=spark)

    assert out.status == "completed"
    assert spark.ocr_calls == 1
    assert _output(out, "o")["request_id"]
    assert out.spark_request_ids, "the request id must be recorded for reconciliation"


# -- product.ocr ----------------------------------------------------------------------------------


def test_product_ocr_without_an_endpoint_degrades_honestly(monkeypatch: Any) -> None:
    """**P5-C4: product OCR must never claim Spark OCR equivalence.**

    Unconfigured, it returns an empty stub and says so — `stub`, `not_spark_ocr` and a
    `product_ocr_stub` degrade flag. Silently returning empty text would let a caller believe
    the document contained none.
    """
    monkeypatch.delenv("SIL_PRODUCT_OCR_URL", raising=False)

    out = _run(make_node("p", "product.ocr", inputs={"doc_id": "d1"}))

    assert out.status == "completed"
    payload = _output(out, "p")
    assert payload["stub"] is True
    assert payload["not_spark_ocr"] is True
    assert "product_ocr_stub" in out.degraded_flags


# -- gbrain.search --------------------------------------------------------------------------------


def test_gbrain_search_builds_a_citation_map_from_the_hits() -> None:
    """The citation map is what the ladder later verifies `[n]` against, so its numbering is a
    contract: 1-based, one entry per chunk, doc_id carried through."""
    retrieval = _Retrieval(
        hits=[
            {"text": "first", "doc_id": "d1", "page": 3},
            {"text": "second", "doc_id": "d2"},
        ]
    )

    out = _run(make_node("s", "gbrain.search", inputs={"query": "q"}), retrieval=retrieval)

    payload = _output(out, "s")
    assert payload["citation_map"]["1"] == {"text": "first", "doc_id": "d1"}
    assert payload["citation_map"]["2"] == {"text": "second", "doc_id": "d2"}
    assert payload["citation_sidecar"]["1"] == {"page": 3}
    assert "2" not in payload["citation_sidecar"], "no sidecar entry when there is no locator"


def test_gbrain_search_raises_the_lexical_only_degrade_flag() -> None:
    """A dense-index outage silently falling back to lexical is a quality cliff the operator
    must be able to see; the flag is how they see it."""
    retrieval = _Retrieval(hits=[{"text": "x", "doc_id": "d"}], lexical_only=True)

    out = _run(make_node("s", "gbrain.search", inputs={"query": "q"}), retrieval=retrieval)

    assert "lexical_only" in out.degraded_flags
    assert "gbrain_http_down" in _output(out, "s")["degraded"]
    assert any(e.get("reason") == "lexical_only" for e in out.events if e.get("type") == "degraded")


def test_gbrain_search_falls_back_to_the_upstream_query() -> None:
    """A search node with no query of its own reads the text its dependency produced."""
    retrieval = _Retrieval()

    out = _run(
        make_node("a", "context.assemble", inputs={"message": "inherited question"}),
        make_node("s", "gbrain.search", deps=("a",)),
        retrieval=retrieval,
    )

    assert out.status == "completed"
    assert retrieval.searched, "search was reached"
    assert retrieval.searched[0][0], "a non-empty query was derived from upstream"


# -- gbrain.index_check ---------------------------------------------------------------------------


def test_gbrain_index_check_reports_per_document_presence() -> None:
    retrieval = _Retrieval()

    out = _run(
        make_node("c", "gbrain.index_check", inputs={"doc_ids": ["d1", "missing"]}),
        retrieval=retrieval,
    )

    assert _output(out, "c")["present"] == {"d1": True, "missing": False}


def test_gbrain_index_check_tolerates_a_missing_doc_ids_input() -> None:
    """An absent list is an empty check, not a crash — the node is optional in several recipes."""
    out = _run(make_node("c", "gbrain.index_check"), retrieval=_Retrieval())

    assert _output(out, "c")["present"] == {}


# -- memory.recall --------------------------------------------------------------------------------


def test_memory_recall_returns_blocks_and_marks_itself_as_memory_not_rag() -> None:
    """`lane_kind` and `not_doc_rag` exist so a memory block is never mistaken for a cited
    document. Memory has no bbox and no page; presenting it as RAG would put an uncitable claim
    in front of the citation ladder."""
    out = _run(
        make_node("m", "memory.recall", inputs={"conversation_id": "c1", "query": "tea"}),
        memory=_Memory(),
    )

    payload = _output(out, "m")
    assert payload["lane_kind"] == "memory"
    assert payload["not_doc_rag"] is True
    assert "project=spark" in payload["workspace_memory"]


def test_memory_recall_propagates_a_lane_degradation_to_the_run() -> None:
    out = _run(
        make_node("m", "memory.recall", inputs={"conversation_id": "c1"}),
        memory=_Memory(degraded=True),
    )

    assert "memory_workspace_down" in out.degraded_flags
    assert any(
        e.get("reason") == "memory_workspace_down"
        for e in out.events
        if e.get("type") == "degraded"
    )


def test_memory_recall_honours_an_explicit_lane_selection() -> None:
    """Recalling only the workspace lane must not touch the others — lanes are how a recipe
    keeps an unrelated conversation out of the prompt."""
    memory = _Memory()

    out = _run(
        make_node("m", "memory.recall", inputs={"conversation_id": "c1", "lanes": ["workspace"]}),
        memory=memory,
    )

    assert _output(out, "m")["lanes"] == ["workspace"]
    assert _output(out, "m")["rolling_summary"] == "", "the conversation lane was not consulted"


# -- memory.write ---------------------------------------------------------------------------------


def test_memory_write_persists_a_workspace_fact() -> None:
    memory = _Memory()

    out = _run(
        make_node(
            "w",
            "memory.write",
            inputs={"conversation_id": "c1", "lane": "workspace", "key": "k", "value": "v"},
        ),
        memory=memory,
    )

    assert _output(out, "w")["written"] is True
    assert len(memory.facts) == 1


def test_memory_write_refuses_an_empty_fact() -> None:
    """A write with no value is a validation failure, not a silent no-op: the caller believes
    something was remembered."""
    memory = _Memory()

    out = _run(
        make_node("w", "memory.write", inputs={"lane": "workspace", "key": "k", "value": ""}),
        memory=memory,
    )

    result = out.node_results["w"]
    assert result.status == "failed"
    assert "sil.memory.empty_fact" in (result.error or "")
    assert memory.facts == []


def test_memory_write_refuses_an_unknown_lane() -> None:
    out = _run(
        make_node("w", "memory.write", inputs={"lane": "telepathy", "key": "k", "value": "v"}),
        memory=_Memory(),
    )

    assert "sil.memory.bad_lane" in (out.node_results["w"].error or "")


def test_a_store_outage_degrades_rather_than_failing_the_run() -> None:
    """Design §15 fail-soft: losing the memory backend must not destroy an answer the user is
    waiting for. It must still be *visible*, which is what separates fail-soft from silent."""
    memory = _Memory(raise_on_write=True)

    out = _run(
        make_node("w", "memory.write", inputs={"lane": "workspace", "key": "k", "value": "v"}),
        memory=memory,
    )

    assert out.status == "completed"
    payload = _output(out, "w")
    assert payload["written"] is False
    assert payload["degraded"] is True
    assert "memory_write_down" in out.degraded_flags


# -- control.clarify ------------------------------------------------------------------------------


def test_control_clarify_puts_the_run_into_the_clarifying_state() -> None:
    """The status is the whole point: a clarify run is not a failure and not a completion, and
    the desktop renders a question rather than an answer off the back of it."""
    out = _run(make_node("c", "control.clarify"))

    assert out.node_results["c"].status == "completed"
    assert out.status == "clarifying"
