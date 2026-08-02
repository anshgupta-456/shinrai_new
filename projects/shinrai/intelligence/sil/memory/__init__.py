"""MemoryPort façade (P4-M8) — no Spark persistence."""

from __future__ import annotations

from sil.dto.memory import (
    ConversationTurn,
    ConversationWindow,
    MemoryBlock,
    MemoryFact,
    MemoryNamespace,
    MemoryRecallResult,
)
from sil.memory.conversation import HttpConversationStore, InMemoryConversationStore
from sil.memory.semantic import SemanticStore
from sil.memory.workspace import WorkspaceStore


class MemoryService:
    """Default MemoryPort: conversation + workspace + semantic; fail-soft flags."""

    def __init__(
        self,
        *,
        conversation: InMemoryConversationStore | HttpConversationStore | None = None,
        workspace: WorkspaceStore | None = None,
        semantic: SemanticStore | None = None,
    ) -> None:
        self.conversation = conversation or HttpConversationStore()
        self.workspace = workspace or WorkspaceStore()
        self.semantic = semantic or SemanticStore()

    def recall_conversation(self, ns: MemoryNamespace) -> ConversationWindow:
        try:
            return self.conversation.get_window(ns)
        except Exception:
            return ConversationWindow(turns=(), summary="", summary_triggered=False)

    def recall_workspace(self, ns: MemoryNamespace) -> MemoryRecallResult:
        try:
            return self.workspace.recall(ns)
        except Exception:
            return MemoryRecallResult(
                blocks=(),
                degraded_flags=("memory_workspace_down",),
                ok=False,
            )

    def recall_semantic(
        self, ns: MemoryNamespace, *, query: str, top_k: int = 5
    ) -> MemoryRecallResult:
        try:
            return self.semantic.recall(ns, query=query, top_k=top_k)
        except Exception:
            return MemoryRecallResult(
                blocks=(),
                degraded_flags=("memory_semantic_down",),
                ok=False,
            )

    def write_conversation_turn(
        self, ns: MemoryNamespace, turn: ConversationTurn
    ) -> None:
        self.conversation.append_turn(ns, turn)

    def write_workspace_fact(self, ns: MemoryNamespace, fact: MemoryFact) -> None:
        self.workspace.write(ns, fact)

    def write_semantic_fact(self, ns: MemoryNamespace, fact: MemoryFact) -> None:
        self.semantic.write(ns, fact)

    def maybe_summarize(self, ns: MemoryNamespace) -> ConversationWindow:
        return self.conversation.maybe_summarize(ns)

    def recall_all(
        self,
        ns: MemoryNamespace,
        *,
        query: str = "",
        lanes: tuple[str, ...] = ("conversation", "workspace", "semantic"),
    ) -> MemoryRecallResult:
        """Combined recall for memory.recall nodes — never mixes doc RAG."""
        blocks: list[MemoryBlock] = []
        flags: list[str] = []
        conv: ConversationWindow | None = None
        if "conversation" in lanes:
            conv = self.recall_conversation(ns)
            if conv.summary:
                blocks.append(
                    MemoryBlock(lane="conversation", text=conv.summary, source_key="summary")
                )
            for t in conv.turns[-6:]:
                blocks.append(
                    MemoryBlock(
                        lane="conversation",
                        text=f"{t.role}: {t.text}",
                        source_key=f"turn:{t.turn_index}",
                    )
                )
            if isinstance(self.conversation, HttpConversationStore) and self.conversation.degraded:
                flags.append("memory_conversation_down")
        if "workspace" in lanes:
            ws = self.recall_workspace(ns)
            blocks.extend(ws.blocks)
            flags.extend(ws.degraded_flags)
        if "semantic" in lanes:
            sem = self.recall_semantic(ns, query=query)
            blocks.extend(sem.blocks)
            flags.extend(sem.degraded_flags)
            if self.semantic.degraded:
                flags.append("memory_degraded")
        return MemoryRecallResult(
            blocks=tuple(blocks),
            conversation=conv,
            degraded_flags=tuple(dict.fromkeys(flags)),
            ok=True,
        )


def default_memory_port() -> MemoryService:
    return MemoryService()
