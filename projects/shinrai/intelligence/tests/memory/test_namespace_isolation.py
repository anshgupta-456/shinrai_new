"""Edu ⊥ Corp memory namespace isolation."""

from __future__ import annotations

from sil.dto.memory import MemoryFact, MemoryNamespace
from sil.memory import MemoryService
from sil.memory.conversation import InMemoryConversationStore
from sil.memory.semantic import SemanticStore
from sil.memory.workspace import WorkspaceStore


def test_workspace_isolated_by_product() -> None:
    mem = MemoryService(
        conversation=InMemoryConversationStore(),
        workspace=WorkspaceStore(),
        semantic=SemanticStore(base_url=""),
    )
    corp = MemoryNamespace(tenant_id="t1", product="corporate", user_id="u1")
    edu = MemoryNamespace(tenant_id="t1", product="education", user_id="u1")
    mem.write_workspace_fact(
        corp,
        MemoryFact(
            key="project",
            value="HOSHIZORA",
            tenant_id="t1",
            product="corporate",
            lane="workspace",
        ),
    )
    corp_recall = mem.recall_workspace(corp)
    edu_recall = mem.recall_workspace(edu)
    assert any("HOSHIZORA" in b.text for b in corp_recall.blocks)
    assert edu_recall.blocks == ()


def test_conversation_isolated_by_product() -> None:
    from sil.dto.memory import ConversationTurn

    store = InMemoryConversationStore()
    mem = MemoryService(conversation=store, workspace=WorkspaceStore(), semantic=SemanticStore(""))
    corp = MemoryNamespace(
        tenant_id="t1", product="corporate", user_id="u1", conversation_id="c1"
    )
    edu = MemoryNamespace(
        tenant_id="t1", product="education", user_id="u1", conversation_id="c1"
    )
    mem.write_conversation_turn(corp, ConversationTurn(role="user", text="corp secret"))
    assert mem.recall_conversation(corp).turns
    assert mem.recall_conversation(edu).turns == ()


def test_semantic_isolated_by_tenant() -> None:
    mem = MemoryService(
        conversation=InMemoryConversationStore(),
        workspace=WorkspaceStore(),
        semantic=SemanticStore(""),
    )
    a = MemoryNamespace(tenant_id="tenant-a", product="corporate")
    b = MemoryNamespace(tenant_id="tenant-b", product="corporate")
    mem.write_semantic_fact(
        a,
        MemoryFact(
            key="pref",
            value="likes keigo",
            tenant_id="tenant-a",
            product="corporate",
            lane="semantic",
        ),
    )
    assert mem.recall_semantic(a, query="keigo").blocks
    assert mem.recall_semantic(b, query="keigo").blocks == ()
