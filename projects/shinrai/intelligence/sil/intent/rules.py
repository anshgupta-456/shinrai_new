"""Deterministic intent gates (design §5.2 — first)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

from sil.dto.intent import DecisionSource, Intent, IntentDecision
from sil.dto.request import AnalyzedRequest


@dataclass(frozen=True, slots=True)
class PartialIntent:
    intent: Intent
    confidence: float
    evidence_tags: tuple[str, ...]


def decide(req: AnalyzedRequest) -> PartialIntent | None:
    """RuleGate.decide — high-confidence deterministic mapping or None."""
    surface = req.features.ui_surface
    families = {a.mime_family for a in req.features.attachments}
    msg = req.message.lower()
    doc_ids = [a.doc_id for a in req.features.attachments if a.doc_id]

    if surface == "ocr" or _ocr_signal(msg, families):
        return PartialIntent(
            intent="ocr_workflow",
            confidence=0.95,
            evidence_tags=("rule:ui_or_mime_ocr",),
        )

    if surface == "search":
        return PartialIntent(
            intent="search",
            confidence=0.95,
            evidence_tags=("rule:ui_search",),
        )

    if surface in {"email", "calendar", "meetings", "approvals"}:
        return PartialIntent(
            intent="tool_turn",
            confidence=0.92,
            evidence_tags=(f"rule:ui_{surface}",),
        )

    if surface == "brain":
        return PartialIntent(
            intent="rag_qa",
            confidence=0.9,
            evidence_tags=("rule:ui_brain",),
        )

    if len(doc_ids) >= 2 or (req.features.has_attachment and len(req.features.attachments) >= 2):
        return PartialIntent(
            intent="multi_doc_reason",
            confidence=0.9,
            evidence_tags=("rule:multi_attachment",),
        )

    if surface == "doc" or _doc_signal(families, doc_ids):
        return PartialIntent(
            intent="doc_qa",
            confidence=0.9,
            evidence_tags=("rule:doc_attachment_or_surface",),
        )

    if surface in {"grading", "exams"} and req.session.product == "education":
        return PartialIntent(
            intent="tool_turn",
            confidence=0.88,
            evidence_tags=("rule:edu_surface",),
        )

    if surface == "factory" and req.session.product == "factory" and req.features.has_attachment:
        return PartialIntent(
            intent="doc_qa",
            confidence=0.85,
            evidence_tags=("rule:factory_attachment",),
        )

    return None


def to_decision(
    partial: PartialIntent,
    *,
    web_hint: bool,
    ground_hint: bool,
    source: str = "rules",
) -> IntentDecision:
    src = cast(
        DecisionSource,
        source if source in {"rules", "heuristic", "spark_fast", "hybrid"} else "rules",
    )
    return IntentDecision(
        intent=partial.intent,
        confidence=partial.confidence,
        evidence_tags=partial.evidence_tags,
        web_hint=web_hint,
        ground_hint=ground_hint,
        source=src,
    )


def _ocr_signal(msg: str, families: set[str]) -> bool:
    """Route scan/extract asks to product.ocr — PDF scans included (not image-only)."""
    ocr_families = {"image", "pdf"}
    broad = ("extract", "ocr", "scan", "読み取", "抽出", "スキャン")
    strong = ("extract text", "ocr", "テキスト化", "読み取")
    if families & ocr_families and any(k in msg for k in broad):
        return True
    # Image-only attachment with strong OCR phrasing (no broad verb required beyond strong set).
    return bool(families <= {"image"} and families and any(k in msg for k in strong))


def _doc_signal(families: set[str], doc_ids: Sequence[str]) -> bool:
    if any(doc_ids):
        return True
    return bool(families & {"pdf", "document", "spreadsheet"})
