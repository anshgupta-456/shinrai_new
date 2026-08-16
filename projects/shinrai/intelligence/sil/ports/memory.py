"""MemoryPort protocol (P4-M8)."""

from __future__ import annotations

from typing import Protocol

from sil.dto.memory import (
    ConversationTurn,
    ConversationWindow,
    MemoryFact,
    MemoryNamespace,
    MemoryRecallResult,
)


class MemoryPort(Protocol):
    def recall_conversation(self, ns: MemoryNamespace) -> ConversationWindow: ...

    def recall_workspace(self, ns: MemoryNamespace) -> MemoryRecallResult: ...

    def recall_semantic(
        self, ns: MemoryNamespace, *, query: str, top_k: int = 5
    ) -> MemoryRecallResult: ...

    def write_conversation_turn(
        self, ns: MemoryNamespace, turn: ConversationTurn
    ) -> None: ...

    def write_workspace_fact(self, ns: MemoryNamespace, fact: MemoryFact) -> None: ...

    def write_semantic_fact(self, ns: MemoryNamespace, fact: MemoryFact) -> None: ...

    def maybe_summarize(self, ns: MemoryNamespace) -> ConversationWindow: ...
