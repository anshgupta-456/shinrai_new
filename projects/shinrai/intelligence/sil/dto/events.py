"""Frozen SIL event types + degraded flags DTO (P4-M10)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

# GA transitional SSE event set — frozen for Phase 4 exit (spec §P4-M10 / design §20.1).
SilEventType = Literal[
    "run_started",
    "intent",
    "plan",
    "node_started",
    "node_finished",
    "token",
    "citation",
    "approval_draft",
    "degraded",
    "error",
    "done",
]

SIL_EVENT_TYPES: Final[frozenset[str]] = frozenset(
    {
        "run_started",
        "intent",
        "plan",
        "node_started",
        "node_finished",
        "token",
        "citation",
        "approval_draft",
        "degraded",
        "error",
        "done",
    }
)


@dataclass(frozen=True, slots=True)
class DegradedFlags:
    """Honesty flags for retrieval / model degrade paths (design §15 spirit)."""

    dense_used: bool = True
    rerank_used: bool = True
    lexical_only: bool = False
    product_ocr_stub: bool = False
    memory_degraded: bool = False
    spark_unavailable: bool = False

    def reasons(self) -> tuple[str, ...]:
        out: list[str] = []
        if not self.dense_used:
            out.append("dense_unused")
        if not self.rerank_used:
            out.append("rerank_unused")
        if self.lexical_only:
            out.append("lexical_only")
        if self.product_ocr_stub:
            out.append("product_ocr_stub")
        if self.memory_degraded:
            out.append("memory_degraded")
        if self.spark_unavailable:
            out.append("spark_unavailable")
        return tuple(out)

    def as_dict(self) -> dict[str, bool]:
        return {
            "dense_used": self.dense_used,
            "rerank_used": self.rerank_used,
            "lexical_only": self.lexical_only,
            "product_ocr_stub": self.product_ocr_stub,
            "memory_degraded": self.memory_degraded,
            "spark_unavailable": self.spark_unavailable,
        }
