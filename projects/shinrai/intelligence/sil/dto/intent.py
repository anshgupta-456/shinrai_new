"""IntentDecision DTO + taxonomy literals (P4-M2). No digest fields — ever."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

Intent = Literal[
    "chat",
    "rag_qa",
    "doc_qa",
    "ocr_workflow",
    "search",
    "summarize",
    "code_assist",
    "multi_doc_reason",
    "tool_turn",
    "agent_plan",
    "unknown",
]

DecisionSource = Literal["rules", "heuristic", "spark_fast", "hybrid"]

INTENT_VALUES: Final[frozenset[str]] = frozenset(
    {
        "chat",
        "rag_qa",
        "doc_qa",
        "ocr_workflow",
        "search",
        "summarize",
        "code_assist",
        "multi_doc_reason",
        "tool_turn",
        "agent_plan",
        "unknown",
    }
)

DECISION_SOURCES: Final[frozenset[str]] = frozenset({"rules", "heuristic", "spark_fast", "hybrid"})

RISKY_INTENTS: Final[frozenset[str]] = frozenset(
    {
        "rag_qa",
        "doc_qa",
        "ocr_workflow",
        "search",
        "multi_doc_reason",
        "tool_turn",
        "agent_plan",
    }
)

FORBIDDEN_DIGEST_KEYS: Final[frozenset[str]] = frozenset(
    {
        "digest",
        "digests",
        "model_digest",
        "weight_digest",
        "content_digest",
        "sha256",
        "gguf_digest",
        "manifest_digest",
    }
)


@dataclass(frozen=True, slots=True)
class IntentDecision:
    """Classifier output. Data only — never model digests or routing digests."""

    intent: Intent
    confidence: float
    evidence_tags: tuple[str, ...]
    web_hint: bool
    ground_hint: bool
    source: DecisionSource
