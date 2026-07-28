"""Mechanical diagnosis (§5) — the findings, in engineering language.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

This is the section a design engineer actually reads, and the rule that governs it
is a register rule:

    not   "Vision confidence 0.60"
    but   "Chamfer detected but not verified."

The confidence has not been thrown away — it moved into ``provenance``, where an
engineer who wants the machine number can find it. What changes is who the
sentence is written for. A finding phrased as a model diagnostic asks the reader
to be an AI engineer before they are allowed to be a mechanical one.

Every finding is synthesised from analysis that already happened — near misses,
rule violations, trust contradictions, propagation conditions — and is
deduplicated by code so the same fact is never stated twice in two vocabularies.
"""
from __future__ import annotations

from factory_kernel.trace import STAGE_NAMES, StageId

from .context import ReviewContext
from .model import (
    Basis,
    ConditionId,
    Correctness,
    MechanicalFinding,
    MissingInformation,
    NearMissAssessment,
    PropagationGraph,
    RuleViolation,
    Severity,
    TraceRef,
    TraceRefKind,
    TrustDashboard,
    TrustLevel,
)

#: Register guard: machine-learning vocabulary that has no place in a design
#: review. "Model" and "geometry" are NOT here — a CAD model is a mechanical
#: engineering noun, and banning it would push the prose into circumlocution.
#: What is banned is language that asks the reader to be an AI engineer first.
#:
#: Enforced by the test suite rather than by runtime filtering, so a regression is
#: caught at authoring time instead of silently blanking a finding in front of an
#: operator.
FORBIDDEN_VOCABULARY: tuple[str, ...] = (
    "confidence", "vlm", "llm", "ocr", "inference", "token", "prompt",
    "neural", "embedding", "pipeline", "downstream stage", "vision model",
)


def _finding(
    code: str, en: str, ja: str, severity: Severity, *,
    owner: StageId | None = None, subject: str = "",
    basis: Basis = Basis.VERIFIED,
    provenance: list[TraceRef] | None = None,
) -> MechanicalFinding:
    return MechanicalFinding(
        code=code, statement_en=en, statement_ja=ja, severity=severity,
        basis=basis, subject=subject, owner=owner, provenance=provenance or [],
    )


def _from_near_misses(near: list[NearMissAssessment]) -> list[MechanicalFinding]:
    out: list[MechanicalFinding] = []
    for n in near:
        refs = list(n.provenance)
        if n.outcome is Correctness.CORRECT:
            continue
        if n.outcome is Correctness.NEAR_MISS:
            out.append(_finding(
                f"partial_{n.concept}",
                f"{n.label_en} recognised but not fully established — {n.shortfall_en}.",
                f"{n.label_en}は認識されましたが、内容が確定していません。",
                Severity.MAJOR, owner=n.owner, subject=n.concept, provenance=refs,
            ))
        elif n.outcome is Correctness.INCORRECT:
            out.append(_finding(
                f"absent_{n.concept}",
                f"{n.label_en} is indicated on the drawing but is not present in the "
                "reconstructed part.",
                f"{n.label_en}が図面に示されていますが、再構成部品にはありません。",
                Severity.CRITICAL, owner=n.owner, subject=n.concept, provenance=refs,
            ))
        else:  # UNSUPPORTED
            out.append(_finding(
                f"unsupported_{n.concept}",
                f"{n.label_en} appears in the reconstructed part with nothing on the "
                "drawing calling for it.",
                f"{n.label_en}が再構成部品にありますが、図面に該当する指示がありません。",
                Severity.MAJOR, owner=n.owner, subject=n.concept, provenance=refs,
            ))
    return out


