"""Executive summary (§1) and final engineering verdict (§18).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

The verdict is composed, not templated. Each paragraph is emitted **only when the
facts that justify it are present**, so an unqualified sentence never appears on a
run that did not earn it — the failure mode of every generated summary that reads
well and means nothing.

It is written in the register of a design review a Japanese enterprise customer
would receive: what was reconstructed, what is authoritative, what is not, and
what may be done with it. Not "the pipeline scored 0.73".
"""
from __future__ import annotations

from .context import ReviewContext
from .model import (
    Correctness,
    EngineeringVerdict,
    ExecutiveSummary,
    ManufacturingRisk,
    MissingInformation,
    NearMissAssessment,
    Recommendation,
    RiskBand,
    RootCause,
    RuleViolation,
    Severity,
    TrustDashboard,
    TrustLevel,
)

_STATUS_BY_RISK: dict[RiskBand, tuple[str, str]] = {
    RiskBand.LOW: ("Model reconstructed and verified.", "モデルを再構成し検証しました。"),
    RiskBand.MODERATE: ("Model reconstructed with open items.",
                        "モデルを再構成しましたが、未確定事項があります。"),
    RiskBand.HIGH: ("Model reconstructed but not verifiable against the drawing.",
                    "モデルを再構成しましたが、図面との照合ができていません。"),
    RiskBand.UNACCEPTABLE: ("Model could not be reconstructed to a usable standard.",
                            "使用に足るモデルを再構成できませんでした。"),
}


def build_summary(
    ctx: ReviewContext, trust: TrustDashboard, risk: ManufacturingRisk, root: RootCause
) -> ExecutiveSummary:
    if ctx.final_ir is None:
        status_en = "No model was produced by this run."
        status_ja = "この実行ではモデルが生成されませんでした。"
    else:
        status_en, status_ja = _STATUS_BY_RISK[risk.band]

    if root.blocked_by_infrastructure is not None or root.condition is not None and root.stage is None:
        headline_en = (
            "This run was blocked before it could make an engineering judgement; the result "
            "reflects a service outage, not the drawing."
        )
        headline_ja = (
            "本実行はサービス障害により中断されました。結果は図面の内容を反映していません。"
        )
    elif root.stage is not None:
        headline_en = (
            f"{root.stage_name_en} is the earliest point at which this reconstruction "
            f"departed from the drawing. {root.issue_en}"
        )
        headline_ja = f"最初の逸脱は{root.stage_name_ja}で発生しました。"
    else:
        headline_en = (
            "Every engineering decision in this reconstruction is supported by the drawing."
        )
        headline_ja = "本再構成の技術的判断はすべて図面に裏付けられています。"

    return ExecutiveSummary(
        status_en=status_en,
        status_ja=status_ja,
        engineering_trust=trust.overall,
        risk=risk.band,
        recommendation=risk.recommendation,
        recommendation_en=risk.recommendation_en,
        recommendation_ja=risk.recommendation_ja,
        headline_en=headline_en,
        headline_ja=headline_ja,
    )


_SCOPE: dict[Recommendation, tuple[str, str]] = {
    Recommendation.RELEASE: (
        "This review supports release of the reconstructed model for manufacture.",
        "本レビューは、再構成モデルの製造への使用を支持します。",
    ),
    Recommendation.RELEASE_WITH_REVIEW: (
        "This review supports use of the reconstructed model for quotation, and for "
        "manufacture once a named engineer has confirmed the items listed above.",
        "本レビューは、見積での使用、および上記事項を技術者が確認した後の製造利用を支持します。",
    ),
    Recommendation.HUMAN_REVIEW_REQUIRED: (
        "This review supports use of the reconstructed model for internal estimation only. "
        "It is not a substitute for engineering judgement on the items listed above.",
        "本レビューは社内概算での使用のみを支持します。上記事項について技術判断が必要です。",
    ),
    Recommendation.REJECT: (
        "This review does not support use of the reconstructed model for quotation or for "
        "manufacture.",
        "本レビューは、再構成モデルの見積・製造への使用を支持しません。",
    ),
}


