"""Alias + product tool allowlist bindings (P4-M4/M7)."""

from __future__ import annotations

from sil.dto.intent import IntentDecision
from sil.dto.request import AnalyzedRequest
from sil.dto.session import Product
from sil.tools.allowlists import product_allowlist


def tool_allowlist_for(product: Product) -> tuple[str, ...]:
    return product_allowlist(product)


def bind_params(
    req: AnalyzedRequest,
    intent: IntentDecision,
    *,
    generate_alias: str,
    tool_allowlist: tuple[str, ...],
) -> dict[str, object]:
    """Parameter bag for recipe template substitution."""
    doc_ids = [a.doc_id for a in req.features.attachments if a.doc_id]
    return {
        "message": req.message,
        "locale": req.features.locale,
        "conversation_id": req.features.conversation_id or "",
        "doc_ids": doc_ids,
        "generate_alias": generate_alias,
        "tool_allowlist": list(tool_allowlist),
        "intent": intent.intent,
        "product": req.session.product,
        "ui_surface": req.features.ui_surface,
    }


def choose_generate_alias(intent: IntentDecision, default_alias: str) -> str:
    """Risk-aware alias pick — never digests. Tool/legal-ish → genius."""
    if intent.intent in {"tool_turn", "agent_plan", "doc_qa", "rag_qa", "multi_doc_reason"}:
        return "genius"
    if intent.intent in {"chat", "unknown"} and intent.confidence >= 0.8 and not intent.ground_hint:
        return default_alias
    return default_alias
