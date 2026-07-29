"""Manufacturing risk (§17).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

The band is a pure function of three things: overall engineering trust, the
blocking rule violations, and whether the structural levels of the ladder hold.
Keeping it pure matters more than it looks — the counterfactual engine (§10) and
the recovery ranker (§11) both re-band a hypothetical trust score, and if the
banding were entangled with the narrative they would drift from the real verdict
and start promising risk reductions the review does not agree with.

**This never overrides ``verify.py``.** When the deterministic geometry check
passed but this review still bands HIGH, both are reported: the check says the
geometry is emittable, the review says a human should look at it first. Those are
different questions and silently collapsing them would be the failure this whole
subsystem exists to prevent.
"""
from __future__ import annotations

from factory_kernel.trace import StageId

from .context import ReviewContext
from .model import (
    Basis,
    ManufacturingRisk,
    Recommendation,
    RiskBand,
    RiskReason,
    RuleViolation,
    Severity,
    TraceRef,
    TraceRefKind,
    TrustDashboard,
    TrustLevel,
)

#: Levels that must hold for a part to be made at all. A dimension you cannot
#: trust is not a documentation problem — it is a scrapped part.
STRUCTURAL_LEVELS: tuple[TrustLevel, ...] = (
    TrustLevel.GEOMETRY_INTEGRITY,
    TrustLevel.FEATURE_TRUST,
    TrustLevel.DIMENSION_TRUST,
)

#: Overall-trust thresholds, before any blocking-violation escalation.
_BANDS: tuple[tuple[float, RiskBand], ...] = (
    (0.85, RiskBand.LOW),
    (0.70, RiskBand.MODERATE),
    (0.45, RiskBand.HIGH),
)


def risk_band(
    trust: TrustDashboard,
    *,
    blocking_violations: int = 0,
    structural_floor: float | None = None,
) -> RiskBand:
    """Band one (possibly hypothetical) trust dashboard.

    ``structural_floor`` is computed from the dashboard when not supplied; the
    parameter exists so a counterfactual can band a projected state without
    rebuilding the metric list.
    """
    band = RiskBand.UNACCEPTABLE
    for threshold, candidate in _BANDS:
        if trust.overall >= threshold:
            band = candidate
            break

    if structural_floor is None:
        scored = [
            trust.score(level) for level in STRUCTURAL_LEVELS
            if (m := trust.metric(level)) is not None and m.measured
        ]
        structural_floor = min(scored) if scored else 1.0

    # A structural level that does not hold cannot be averaged away by strong
    # documentation elsewhere: a part with untrustworthy dimensions is at least
    # HIGH risk no matter how tidy the title block was.
    if structural_floor < 0.50:
        band = max(band, RiskBand.UNACCEPTABLE, key=_rank)
    elif structural_floor < 0.70:
        band = max(band, RiskBand.HIGH, key=_rank)

    if blocking_violations >= 3:
        band = max(band, RiskBand.UNACCEPTABLE, key=_rank)
    elif blocking_violations >= 1:
        band = max(band, RiskBand.HIGH, key=_rank)

    return band


def _rank(band: RiskBand) -> int:
    from .model import RISK_RANK
    return RISK_RANK[band]


_DISPOSITION: dict[RiskBand, tuple[Recommendation, str, str]] = {
    RiskBand.LOW: (
        Recommendation.RELEASE_WITH_REVIEW,
        "Suitable for quotation and for release to manufacturing after a routine "
        "engineering check.",
        "見積および通常の技術確認を経た製造手配に適します。",
    ),
    RiskBand.MODERATE: (
        Recommendation.RELEASE_WITH_REVIEW,
        "Suitable for quotation. A named engineer should confirm the flagged items before "
        "the part is released for manufacturing.",
        "見積には使用できます。製造手配前に指摘事項を技術者が確認してください。",
    ),
    RiskBand.HIGH: (
        Recommendation.HUMAN_REVIEW_REQUIRED,
        "Human engineering review is required before this model is used for anything "
        "beyond internal estimation.",
        "社内概算を超えて使用する前に、技術者によるレビューが必要です。",
    ),
    RiskBand.UNACCEPTABLE: (
        Recommendation.REJECT,
        "Reject for manufacturing. The reconstruction does not carry enough verified "
        "engineering information to be acted on.",
        "製造には使用できません。検証済みの技術情報が不足しています。",
    ),
}


