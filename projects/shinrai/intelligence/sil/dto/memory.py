"""Memory DTOs (P4-M8)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

MemoryLane = Literal["conversation", "workspace", "semantic"]


@dataclass(frozen=True, slots=True)
class MemoryNamespace:
    """Fail-closed ns key: (tenant, product). Never cross products."""

    tenant_id: str
    product: str
    user_id: str = ""
    conversation_id: str = ""

    def key(self) -> str:
        return f"{self.tenant_id}|{self.product}"

    def conversation_key(self) -> str:
        cid = self.conversation_id or "_"
        return f"{self.key()}|conv|{cid}"


@dataclass(frozen=True, slots=True)
class ConversationTurn:
    role: str
    text: str
    turn_index: int = 0


@dataclass(frozen=True, slots=True)
class ConversationWindow:
    turns: tuple[ConversationTurn, ...]
    summary: str = ""
    summary_triggered: bool = False


@dataclass(frozen=True, slots=True)
class MemoryFact:
    key: str
    value: str
    tenant_id: str
    product: str
    lane: MemoryLane = "workspace"
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class MemoryBlock:
    """Block shaped for Context Builder injection."""

    lane: MemoryLane
    text: str
    source_key: str = ""
    score: float = 0.0


@dataclass(frozen=True, slots=True)
class MemoryRecallResult:
    blocks: tuple[MemoryBlock, ...]
    conversation: ConversationWindow | None = None
    degraded_flags: tuple[str, ...] = ()
    ok: bool = True