def build_verdict(
    ctx: ReviewContext,
    trust: TrustDashboard,
    risk: ManufacturingRisk,
    root: RootCause,
    near: list[NearMissAssessment],
    violations: list[RuleViolation],
    missing: list[MissingInformation],
) -> EngineeringVerdict:
    """The signed-off conclusion, as prose an engineer would write."""
    en: list[str] = []
    ja: list[str] = []

    # 1 — what was reconstructed, and how faithfully.
    geometry = trust.metric(TrustLevel.GEOMETRY_INTEGRITY)
    if ctx.final_ir is None:
        en.append(
            "No geometry was committed by this run, so there is no reconstruction to assess. "
            "The findings below describe the execution only."
        )
        ja.append("本実行では形状が確定していないため、評価対象の再構成はありません。")
    elif geometry is not None and geometry.measured and geometry.effective >= 0.85:
        en.append(
            "Geometry reconstruction is largely consistent with the source drawing: the base "
            "profile, its primary operation and the units are all established from the sheet."
        )
        ja.append(
            "形状の再構成は概ね原図と整合しています。基本形状・主操作・単位はいずれも図面から確定しています。"
        )
    else:
        en.append(
            "Geometry reconstruction does not follow the source drawing with confidence. "
            + (geometry.contradicting[0].statement_en if geometry and geometry.contradicting
               else "The base shape could not be established from the sheet.")
        )
        ja.append("形状の再構成は原図と十分に一致していません。")

    # 2 — what is authoritative and what is not. Only when there is a distinction.
    dimension = trust.metric(TrustLevel.DIMENSION_TRUST)
    ungrounded = [d for d in ctx.elements_in("dimensions") if d.present_at_end and not d.evidenced]
    if ungrounded:
        en.append(
            f"{len(ungrounded)} dimension(s) were inferred without support from the drawing "
            "and therefore cannot be considered authoritative. Any quotation derived from "
            "them carries that assumption."
        )
        ja.append(
            f"寸法 {len(ungrounded)} 件は図面の裏付けなく推定されたもので、正式な値とは扱えません。"
        )
    elif dimension is not None and dimension.measured and dimension.effective >= 0.95:
        en.append(
            "Every dimension carried by the model is traceable to a value stated on the "
            "drawing."
        )
        ja.append("モデルが保持するすべての寸法は、図面の記載値に遡ることができます。")

    # 3 — constraint integrity and pattern completeness.
    constraint = trust.metric(TrustLevel.CONSTRAINT_TRUST)
    partial = [n for n in near if n.outcome is Correctness.NEAR_MISS]
    if constraint is not None and constraint.measured:
        if constraint.effective >= 0.80 and partial:
            en.append(
                "Constraint integrity is acceptable, but "
                + ", ".join(f"the {n.label_en.lower()} remains only partially verified "
                            f"({n.shortfall_en})" for n in partial[:2])
                + "."
            )
            ja.append("拘束の整合性は許容範囲ですが、一部のフィーチャは部分的な確認にとどまります。")
        elif constraint.effective < 0.60:
            en.append(
                "Constraint integrity is not established: feature positions rest on assumed "
                "rather than stated relationships."
            )
            ja.append("拘束の整合性が確立されておらず、フィーチャ位置は仮定に基づいています。")

    # 4 — missing specification, only when it changes what can be done.
    blocking_missing = [m for m in missing if m.blocking or m.severity is Severity.CRITICAL]
    if blocking_missing:
        en.append(
            "The drawing package does not supply "
            + ", ".join(m.label_en.lower() for m in blocking_missing[:3])
            + ", which must be confirmed with the customer before the part can be ordered."
        )
        ja.append("発注前に客先確認が必要な仕様が不足しています。")

    # 5 — the disposition.
    scope_en, scope_ja = _SCOPE[risk.recommendation]
    if risk.recommendation is Recommendation.HUMAN_REVIEW_REQUIRED:
        en.append(
            "The reconstructed model is suitable for engineering review and for quotation, "
            "but should not be released for manufacturing without human validation."
        )
        ja.append(
            "再構成モデルは技術レビューおよび見積には使用できますが、"
            "人による検証なしに製造へ出図すべきではありません。"
        )
    elif risk.recommendation is Recommendation.REJECT:
        en.append(
            "The reconstructed model should be rejected for manufacturing. It does not carry "
            "enough verified engineering information for a shop to work from."
        )
        ja.append("再構成モデルは製造には使用できません。検証済みの技術情報が不足しています。")
    elif risk.recommendation is Recommendation.RELEASE_WITH_REVIEW:
        blocking_rules = [v for v in violations if v.blocking]
        en.append(
            "The reconstructed model is suitable for quotation and for release to "
            "manufacturing once "
            + ("the items above are confirmed." if (blocking_rules or blocking_missing)
               else "a routine engineering check has been recorded.")
        )
        ja.append("再構成モデルは見積に適し、上記確認後に製造手配が可能です。")
    else:
        en.append(
            "The reconstructed model is consistent with the drawing and carries the "
            "specifications a shop needs."
        )
        ja.append("再構成モデルは図面と整合し、製造に必要な仕様を備えています。")

    # 6 — honest limits. Never omitted when the reviewer was partially blind.
    if ctx.limitations:
        en.append(
            "This review was conducted on a partial record: "
            + " ".join(ctx.limitations[:3])
        )
        ja.append("本レビューは不完全な記録に基づいています。")

    return EngineeringVerdict(
        paragraphs_en=en,
        paragraphs_ja=ja,
        disposition=risk.recommendation,
        scope_en=scope_en,
        scope_ja=scope_ja,
    )
