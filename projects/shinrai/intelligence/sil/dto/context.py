"""Context assembly DTOs (P4-M6)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

LocaleCode = Literal["en", "ja"]


@dataclass(frozen=True, slots=True)
class EvidenceBlock:
    """Retrieved evidence with citation ladder inputs."""

    index: int
    text: str
    score: float = 0.0
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    char_start: int | None = None
    char_end: int | None = None
    doc_id: str | None = None
    # TRUST: anchors must survive drop when citation_required.
    citation_anchor: bool = True


@dataclass(frozen=True, slots=True)
class ConversationTurn:
    """One conversation turn. Lower turn_index = older."""

    turn_index: int
    role: str
    text: str


@dataclass(frozen=True, slots=True)
class ToolResultBlock:
    """Tool/web/doc output that must be UNTRUSTED-fenced."""

    text: str
    source: str = "tool"


@dataclass(frozen=True, slots=True)
class TokenBudget:
    max_tokens: int


@dataclass(frozen=True, slots=True)
class ContextPolicy:
    citation_required: bool
    locale: LocaleCode
    product: str


@dataclass(frozen=True, slots=True)
class ContextParts:
    persona: str
    workspace_memory: str
    conversation_window: tuple[ConversationTurn, ...]
    evidence: tuple[EvidenceBlock, ...]
    tool_results: tuple[ToolResultBlock, ...]
    user_turn: str
    rolling_summary: str = ""
    # Optional extra policy fence text (merged with defaults).
    extra_fences: str = ""


@dataclass(frozen=True, slots=True)
class AssembledContext:
    text: str
    messages: tuple[dict[str, str], ...]
    citation_map: dict[int, EvidenceBlock]
    truncated_flags: tuple[str, ...]
    token_estimate: int
    locale: LocaleCode
    policy_notes: tuple[str, ...] = field(default_factory=tuple)
    # Sidecar metadata for Response Builder (bbox/page/char).
    citation_sidecar: dict[int, dict[str, Any]] = field(default_factory=dict)
