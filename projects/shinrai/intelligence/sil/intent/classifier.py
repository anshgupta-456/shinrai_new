"""Hybrid intent classifier (P4-M2).

Policy (design §5.2):
1. Deterministic rules first
2. Optional Spark `fast` structured classify when enabled + ambiguous
3. Fail soft: Spark down → rules/heuristics only
4. OR-bias web/ground (heuristic ∪ classifier ∪ explicit flags)
5. Low confidence + retrieval/moat risk → `unknown` (not chat)
6. Never select digests
"""

from __future__ import annotations

import os

from sil.dto.intent import IntentDecision
from sil.dto.request import AnalyzedRequest
from sil.errors import ValidationError
from sil.intent import heuristics as heur_mod
from sil.intent import rules as rules_mod
from sil.intent.sanitize import parse_intent_decision
from sil.intent.taxonomy import RISKY_INTENTS, DecisionSource, Intent
from sil.ports.spark import SparkClassifyPort


def confidence_clarify_threshold() -> float:
    raw = os.environ.get("SIL_INTENT_CONFIDENCE_CLARIFY", "0.55")
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValidationError(
            "sil.config.bad_confidence_threshold",
            f"SIL_INTENT_CONFIDENCE_CLARIFY must be a float, got {raw!r}",
        ) from exc
    if value < 0.0 or value > 1.0:
        raise ValidationError(
            "sil.config.bad_confidence_threshold",
            "SIL_INTENT_CONFIDENCE_CLARIFY must be in [0,1]",
        )
    return value


def spark_classify_enabled() -> bool:
    return os.environ.get("SIL_INTENT_USE_SPARK", "0").strip() in {"1", "true", "TRUE", "yes"}


def classify(
    req: AnalyzedRequest,
    *,
    spark: SparkClassifyPort | None = None,
) -> IntentDecision:
    """Map AnalyzedRequest → IntentDecision. Pure aside from optional Spark port."""
    if not isinstance(req, AnalyzedRequest):
        raise ValidationError(
            "sil.intent.invalid_request",
            "classify requires an AnalyzedRequest",
            field="req",
        )

    signals = heur_mod.web_ground(req)
    rule = rules_mod.decide(req)

    spark_decision: IntentDecision | None = None
    spark_error = False
    if spark_classify_enabled() and spark is not None and rule is None:
        try:
            raw = spark.classify_structured(req)
            # Re-parse via allowlist to strip any implementation leakage.
            spark_decision = parse_intent_decision(
                {
                    "intent": raw.intent,
                    "confidence": raw.confidence,
                    "evidence_tags": list(raw.evidence_tags),
                    "web_hint": raw.web_hint,
                    "ground_hint": raw.ground_hint,
                    "source": "spark_fast",
                },
                default_source="spark_fast",
            )
        except Exception:
            # Fail soft — never raise transport/model errors to callers as 500
            # for classify library path; degrade to heuristics/rules.
            spark_error = True
            spark_decision = None

    base = _select_base(rule=rule, signals=signals, spark_decision=spark_decision)

    web_hint = bool(
        signals.web
        or (spark_decision.web_hint if spark_decision else False)
        or (req.features.mode_flags.web_enabled is True)
    )
    ground_hint = bool(
        signals.ground
        or (spark_decision.ground_hint if spark_decision else False)
        or (req.features.mode_flags.ground_enabled is True)
    )

    source = _source_label(
        rule=rule,
        spark_decision=spark_decision,
        spark_error=spark_error,
        used_heuristic=rule is None and spark_decision is None,
    )

    tags = list(base.evidence_tags)
    if spark_error:
        tags.append("spark:fail_soft")
    if web_hint and "or_bias:web" not in tags:
        tags.append("or_bias:web")
    if ground_hint and "or_bias:ground" not in tags:
        tags.append("or_bias:ground")

    decision = IntentDecision(
        intent=base.intent,
        confidence=base.confidence,
        evidence_tags=tuple(tags),
        web_hint=web_hint,
        ground_hint=ground_hint,
        source=source,
    )
    return _apply_confidence_policy(decision, req=req)


def _select_base(
    *,
    rule: rules_mod.PartialIntent | None,
    signals: heur_mod.HeuristicSignals,
    spark_decision: IntentDecision | None,
) -> IntentDecision:
    if rule is not None:
        return IntentDecision(
            intent=rule.intent,
            confidence=rule.confidence,
            evidence_tags=rule.evidence_tags,
            web_hint=False,
            ground_hint=False,
            source="rules",
        )
    if spark_decision is not None:
        return spark_decision
    if signals.partial is not None:
        return IntentDecision(
            intent=signals.partial.intent,
            confidence=signals.partial.confidence,
            evidence_tags=signals.partial.evidence_tags,
            web_hint=False,
            ground_hint=False,
            source="heuristic",
        )
    return IntentDecision(
        intent="unknown",
        confidence=0.0,
        evidence_tags=("fallback:empty",),
        web_hint=False,
        ground_hint=False,
        source="heuristic",
    )


def _source_label(
    *,
    rule: rules_mod.PartialIntent | None,
    spark_decision: IntentDecision | None,
    spark_error: bool,
    used_heuristic: bool,
) -> DecisionSource:
    del used_heuristic
    if rule is not None and spark_decision is not None:
        return "hybrid"
    if rule is not None:
        return "rules"
    if spark_decision is not None:
        return "spark_fast"
    if spark_error:
        return "hybrid"
    return "heuristic"


def _apply_confidence_policy(decision: IntentDecision, *, req: AnalyzedRequest) -> IntentDecision:
    threshold = confidence_clarify_threshold()
    intent: Intent = decision.intent

    # Design §5.2: fail soft to chat only when no retrieval/moat risk.
    if decision.confidence < threshold:
        risky = intent in RISKY_INTENTS or decision.ground_hint or decision.web_hint
        risky = risky or req.features.has_attachment
        if risky or intent != "chat":
            return IntentDecision(
                intent="unknown",
                confidence=decision.confidence,
                evidence_tags=decision.evidence_tags + ("policy:low_confidence_clarify",),
                web_hint=decision.web_hint,
                ground_hint=decision.ground_hint,
                source=decision.source,
            )
        # Low-confidence plain chat may remain chat (safe).
        return decision

    return decision
