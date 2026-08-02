"""Intent → CapabilityPlan planner (design §6.2 / P4-M3)."""

from __future__ import annotations

import os

from sil.capabilities.registry import CapabilityRegistry
from sil.dto.capability import CapabilityPlan, PlanConstraints
from sil.dto.intent import Intent, IntentDecision
from sil.dto.request import AnalyzedRequest
from sil.errors import ValidationError

# Design §5.1 default capability columns (seed map). spark.ocr never defaulted.
_INTENT_DEFAULTS: dict[Intent, tuple[str, ...]] = {
    "chat": ("spark.generate",),
    "rag_qa": ("rag.hybrid_retrieve", "spark.generate"),
    "doc_qa": ("rag.hybrid_retrieve", "spark.generate"),
    "ocr_workflow": ("product.ocr", "spark.generate"),
    "search": ("fts_search", "spark.rerank", "spark.generate"),
    "summarize": ("spark.generate",),
    "code_assist": ("spark.generate",),
    "multi_doc_reason": ("rag.hybrid_retrieve", "spark.generate"),
    "tool_turn": ("spark.generate", "mint_email"),
    "agent_plan": ("spark.generate", "memory.recall"),
    "unknown": ("spark.generate",),
}

# Never auto-selected by attachment/OCR heuristics (OAD-P4-3).
_SPARK_OCR_ID = "spark.ocr"


def memory_recall_char_threshold() -> int:
    raw = os.environ.get("SIL_MEMORY_RECALL_CHARS", "2000")
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValidationError(
            "sil.config.bad_memory_threshold",
            f"SIL_MEMORY_RECALL_CHARS must be an int, got {raw!r}",
        ) from exc
    if value < 0:
        raise ValidationError(
            "sil.config.bad_memory_threshold",
            "SIL_MEMORY_RECALL_CHARS must be >= 0",
        )
    return value


def plan_capabilities(
    intent: IntentDecision,
    req: AnalyzedRequest,
    *,
    registry: CapabilityRegistry | None = None,
) -> CapabilityPlan:
    """Expand Intent ∪ flags ∪ attachments ∪ memory − forbidden → CapabilityPlan."""
    if not isinstance(intent, IntentDecision):
        raise ValidationError(
            "sil.capability.invalid_intent",
            "intent must be an IntentDecision",
            field="intent",
        )
    if not isinstance(req, AnalyzedRequest):
        raise ValidationError(
            "sil.capability.invalid_request",
            "req must be an AnalyzedRequest",
            field="req",
        )

    reg = registry or CapabilityRegistry.load()
    selected: set[str] = set(_INTENT_DEFAULTS[intent.intent])
    flags: list[str] = [f"intent:{intent.intent}", f"source:{intent.source}"]

    if intent.web_hint:
        selected.add("web_research")
        flags.append("flag:web")
    if intent.ground_hint and intent.intent not in {"ocr_workflow"}:
        selected.add("rag.hybrid_retrieve")
        flags.append("flag:ground")

    # Attachment-derived OCR: product.ocr only — never spark.ocr by default.
    if _needs_product_ocr(req, intent.intent):
        selected.add("product.ocr")
        flags.append("flag:attachment_ocr")
    selected.discard(_SPARK_OCR_ID)

    if _needs_memory(req):
        selected.add("memory.recall")
        flags.append("flag:memory")

    forbidden_removed: list[str] = []
    allowed: set[str] = set()
    for cap_id in sorted(selected):
        # Unknown ids fail closed via get/product_allows → get.
        if not reg.product_allows(req.session.product, cap_id):
            forbidden_removed.append(cap_id)
            flags.append(f"forbidden:{cap_id}")
            continue
        allowed.add(cap_id)

    expanded = _expand_requires(allowed, reg)
    expanded.discard(_SPARK_OCR_ID)

    # Product-filter required deps as well (defense in depth).
    final: set[str] = set()
    for cap_id in sorted(expanded):
        if not reg.product_allows(req.session.product, cap_id):
            forbidden_removed.append(cap_id)
            flags.append(f"forbidden_dep:{cap_id}")
            continue
        final.add(cap_id)

    constraints = _merge_constraints(final, reg, req=req, intent=intent)
    return CapabilityPlan(
        capability_ids=frozenset(final),
        constraints=constraints,
        forbidden_removed=tuple(dict.fromkeys(forbidden_removed)),
        flags_applied=tuple(flags),
        registry_version=reg.registry_version,
    )


def _needs_product_ocr(req: AnalyzedRequest, intent: Intent) -> bool:
    if intent == "ocr_workflow":
        return True
    families = {a.mime_family for a in req.features.attachments}
    return bool(families & {"image"})


def _needs_memory(req: AnalyzedRequest) -> bool:
    if req.features.prior_summary_pointer:
        return True
    return req.features.query_length >= memory_recall_char_threshold()


def _expand_requires(seed: set[str], reg: CapabilityRegistry) -> set[str]:
    out = set(seed)
    stack = list(seed)
    while stack:
        cap_id = stack.pop()
        for req_id in reg.get(cap_id).requires:
            if req_id not in out:
                out.add(req_id)
                stack.append(req_id)
    return out


def _merge_constraints(
    ids: set[str],
    reg: CapabilityRegistry,
    *,
    req: AnalyzedRequest,
    intent: IntentDecision,
) -> PlanConstraints:
    citation = False
    moat = False
    max_tokens = req.features.budget_hints.max_tokens
    latency = None
    for cap_id in ids:
        c = reg.get(cap_id).constraints
        citation = citation or c.citation_required
        moat = moat or c.moat_required
        if c.max_tokens is not None:
            max_tokens = c.max_tokens if max_tokens is None else min(max_tokens, c.max_tokens)
        if c.latency_class is not None:
            latency = c.latency_class
    if intent.intent in {"rag_qa", "doc_qa", "multi_doc_reason"}:
        citation = True
    if intent.intent == "tool_turn" and "mint_email" in ids:
        moat = True
    return PlanConstraints(
        max_tokens=max_tokens,
        latency_class=latency,
        citation_required=citation,
        moat_required=moat,
    )
