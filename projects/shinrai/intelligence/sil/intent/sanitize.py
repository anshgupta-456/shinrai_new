"""Sanitize classifier payloads — strip digests, clamp confidence, validate taxonomy."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, cast

from sil.dto.intent import (
    DECISION_SOURCES,
    FORBIDDEN_DIGEST_KEYS,
    INTENT_VALUES,
    DecisionSource,
    Intent,
    IntentDecision,
)
from sil.errors import ValidationError


def assert_no_digest_fields(payload: Mapping[str, Any], *, where: str) -> None:
    for key in payload:
        lowered = str(key).lower()
        if lowered in FORBIDDEN_DIGEST_KEYS or "digest" in lowered:
            raise ValidationError(
                "sil.intent.digest_forbidden",
                f"digest-related field {key!r} forbidden in {where}",
                field=str(key),
            )


def _looks_like_sha256(value: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-fA-F]{64}", value.strip()))


def parse_intent_decision(payload: Mapping[str, Any], *, default_source: str) -> IntentDecision:
    """Parse a mapping into IntentDecision; reject digests and unknown intents."""
    if not isinstance(payload, Mapping):
        raise ValidationError(
            "sil.intent.invalid_payload",
            "intent payload must be an object",
        )
    assert_no_digest_fields(payload, where="IntentDecision")

    intent_raw = payload.get("intent")
    if intent_raw not in INTENT_VALUES:
        raise ValidationError(
            "sil.intent.unknown_intent",
            f"intent must be one of taxonomy v1, got {intent_raw!r}",
            field="intent",
        )
    intent = cast(Intent, intent_raw)

    conf_raw = payload.get("confidence", 0.0)
    if isinstance(conf_raw, bool) or not isinstance(conf_raw, (int, float)):
        raise ValidationError(
            "sil.intent.invalid_confidence",
            "confidence must be a number",
            field="confidence",
        )
    confidence = float(conf_raw)
    if confidence < 0.0 or confidence > 1.0:
        raise ValidationError(
            "sil.intent.invalid_confidence",
            "confidence must be in [0,1]",
            field="confidence",
        )

    tags_raw = payload.get("evidence_tags", [])
    if not isinstance(tags_raw, (list, tuple)):
        raise ValidationError(
            "sil.intent.invalid_evidence",
            "evidence_tags must be a list",
            field="evidence_tags",
        )
    tags: list[str] = []
    for t in tags_raw:
        if not isinstance(t, str) or not t.strip():
            raise ValidationError(
                "sil.intent.invalid_evidence",
                "evidence_tags entries must be non-empty strings",
                field="evidence_tags",
            )
        if "digest" in t.lower() or _looks_like_sha256(t):
            raise ValidationError(
                "sil.intent.digest_forbidden",
                "evidence_tags must not contain digest material",
                field="evidence_tags",
            )
        tags.append(t.strip())

    web_hint = bool(payload.get("web_hint", False))
    ground_hint = bool(payload.get("ground_hint", False))

    source_raw = payload.get("source", default_source)
    if source_raw not in DECISION_SOURCES:
        raise ValidationError(
            "sil.intent.invalid_source",
            f"source must be one of {sorted(DECISION_SOURCES)}",
            field="source",
        )
    source = cast(DecisionSource, source_raw)

    return IntentDecision(
        intent=intent,
        confidence=confidence,
        evidence_tags=tuple(tags),
        web_hint=web_hint,
        ground_hint=ground_hint,
        source=source,
    )


def decision_to_public_dict(decision: IntentDecision) -> dict[str, object]:
    """Serialize only allowlisted fields (no accidental digest leakage)."""
    return {
        "intent": decision.intent,
        "confidence": decision.confidence,
        "evidence_tags": list(decision.evidence_tags),
        "web_hint": decision.web_hint,
        "ground_hint": decision.ground_hint,
        "source": decision.source,
    }
