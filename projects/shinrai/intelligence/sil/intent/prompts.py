"""Structured-classify prompt for Spark `fast` (alias only — never digests)."""

from __future__ import annotations

from sil.dto.request import AnalyzedRequest
from sil.intent.taxonomy import INTENT_VALUES

CLASSIFY_SCHEMA_HINT = (
    '{"intent":"<one of taxonomy>","confidence":0.0-1.0,'
    '"evidence_tags":["..."],"web_hint":true|false,"ground_hint":true|false}'
)


def fast_model_alias() -> str:
    """SIL_MODEL_ALIAS_FAST — alias name only; never a digest."""
    import os

    alias = os.environ.get("SIL_MODEL_ALIAS_FAST", "fast").strip()
    if not alias or "/" in alias or alias.startswith("sha") or len(alias) > 64:
        # Reject digest-shaped / path-shaped values fail-closed to default.
        return "fast"
    return alias


def build_classify_prompt(req: AnalyzedRequest) -> str:
    """Build a structured JSON classify prompt. Message is truncated for safety."""
    message = req.message
    if len(message) > 4000:
        message = message[:4000] + "…"
    families = ",".join(sorted({a.mime_family for a in req.features.attachments})) or "none"
    intents = ", ".join(sorted(INTENT_VALUES))
    return (
        "Classify the user request into exactly one intent.\n"
        f"Allowed intents: {intents}\n"
        "Return ONLY compact JSON matching: "
        f"{CLASSIFY_SCHEMA_HINT}\n"
        "Never include model digests, hashes, or routing digests.\n"
        f"locale={req.features.locale} ui_surface={req.features.ui_surface} "
        f"product={req.session.product} has_attachment={req.features.has_attachment} "
        f"mime_families={families} query_length={req.features.query_length}\n"
        f"user_message:\n{message}\n"
    )