def build_risk(
    ctx: ReviewContext,
    trust: TrustDashboard,
    violations: list[RuleViolation],
    missing_blocking: int = 0,
) -> ManufacturingRisk:
    """The final manufacturing recommendation, with its reasons."""
    blocking = [v for v in violations if v.blocking]
    band = risk_band(trust, blocking_violations=len(blocking) + missing_blocking)

    reasons: list[RiskReason] = []
    for v in blocking[:6]:
        reasons.append(RiskReason(
            code=v.code,
            statement_en=v.title_en + (f" — {v.subject}" if v.subject else ""),
            statement_ja=v.title_ja,
            severity=v.severity,
            provenance=list(v.provenance),
        ))

    for level in STRUCTURAL_LEVELS:
        metric = trust.metric(level)
        if metric is None or not metric.measured or metric.effective >= 0.70:
            continue
        reasons.append(RiskReason(
            code=f"low_{level.value}",
            statement_en=(
                f"{metric.label_en} stands at {metric.effective:.0%}"
                + (f", limited by {metric.capped_by.value.replace('_', ' ')}."
                   if metric.capped_by else ".")
            ),
            statement_ja=f"{metric.label_ja}は {metric.effective:.0%} です。",
            severity=Severity.MAJOR if metric.effective >= 0.45 else Severity.CRITICAL,
            provenance=[TraceRef(
                kind=TraceRefKind.RULE, ref=f"trust:{level.value}",
                detail_en=metric.basis_en,
            )],
        ))

    vr = ctx.verify_report
    verify_ok = bool(vr.get("ok")) if vr else None
    if verify_ok is False:
        reasons.append(RiskReason(
            code="verify_not_passed",
            statement_en="The deterministic geometry check did not pass.",
            statement_ja="決定的な形状検証に合格していません。",
            severity=Severity.CRITICAL,
            provenance=[TraceRef(kind=TraceRefKind.ARTIFACT, ref="verify_report",
                                 stage=StageId.MECHANICAL_REVIEW)],
        ))
    elif verify_ok is True and band in (RiskBand.HIGH, RiskBand.UNACCEPTABLE):
        # Say this out loud rather than letting the two verdicts differ quietly.
        reasons.append(RiskReason(
            code="verify_passed_review_disagrees",
            statement_en=(
                "The deterministic geometry check passed, but it validates internal "
                "consistency, not agreement with the drawing. This review's concerns are "
                "about evidence, which that check does not examine."
            ),
            statement_ja=(
                "形状検証は合格していますが、これは内部整合性の確認であり図面との一致は検証しません。"
            ),
            severity=Severity.INFO,
            provenance=[TraceRef(kind=TraceRefKind.ARTIFACT, ref="verify_report",
                                 stage=StageId.MECHANICAL_REVIEW)],
        ))

    if not reasons:
        reasons.append(RiskReason(
            code="no_blocking_concern",
            statement_en="No blocking engineering concern was identified in the record.",
            statement_ja="記録上、製造を妨げる技術的懸念は確認されませんでした。",
            severity=Severity.INFO,
            provenance=[TraceRef(kind=TraceRefKind.RULE, ref="engineering_rules",
                                 detail_en="all rules evaluated, none blocking")],
        ))

    disposition, text_en, text_ja = _DISPOSITION[band]
    return ManufacturingRisk(
        band=band,
        reasons=reasons,
        recommendation=disposition,
        recommendation_en=text_en,
        recommendation_ja=text_ja,
        verify_ok=verify_ok,
        readiness=ctx.readiness,
    )


def basis_of(risk: ManufacturingRisk) -> Basis:
    """Risk is always an inference — it projects a completed run onto a future part."""
    return Basis.INFERRED