def _from_dimensions(ctx: ReviewContext) -> list[MechanicalFinding]:
    ungrounded = [d for d in ctx.elements_in("dimensions") if d.present_at_end and not d.evidenced]
    if not ungrounded:
        return []
    names = ", ".join(d.key.split(":", 1)[-1] for d in ungrounded[:6])
    owner = ungrounded[0].created_by
    return [_finding(
        "unsupported_dimensions_introduced",
        f"{len(ungrounded)} dimension(s) were introduced without a corresponding annotation "
        f"on the drawing ({names}). They are assumptions, not specifications.",
        f"図面の記載に対応しない寸法 {len(ungrounded)} 件が導入されました（{names}）。"
        "これらは仕様ではなく仮定です。",
        Severity.CRITICAL, owner=owner, subject=names,
        provenance=[TraceRef(kind=TraceRefKind.IR_ELEMENT, ref=d.key, stage=d.created_by,
                             ir_version=d.created_version,
                             detail_en=f"introduced at IR_v{d.created_version}")
                    for d in ungrounded[:6]],
    )]


def _from_constraints(ctx: ReviewContext, graph: PropagationGraph) -> list[MechanicalFinding]:
    node = graph.node(ConditionId.CONSTRAINT_INCOMPLETE)
    if node is None:
        return []
    return [_finding(
        "constraint_graph_incomplete",
        "The relationships between features are not fully established, so feature positions "
        "rest on assumed rather than stated geometry.",
        "フィーチャ間の関係が確定しておらず、位置は記載ではなく仮定に基づいています。",
        Severity.MAJOR, owner=StageId.RELATIONSHIP_CONSTRAINT,
        subject="constraint_graph",
        basis=node.basis, provenance=list(node.provenance),
    )]


def _from_geometry(
    ctx: ReviewContext, trust: TrustDashboard, skip_topology: bool = False
) -> list[MechanicalFinding]:
    """Promote the geometry and topology objections into findings.

    Codes are positional (``base_geometry_1``) rather than content-hashed:
    Python's string hash is salted per process, so hashing the statement would
    make two reviews of the same run differ. Determinism is a contract here.

    ``skip_topology`` avoids restating a structural disagreement that the rule
    validator already reports in full, with a consequence and a repair attached.
    """
    out: list[MechanicalFinding] = []
    for level, owner, subject, limit, ja in (
        (TrustLevel.GEOMETRY_INTEGRITY, StageId.BASE_FEATURE, "base geometry", 3,
         "基本形状に関する指摘があります。"),
        (TrustLevel.TOPOLOGY, StageId.FEATURE_RECOGNITION, "topology", 2,
         "位相に関する指摘があります。"),
    ):
        if skip_topology and level is TrustLevel.TOPOLOGY:
            continue
        metric = trust.metric(level)
        if metric is None or not metric.measured or metric.effective >= 0.85:
            continue
        severe = Severity.CRITICAL if metric.effective < 0.5 else Severity.MAJOR
        for index, note in enumerate(metric.contradicting[:limit], start=1):
            out.append(_finding(
                f"{subject.replace(' ', '_')}_{index}",
                note.statement_en,
                note.statement_ja or ja,
                severe, owner=owner, subject=subject,
                basis=note.basis, provenance=list(note.provenance),
            ))
    return out


def _from_missing_information(
    missing: list[MissingInformation], covered: set[str]
) -> list[MechanicalFinding]:
    """Absent specifications, minus anything the near-miss pass already reported.

    ``material`` is both a vocabulary concept and an expected specification, so
    without this the same absence is stated twice in two different registers —
    which reads as two problems.
    """
    out: list[MechanicalFinding] = []
    for m in missing:
        if m.key in covered:
            continue
        if m.severity is Severity.ADVISORY and not m.hinted_in_drawing:
            continue
        phrasing = (
            f"{m.label_en} appears on the drawing but did not reach the reconstructed part."
            if m.hinted_in_drawing else
            f"{m.label_en} is not available for this part."
        )
        out.append(_finding(
            f"missing_{m.key}",
            phrasing,
            f"{m.label_ja}が取得できていません。",
            m.severity,
            owner=StageId.MECHANICAL_UNDERSTANDING, subject=m.key,
            basis=Basis.VERIFIED if m.hinted_in_drawing else Basis.OBSERVED,
            provenance=list(m.provenance),
        ))
    return out


