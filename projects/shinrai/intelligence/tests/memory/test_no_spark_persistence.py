"""Memory lives in MemoryPort — never Spark persistence."""

from __future__ import annotations

from sil.dto.memory import ConversationTurn, MemoryFact, MemoryNamespace
from sil.exec import Executor
from sil.memory import MemoryService
from sil.memory.conversation import InMemoryConversationStore
from sil.memory.semantic import SemanticStore
from sil.memory.workspace import WorkspaceStore
from sil.runstore import InMemoryRunStore

from tests.helpers.dag_fixtures import fresh_state, make_dag, make_node
from tests.helpers.fake_spark import FakeSparkClient


def test_multi_turn_recall_without_spark() -> None:
    mem = MemoryService(
        conversation=InMemoryConversationStore(),
        workspace=WorkspaceStore(),
        semantic=SemanticStore(""),
    )
    ns = MemoryNamespace(
        tenant_id="t1", product="corporate", user_id="u1", conversation_id="chat-1"
    )
    mem.write_conversation_turn(ns, ConversationTurn(role="user", text="codename is HOSHIZORA"))
    mem.write_conversation_turn(
        ns, ConversationTurn(role="assistant", text="Understood.", turn_index=1)
    )
    spark = FakeSparkClient()
    store = InMemoryRunStore()
    dag = make_dag(
        make_node(
            "recall",
            "memory.recall",
            inputs={"conversation_id": "chat-1", "lanes": ["conversation"]},
        ),
    )
    state = store.create(fresh_state("run-mem"))
    out = Executor(store=store, spark=spark, memory=mem).run(dag, state)
    assert out.status == "completed"
    assert spark.generate_calls == 0
    assert spark.embed_calls == 0
    text = out.node_results["recall"].output["text"]
    assert "HOSHIZORA" in text


def test_write_requires_explicit_node() -> None:
    mem = MemoryService(
        conversation=InMemoryConversationStore(),
        workspace=WorkspaceStore(),
        semantic=SemanticStore(""),
    )
    spark = FakeSparkClient()
    store = InMemoryRunStore()
    # generate alone must not write memory
    dag = make_dag(
        make_node(
            "gen",
            "spark.generate",
            inputs={"prompt": "remember my name is X", "model_alias": "genius"},
        ),
    )
    state = store.create(fresh_state("run-no-write"))
    Executor(store=store, spark=spark, memory=mem).run(dag, state)
    ns = MemoryNamespace(tenant_id="t1", product="corporate", user_id="u1")
    assert mem.recall_conversation(ns).turns == ()
    assert mem.recall_workspace(ns).blocks == ()


def test_explicit_write_then_recall() -> None:
    mem = MemoryService(
        conversation=InMemoryConversationStore(),
        workspace=WorkspaceStore(),
        semantic=SemanticStore(""),
    )
    store = InMemoryRunStore()
    dag = make_dag(
        make_node(
            "write",
            "memory.write",
            inputs={"lane": "workspace", "key": "pref", "value": "keigo"},
        ),
        make_node(
            "recall",
            "memory.recall",
            deps=("write",),
            inputs={"lanes": ["workspace"]},
        ),
    )
    state = store.create(fresh_state("run-ww"))
    out = Executor(store=store, memory=mem).run(dag, state)
    assert out.status == "completed"
    assert out.node_results["write"].output["written"] is True
    assert "keigo" in out.node_results["recall"].output["text"]


def test_fail_soft_when_semantic_http_down() -> None:
    sem = SemanticStore(base_url="http://127.0.0.1:1")  # nothing listening
    # Force HTTP path by setting base_url; local still works after degrade on recall
    # First write goes to local after HTTP fail
    ns = MemoryNamespace(tenant_id="t", product="corporate")
    sem.write(
        ns,
        MemoryFact(
            key="k",
            value="v",
            tenant_id="t",
            product="corporate",
            lane="semantic",
        ),
    )
    # recall with unreachable URL first tries HTTP then local
    result = sem.recall(ns, query="v")
    assert result.ok
    # degraded may be set if HTTP was attempted
    assert result.blocks or sem.degraded
