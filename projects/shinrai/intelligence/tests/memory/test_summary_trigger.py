"""Rolling summary trigger tests."""

from __future__ import annotations

import pytest
from sil.dto.memory import ConversationTurn, MemoryNamespace
from sil.memory.conversation import InMemoryConversationStore, summary_every_n


def test_summary_triggers_after_n(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_MEMORY_SUMMARY_EVERY_N", "4")
    store = InMemoryConversationStore()
    ns = MemoryNamespace(
        tenant_id="t", product="corporate", user_id="u", conversation_id="c"
    )
    for i in range(4):
        store.append_turn(ns, ConversationTurn(role="user", text=f"turn-{i}", turn_index=i))
    before = store.get_window(ns)
    assert before.summary == ""
    assert len(before.turns) == 4
    after = store.maybe_summarize(ns)
    assert after.summary_triggered is True
    assert after.summary
    assert len(after.turns) <= summary_every_n()


def test_no_summary_below_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIL_MEMORY_SUMMARY_EVERY_N", "10")
    store = InMemoryConversationStore()
    ns = MemoryNamespace(tenant_id="t", product="corporate", conversation_id="c")
    store.append_turn(ns, ConversationTurn(role="user", text="hi", turn_index=0))
    out = store.maybe_summarize(ns)
    assert out.summary_triggered is False
    assert out.summary == ""