def _from_intent(ctx: ReviewContext, trust: TrustDashboard) -> list[MechanicalFinding]:
    """Was the manufacturing intent read, or reconstructed by assumption?"""
    assumptions = [
        (st.stage, a) for st in ctx.trace.stages for a in st.assumptions
        if a.impact in ("structural", "dimensional")
    ]
    if not assumptions:
        return []
    codes = ", ".join(sorted({a.code for _, a in assumptions})[:5])
    return [_finding(
        "intent_partially_inferred",
        "Manufacturing intent was partially inferred rather than read from the drawing "
        f"({codes}). Those decisions carry no source on the sheet.",
        f"製造意図の一部は図面からの読取ではなく推定です（{codes}）。",
        Severity.MAJOR,
        owner=assumptions[0][0], subject=codes, basis=Basis.OBSERVED,
        provenance=[TraceRef(kind=TraceRefKind.STAGE, ref=stage.value, stage=stage,
                             detail_en=f"{a.code}: {a.statement_en or a.basis}")
                    for stage, a in assumptions[:5]],
    )]


def _from_violations(violations: list[RuleViolation]) -> list[MechanicalFinding]:
    """Rules that describe a condition of the PART rather than of an element."""
    part_level = {"broken_topology", "conflicting_tolerance", "part_family_changed_without_evidence"}
    return [
        _finding(
            v.code, v.detail_en or v.title_en, v.title_ja,
            v.severity, owner=v.responsible_stage, subject=v.subject,
            basis=v.basis, provenance=list(v.provenance),
        )
        for v in violations if v.code in part_level
    ]


_SEVERITY_SORT = {
    Severity.INFO: 0, Severity.ADVISORY: 1, Severity.MAJOR: 2, Severity.CRITICAL: 3,
}


def diagnose(
    ctx: ReviewContext,
    near: list[NearMissAssessment],
    trust: TrustDashboard,
    graph: PropagationGraph,
    violations: list[RuleViolation],
    missing: list[MissingInformation],
) -> list[MechanicalFinding]:
    """The mechanical findings panel, most serious first."""
    covered = {n.concept for n in near if n.outcome is not Correctness.CORRECT}
    topology_reported = any(v.code == "broken_topology" for v in violations)
    collected: list[MechanicalFinding] = []
    collected += _from_near_misses(near)
    collected += _from_dimensions(ctx)
    collected += _from_constraints(ctx, graph)
    collected += _from_geometry(ctx, trust, skip_topology=topology_reported)
    collected += _from_missing_information(missing, covered)
    collected += _from_intent(ctx, trust)
    collected += _from_violations(violations)

    seen: set[str] = set()
    unique: list[MechanicalFinding] = []
    for f in collected:
        signature = f.statement_en.strip().lower()
        if signature in seen:
            continue
        seen.add(signature)
        unique.append(f)

    unique.sort(key=lambda f: (-_SEVERITY_SORT[f.severity], f.subject, f.code))
    if not unique:
        unique.append(_finding(
            "no_mechanical_concern",
            "No mechanical concern was identified: the reconstructed geometry, its features "
            "and its dimensions are each supported by the drawing.",
            "機械的な懸念は確認されませんでした。形状・フィーチャ・寸法はいずれも図面に裏付けられています。",
            Severity.INFO, basis=Basis.VERIFIED,
            provenance=[TraceRef(kind=TraceRefKind.RULE, ref="engineering_rules",
                                 detail_en="all deterministic checks evaluated clean")],
        ))
    return unique


def stage_label(stage: StageId | None) -> str:
    return STAGE_NAMES[stage][0] if stage else "—"
