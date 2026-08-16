"""Executor wires Context Builder for context.assemble nodes."""

from __future__ import annotations

from sil.context.fences import UNTRUSTED_OPEN
from sil.exec import Executor
from sil.runstore import InMemoryRunStore

from tests.helpers.dag_fixtures import fresh_state, make_dag, make_node
from tests.helpers.fake_spark import FakeSparkClient


def test_context_assemble_handler_uses_builder() -> None:
    store = InMemoryRunStore()
    dag = make_dag(
        make_node(
            "assemble",
            "context.assemble",
            inputs={
                "message": "due date?",
                "locale": "en",
                "citation_required": True,
                "evidence": [
                    {
                        "index": 1,
                        "text": "Payment due on the 25th",
                        "score": 1.0,
                        "page": 1,
                        "citation_anchor": True,
                    }
                ],
                "tool_results": [{"text": "inbox snippet", "source": "email_read"}],
                "max_tokens": 4000,
            },
        ),
    )
    state = store.create(fresh_state("run-ctx"))
    out = Executor(store=store, spark=FakeSparkClient()).run(dag, state)
    assert out.status == "completed"
    result = out.node_results["assemble"]
    assert result.status == "completed"
    assert UNTRUSTED_OPEN in result.output["text"]
    assert "1" in result.output["citation_map"]
    assert result.output["token_estimate"] > 0
