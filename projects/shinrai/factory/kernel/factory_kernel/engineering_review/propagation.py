"""Failure propagation (§3), earliest root cause (§2) and counterfactuals (§10).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

A propagation graph over *stages* would only re-tell the pipeline. This one is
over **engineering conditions**, so it tells the failure story instead:

    Missing annotation  →  Unsupported dimension  →  Constraint instability
                        →  Unstable CAD plan      →  Manufacturing risk

Three properties make it a diagnosis rather than a diagram:

1. **Every edge states its mechanism.** An arrow with no stated reason is a
   correlation drawn as causation, which is the exact failure this subsystem
   replaces. Mechanisms are declared in :data:`MECHANISMS` and reviewed as code.
2. **The graph is acyclic by construction.** Conditions carry a rank, and an edge
   may only run from lower rank to higher. A cycle would make "earliest cause"
   meaningless, so the structure forbids one rather than detecting it later.
3. **Only observed conditions are instantiated.** A condition fires when the
   record supports it, with a confidence derived from that record. Nothing is
   drawn to complete a pretty chain.

The **earliest root cause** is then the source node of that graph — the first
condition nothing upstream explains — attributed to the stage that owns it in
*execution* order, not presentation order. The ADR-0007 deterministic reviewer's
own conclusion is carried alongside, and a disagreement between the two is
reported rather than resolved: they answer slightly different questions, and
knowing they differ is information.
"""
from __future__ import annotations

from factory_kernel.stage_graph import execution_order
from factory_kernel.trace import STAGE_NAMES, FaultClass, StageId, StageStatus, stage_index

from .context import ReviewContext
from .model import (
    Basis,
    ConditionId,
    Correctness,
    Counterfactual,
    NearMissAssessment,
    PropagationEdge,
    PropagationGraph,
    PropagationNode,
    RootCause,
    RuleViolation,
    Severity,
    TraceRef,
    TraceRefKind,
    TrustDashboard,
    TrustDelta,
    TrustLevel,
    TRUST_LABELS,
)
from .risk import risk_band
from .trust import recompute_with

#: Rank enforces acyclicity: an edge may only run from a lower rank to a higher one.
CONDITION_RANK: dict[ConditionId, int] = {
    ConditionId.INFRASTRUCTURE_OUTAGE: 0,
    ConditionId.SOURCE_UNREADABLE: 1,
    ConditionId.EVIDENCE_GAP: 2,
    ConditionId.GEOMETRY_UNRESOLVED: 3,
    ConditionId.TOPOLOGY_UNVERIFIED: 4,
    ConditionId.FEATURE_ABSENT: 5,
    ConditionId.FEATURE_INCOMPLETE: 5,
    ConditionId.UNSUPPORTED_DIMENSION: 6,
    ConditionId.CONSTRAINT_INCOMPLETE: 7,
    ConditionId.PLAN_UNSTABLE: 8,
    ConditionId.GEOMETRY_UNVERIFIED: 9,
    ConditionId.MANUFACTURING_RISK: 10,
}

CONDITION_LABELS: dict[ConditionId, tuple[str, str]] = {
    ConditionId.INFRASTRUCTURE_OUTAGE: ("Service outage", "サービス障害"),
    ConditionId.SOURCE_UNREADABLE: ("Drawing not fully read", "図面未読取"),
    ConditionId.EVIDENCE_GAP: ("Missing annotation evidence", "記載根拠の欠落"),
    ConditionId.GEOMETRY_UNRESOLVED: ("Base geometry unresolved", "基本形状未確定"),
    ConditionId.TOPOLOGY_UNVERIFIED: ("Topology unverified", "位相未検証"),
    ConditionId.FEATURE_ABSENT: ("Feature not recovered", "フィーチャ欠落"),
    ConditionId.FEATURE_INCOMPLETE: ("Feature incompletely specified", "フィーチャ仕様不足"),
    ConditionId.UNSUPPORTED_DIMENSION: ("Unsupported dimension", "根拠のない寸法"),
    ConditionId.CONSTRAINT_INCOMPLETE: ("Constraint graph incomplete", "拘束グラフ不完全"),
    ConditionId.PLAN_UNSTABLE: ("CAD plan unstable", "CAD計画が不安定"),
    ConditionId.GEOMETRY_UNVERIFIED: ("Geometry not verified", "形状未検証"),
    ConditionId.MANUFACTURING_RISK: ("Manufacturing risk", "製造リスク"),
}

#: Which stage owns each condition — the same ownership discipline ADR-0008 uses
#: for concepts, so blame never lands on whoever happened to publish next.
CONDITION_OWNER: dict[ConditionId, StageId | None] = {
    ConditionId.INFRASTRUCTURE_OUTAGE: None,
    ConditionId.SOURCE_UNREADABLE: StageId.DRAWING_UNDERSTANDING,
    ConditionId.EVIDENCE_GAP: StageId.DRAWING_UNDERSTANDING,
    ConditionId.GEOMETRY_UNRESOLVED: StageId.BASE_FEATURE,
    ConditionId.TOPOLOGY_UNVERIFIED: StageId.FEATURE_RECOGNITION,
    ConditionId.FEATURE_ABSENT: StageId.FEATURE_RECOGNITION,
    ConditionId.FEATURE_INCOMPLETE: StageId.FEATURE_RECOGNITION,
    ConditionId.UNSUPPORTED_DIMENSION: StageId.DIMENSION_ASSIGNMENT,
    ConditionId.CONSTRAINT_INCOMPLETE: StageId.RELATIONSHIP_CONSTRAINT,
    ConditionId.PLAN_UNSTABLE: StageId.CAD_PLANNING,
    ConditionId.GEOMETRY_UNVERIFIED: StageId.MECHANICAL_REVIEW,
    ConditionId.MANUFACTURING_RISK: None,
}

#: Which trust levels a condition depresses — the bridge to §10 counterfactuals.
CONDITION_AFFECTS: dict[ConditionId, tuple[TrustLevel, ...]] = {
    ConditionId.INFRASTRUCTURE_OUTAGE: (TrustLevel.DRAWING_INTERPRETATION,),
    ConditionId.SOURCE_UNREADABLE: (TrustLevel.DRAWING_INTERPRETATION,),
    ConditionId.EVIDENCE_GAP: (TrustLevel.DIMENSION_TRUST, TrustLevel.FEATURE_TRUST),
    ConditionId.GEOMETRY_UNRESOLVED: (TrustLevel.GEOMETRY_INTEGRITY,),
    ConditionId.TOPOLOGY_UNVERIFIED: (TrustLevel.TOPOLOGY,),
    ConditionId.FEATURE_ABSENT: (TrustLevel.FEATURE_TRUST,),
    ConditionId.FEATURE_INCOMPLETE: (TrustLevel.FEATURE_TRUST,),
    ConditionId.UNSUPPORTED_DIMENSION: (TrustLevel.DIMENSION_TRUST,),
    ConditionId.CONSTRAINT_INCOMPLETE: (TrustLevel.CONSTRAINT_TRUST,),
    ConditionId.PLAN_UNSTABLE: (TrustLevel.MANUFACTURABILITY,),
    ConditionId.GEOMETRY_UNVERIFIED: (TrustLevel.MANUFACTURABILITY,),
    ConditionId.MANUFACTURING_RISK: (),
}

#: (source, target) → (mechanism_en, mechanism_ja, prior). The prior is how
#: reliably this mechanism transmits: reading failure ALWAYS starves what follows
#: (1.0); an incomplete constraint graph usually but not always destabilises the
#: plan (0.8).
MECHANISMS: dict[tuple[ConditionId, ConditionId], tuple[str, str, float]] = {
    (ConditionId.INFRASTRUCTURE_OUTAGE, ConditionId.SOURCE_UNREADABLE): (
        "The service responsible for reading the sheet was unavailable, so the drawing "
        "was never presented to the pipeline.",
        "読取サービスが停止していたため、図面が処理系に渡りませんでした。", 1.0),
    (ConditionId.SOURCE_UNREADABLE, ConditionId.EVIDENCE_GAP): (
        "Pages that were never read contribute no annotations, so no value from them can "
        "support any dimension.",
        "未読ページからは記載が得られず、寸法の根拠になりません。", 1.0),
    (ConditionId.SOURCE_UNREADABLE, ConditionId.GEOMETRY_UNRESOLVED): (
        "The view carrying the outline was not read, so the base profile had to be inferred "
        "rather than measured.",
        "外形を示すビューが未読のため、基本形状を推定するほかありませんでした。", 0.7),
    (ConditionId.EVIDENCE_GAP, ConditionId.UNSUPPORTED_DIMENSION): (
        "With no annotation to read, sizes were assigned from defaults or proportion rather "
        "than from the drawing.",
        "記載がないため、寸法は既定値や比率から与えられました。", 0.9),
    (ConditionId.EVIDENCE_GAP, ConditionId.FEATURE_ABSENT): (
        "A feature callout that was never read cannot be recognised as a feature.",
        "未読の指示は、フィーチャとして認識できません。", 0.85),
    (ConditionId.EVIDENCE_GAP, ConditionId.FEATURE_INCOMPLETE): (
        "The feature was seen but the annotation giving its size or depth was not, so it "
        "entered the model under-specified.",
        "フィーチャは認識されましたが、寸法・深さの記載が読めず仕様が不足しました。", 0.85),
    (ConditionId.GEOMETRY_UNRESOLVED, ConditionId.TOPOLOGY_UNVERIFIED): (
        "Without a settled base profile there is no reference body against which the "
        "structure can be checked.",
        "基本形状が未確定では、構造を照合する基準がありません。", 0.9),
    (ConditionId.TOPOLOGY_UNVERIFIED, ConditionId.FEATURE_ABSENT): (
        "Features are located relative to the body; where the body class is wrong, features "
        "belonging to the true shape are not looked for.",
        "本体形状の種別が誤ると、本来のフィーチャが探索されません。", 0.75),
    (ConditionId.FEATURE_ABSENT, ConditionId.CONSTRAINT_INCOMPLETE): (
        "A relationship cannot be established between features that were never recovered.",
        "認識されなかったフィーチャ同士には関係を定義できません。", 0.9),
    (ConditionId.FEATURE_INCOMPLETE, ConditionId.CONSTRAINT_INCOMPLETE): (
        "A pattern cannot be closed while its members are missing required properties.",
        "必要な属性が欠けたままではパターンを確定できません。", 0.8),
    (ConditionId.UNSUPPORTED_DIMENSION, ConditionId.CONSTRAINT_INCOMPLETE): (
        "Constraints are solved against dimensions; where a dimension is an assumption, the "
        "relationship it would fix is not evidence-backed either.",
        "拘束は寸法に基づいて解かれるため、仮定の寸法では関係も根拠を持ちません。", 0.8),
    (ConditionId.CONSTRAINT_INCOMPLETE, ConditionId.PLAN_UNSTABLE): (
        "Operation order and feature placement are derived from the constraint graph; an "
        "incomplete graph leaves them under-determined.",
        "拘束グラフが不完全だと、操作順と配置が確定しません。", 0.8),
    (ConditionId.FEATURE_ABSENT, ConditionId.PLAN_UNSTABLE): (
        "The plan is built over the recovered feature set, so a missing feature is simply "
        "never scheduled to be cut.",
        "認識されたフィーチャのみが計画されるため、欠落分は加工されません。", 0.85),
    (ConditionId.PLAN_UNSTABLE, ConditionId.GEOMETRY_UNVERIFIED): (
        "An under-determined plan produces geometry the deterministic check cannot reconcile "
        "with the drawing.",
        "不確定な計画から生成された形状は、検証で図面と整合しません。", 0.8),
    (ConditionId.UNSUPPORTED_DIMENSION, ConditionId.GEOMETRY_UNVERIFIED): (
        "Geometry built on assumed sizes is internally consistent but cannot be verified "
        "against the sheet.",
        "仮定寸法による形状は内部整合していても図面照合ができません。", 0.75),
    (ConditionId.GEOMETRY_UNVERIFIED, ConditionId.MANUFACTURING_RISK): (
        "Unverified geometry may be cut to the wrong shape with nothing in the record "
        "showing why.",
        "未検証の形状は、原因不明のまま誤形状で加工される恐れがあります。", 1.0),
    (ConditionId.UNSUPPORTED_DIMENSION, ConditionId.MANUFACTURING_RISK): (
        "An assumed size becomes a manufactured size once the model is released.",
        "仮定寸法は、出図された時点で製造寸法になります。", 1.0),
    (ConditionId.FEATURE_ABSENT, ConditionId.MANUFACTURING_RISK): (
        "A feature absent from the model is absent from the part.",
        "モデルにないフィーチャは、部品にも存在しません。", 1.0),
    (ConditionId.FEATURE_INCOMPLETE, ConditionId.MANUFACTURING_RISK): (
        "An under-specified feature cannot be machined as stated and will be queried or "
        "guessed at the shop.",
        "仕様不足のフィーチャは、そのままでは加工できず現場での問い合わせや推測を招きます。", 0.9),
    (ConditionId.CONSTRAINT_INCOMPLETE, ConditionId.MANUFACTURING_RISK): (
        "Positions that no relationship fixes may drift from the drawing intent.",
        "拘束されない位置は、図面意図からずれる可能性があります。", 0.8),
    (ConditionId.TOPOLOGY_UNVERIFIED, ConditionId.MANUFACTURING_RISK): (
        "If the shape class is wrong, every size on the model describes a different part.",
        "形状種別が誤っていれば、すべての寸法が別部品を表します。", 0.9),
}

# Structural guarantee: every declared mechanism runs forward in rank, so the
# graph is acyclic by construction rather than by inspection.
for _src, _dst in MECHANISMS:
    assert CONDITION_RANK[_src] < CONDITION_RANK[_dst], (
        f"mechanism {_src.value}→{_dst.value} runs backwards in rank and would create a cycle"
    )


class _Fired:
    __slots__ = ("confidence", "severity", "detail", "basis", "provenance")

    def __init__(self, confidence: float, severity: Severity, detail: str,
                 basis: Basis = Basis.VERIFIED,
                 provenance: list[TraceRef] | None = None) -> None:
        self.confidence = max(0.0, min(1.0, round(confidence, 4)))
        self.severity = severity
        self.detail = detail
        self.basis = basis
        self.provenance = provenance or []


# ── detectors ─────────────────────────────────────────────────────────────────

def _detect(ctx: ReviewContext, near: list[NearMissAssessment]) -> dict[ConditionId, _Fired]:
    fired: dict[ConditionId, _Fired] = {}

    # infrastructure outage
    infra = [
        f for f in (ctx.report.findings if ctx.report else [])
        if f.fault_class is FaultClass.INFRASTRUCTURE
    ]
    if infra:
        codes = sorted({f.code for f in infra})
        fired[ConditionId.INFRASTRUCTURE_OUTAGE] = _Fired(
            1.0, Severity.CRITICAL,
            "A dependency this run needed was unavailable: " + ", ".join(codes) + ".",
            Basis.OBSERVED,
            [TraceRef(kind=TraceRefKind.FINDING, ref=f.code, stage=f.stage) for f in infra[:4]],
        )

    # Source unreadable. Only assessable when a reading stage actually ran: a job
    # created directly from an IR has no sheet to read, and reporting "0 of 1
    # pages read" for it would fabricate a failure out of an absent stage — the
    # same unobservable-is-not-failure rule the trust ladder enforces.
    u = ctx.understanding(StageId.DRAWING_UNDERSTANDING)
    expected = int(u.get("pages_expected") or ctx.page_count or 1)
    read = int(u.get("pages_read") or 0)
    if ctx.ran(StageId.DRAWING_UNDERSTANDING) and expected and read < expected:
        fired[ConditionId.SOURCE_UNREADABLE] = _Fired(
            1.0 - (read / expected), Severity.CRITICAL if read == 0 else Severity.MAJOR,
            f"{expected - read} of {expected} sheet(s) were never read.",
            Basis.OBSERVED,
            [TraceRef(kind=TraceRefKind.STAGE, ref=StageId.DRAWING_UNDERSTANDING.value,
                      stage=StageId.DRAWING_UNDERSTANDING,
                      detail_en=f"pages_read={read} pages_expected={expected}")],
        )

    # Evidence gap — the ANNOTATIONS were not obtained. This is deliberately narrow:
    # it fires only when the drawing text is genuinely missing or a sheet went
    # unread. An item that lacks a citation while the annotation IS in the text is
    # a citation failure by whoever created the item, not a reading failure, and
    # attributing it here would blame the reading stage for work it did correctly —
    # exactly the misattribution ADR-0007's infrastructure/cascade split exists to
    # prevent, one level down.
    ungrounded = [d for d in ctx.elements_in("dimensions") if d.present_at_end and not d.evidenced]
    absent = [n for n in near if n.outcome is Correctness.INCORRECT]
    if not (ctx.ocr_text or "").strip():
        fired[ConditionId.EVIDENCE_GAP] = _Fired(
            1.0, Severity.CRITICAL,
            "No drawing annotation was recovered at all, so nothing in the reconstruction "
            "can cite the sheet.",
            Basis.OBSERVED,
            [TraceRef(kind=TraceRefKind.STAGE, ref=StageId.DRAWING_UNDERSTANDING.value,
                      stage=StageId.DRAWING_UNDERSTANDING)],
        )
    elif ConditionId.SOURCE_UNREADABLE in fired:
        fired[ConditionId.EVIDENCE_GAP] = _Fired(
            fired[ConditionId.SOURCE_UNREADABLE].confidence, Severity.MAJOR,
            "Annotations carried by the unread sheets never entered the reconstruction.",
            Basis.VERIFIED,
            [TraceRef(kind=TraceRefKind.STAGE, ref=StageId.DRAWING_UNDERSTANDING.value,
                      stage=StageId.DRAWING_UNDERSTANDING)],
        )

    # base geometry unresolved
    geometry_ok = bool(ctx.final_ir) and bool(
        [e for e in (ctx.final_ir or {}).get("entities") or []
         if isinstance(e, dict) and e.get("kind") in ("rect", "circle", "polygon")]
    )
    if not geometry_ok:
        fired[ConditionId.GEOMETRY_UNRESOLVED] = _Fired(
            1.0, Severity.CRITICAL,
            "No closed base profile reached the model.",
            Basis.VERIFIED,
            [TraceRef(kind=TraceRefKind.STAGE, ref=StageId.BASE_FEATURE.value,
                      stage=StageId.BASE_FEATURE)],
        )

    # topology unverified
    parity = ctx.warning_codes() & {
        "topology_mismatch", "feature_count_underfit", "qa_drawing_mismatch",
        "degraded_flat_plate", "degraded_disk", "degraded_shaft",
    }
    if parity:
        fired[ConditionId.TOPOLOGY_UNVERIFIED] = _Fired(
            0.9, Severity.MAJOR,
            "The reconstructed shape class or feature count does not match what the drawing "
            "shows.",
            Basis.OBSERVED,
            [TraceRef(kind=TraceRefKind.FINDING, ref=c,
                      detail_en=f"recorded by the run as {c}") for c in sorted(parity)],
        )

    # features
    if absent:
        structural = [n for n in absent if n.completion == 0.0]
        fired[ConditionId.FEATURE_ABSENT] = _Fired(
            min(1.0, 0.5 + 0.15 * len(structural)),
            Severity.CRITICAL if structural else Severity.MAJOR,
            "Not recovered: " + ", ".join(n.label_en for n in absent[:5]) + ".",
            Basis.VERIFIED,
            [TraceRef(kind=TraceRefKind.CONCEPT, ref=n.concept, stage=n.owner) for n in absent[:5]],
        )
    partial = [n for n in near if n.outcome is Correctness.NEAR_MISS]
    if partial:
        fired[ConditionId.FEATURE_INCOMPLETE] = _Fired(
            min(1.0, 0.4 + 0.15 * len(partial)), Severity.MAJOR,
            "Partially recovered: "
            + ", ".join(f"{n.label_en} ({n.shortfall_en})" for n in partial[:4]) + ".",
            Basis.VERIFIED,
            [TraceRef(kind=TraceRefKind.CONCEPT, ref=n.concept, stage=n.owner) for n in partial[:4]],
        )

    if ungrounded:
        fired[ConditionId.UNSUPPORTED_DIMENSION] = _Fired(
            1.0, Severity.CRITICAL,
            f"{len(ungrounded)} dimension(s) carry no supporting annotation: "
            + ", ".join(d.key.split(":", 1)[-1] for d in ungrounded[:5]) + ".",
            Basis.VERIFIED,
            [TraceRef(kind=TraceRefKind.IR_ELEMENT, ref=d.key, stage=d.created_by,
                      ir_version=d.created_version) for d in ungrounded[:5]],
        )

    # constraints
    cg_u = ctx.understanding(StageId.RELATIONSHIP_CONSTRAINT)
    unresolved = cg_u.get("unresolved") or ctx.constraint_graph.get("unresolved") or []
    n_unresolved = len(unresolved) if isinstance(unresolved, list) else int(unresolved or 0)
    dangling_rel = [
        r for r in ctx.elements_in("relationships")
        if r.present_at_end and (r.item.get("members") or r.item.get("refs"))
    ]
    if n_unresolved or (ctx.ran(StageId.RELATIONSHIP_CONSTRAINT) and not dangling_rel
                        and "bolt_circle" in ctx.expected_concepts()):
        fired[ConditionId.CONSTRAINT_INCOMPLETE] = _Fired(
            min(1.0, 0.5 + 0.1 * n_unresolved), Severity.MAJOR,
            (f"{n_unresolved} constraint(s) were never resolved."
             if n_unresolved else
             "A pattern the drawing communicates has no relationship recorded for it."),
            Basis.VERIFIED,
            [TraceRef(kind=TraceRefKind.ARTIFACT, ref="constraint_graph",
                      stage=StageId.RELATIONSHIP_CONSTRAINT)],
        )

    # planning
    ws = ctx.cad_workspace
    next_action = str(ws.get("next_action") or ctx.understanding(StageId.CAD_PLANNING).get("next_action") or "")
    task_understood = ctx.understanding(StageId.CAD_PLANNING).get("task_understood")
    if (next_action and next_action not in ("proceed", "")) or task_understood is False:
        fired[ConditionId.PLAN_UNSTABLE] = _Fired(
            0.85, Severity.MAJOR,
            f"CAD planning did not settle (next action: {next_action or 'task not understood'}).",
            Basis.OBSERVED,
            [TraceRef(kind=TraceRefKind.STAGE, ref=StageId.CAD_PLANNING.value,
                      stage=StageId.CAD_PLANNING)],
        )

    # verification
    vr = ctx.verify_report
    if vr and not vr.get("ok"):
        issues = vr.get("issues") or []
        codes = sorted({str(i.get("code") if isinstance(i, dict) else i) for i in issues})[:5]
        fired[ConditionId.GEOMETRY_UNVERIFIED] = _Fired(
            1.0, Severity.CRITICAL,
            "The deterministic geometry check did not pass"
            + (f": {', '.join(codes)}." if codes else "."),
            Basis.OBSERVED,
            [TraceRef(kind=TraceRefKind.ARTIFACT, ref="verify_report",
                      stage=StageId.MECHANICAL_REVIEW)],
        )

    failed = [
        st for st in ctx.failed_stages()
        if st.status in (StageStatus.FAIL, StageStatus.BLOCKED)
    ]
    if failed and ConditionId.GEOMETRY_UNVERIFIED not in fired:
        first = min(failed, key=lambda st: stage_index(st.stage))
        fired[ConditionId.GEOMETRY_UNVERIFIED] = _Fired(
            0.9, Severity.CRITICAL,
            f"{STAGE_NAMES[first.stage][0]} terminated {first.status.value}, so the model "
            "was never fully verified.",
            Basis.OBSERVED,
            [TraceRef(kind=TraceRefKind.STAGE, ref=first.stage.value, stage=first.stage)],
        )

    return fired


def build_graph(ctx: ReviewContext, near: list[NearMissAssessment]) -> PropagationGraph:
    """Instantiate only the conditions the record supports, and connect them."""
    fired = _detect(ctx, near)
    if not fired:
        return PropagationGraph()

    # The terminal condition exists whenever anything upstream reaches it.
    incoming_to_risk = [
        src for (src, dst) in MECHANISMS
        if dst is ConditionId.MANUFACTURING_RISK and src in fired
    ]
    if incoming_to_risk:
        severity = max(
            (fired[s].severity for s in incoming_to_risk),
            key=lambda s: {"info": 0, "advisory": 1, "major": 2, "critical": 3}[s.value],
        )
        fired[ConditionId.MANUFACTURING_RISK] = _Fired(
            max(fired[s].confidence for s in incoming_to_risk), severity,
            "The reconstruction carries engineering risk that reaches the manufactured part.",
            Basis.INFERRED,
        )

    edges: list[PropagationEdge] = []
    for (src, dst), (mech_en, mech_ja, prior) in sorted(
        MECHANISMS.items(), key=lambda kv: (CONDITION_RANK[kv[0][0]], CONDITION_RANK[kv[0][1]])
    ):
        if src not in fired or dst not in fired:
            continue
        confidence = round(min(fired[src].confidence, fired[dst].confidence) * prior, 4)
        edges.append(PropagationEdge(
            source=src, target=dst,
            mechanism_en=mech_en, mechanism_ja=mech_ja,
            confidence=confidence,
            basis=Basis.INFERRED,
            evidence=list(fired[src].provenance[:2]) + list(fired[dst].provenance[:2]),
        ))

    has_incoming = {e.target for e in edges}
    has_outgoing = {e.source for e in edges}

    nodes: list[PropagationNode] = []
    for cid in sorted(fired, key=lambda c: (CONDITION_RANK[c], c.value)):
        f = fired[cid]
        label_en, label_ja = CONDITION_LABELS[cid]
        nodes.append(PropagationNode(
            id=cid, label_en=label_en, label_ja=label_ja,
            owner=CONDITION_OWNER[cid],
            severity=f.severity, confidence=f.confidence, basis=f.basis,
            detail_en=f.detail,
            provenance=f.provenance,
            is_source=cid not in has_incoming,
            is_terminal=cid not in has_outgoing,
        ))

    return PropagationGraph(
        nodes=nodes, edges=edges,
        primary_chain=_primary_chain(nodes, edges),
    )


def _primary_chain(
    nodes: list[PropagationNode], edges: list[PropagationEdge]
) -> list[ConditionId]:
    """The longest, highest-confidence source→terminal path.

    Well defined because the graph is acyclic: rank ordering makes a simple
    forward pass sufficient, with no cycle guard needed.
    """
    if not nodes:
        return []
    outgoing: dict[ConditionId, list[PropagationEdge]] = {}
    for e in edges:
        outgoing.setdefault(e.source, []).append(e)

    best: dict[ConditionId, tuple[int, float, list[ConditionId]]] = {}
    for node in sorted(nodes, key=lambda n: -CONDITION_RANK[n.id]):
        candidates = [
            (best[e.target][0] + 1, best[e.target][1] + e.confidence,
             [node.id] + best[e.target][2])
            for e in outgoing.get(node.id, ())
            if e.target in best
        ]
        best[node.id] = max(candidates, default=(0, 0.0, [node.id]))

    sources = [n for n in nodes if n.is_source] or nodes
    return max(
        (best[n.id] for n in sources),
        key=lambda entry: (entry[0], entry[1]),
    )[2]


# ── §2 earliest root cause ────────────────────────────────────────────────────

def _execution_rank(ctx: ReviewContext) -> dict[StageId, int]:
    """Stages in the order they actually ran, not the order they are shown.

    ``STAGE_ORDER`` is the narrative; the artifact graph is the truth, and on the
    deterministic lane the constraint graph really is built before the base
    feature. Attributing "earliest" by presentation order would name the wrong
    stage on exactly the runs where it matters.
    """
    ran = set(ctx.latest_stages)
    try:
        order = execution_order(ran)
    except Exception:  # noqa: BLE001 — a declared cycle must not void the review
        order = sorted(ran, key=stage_index)
    return {sid: i for i, sid in enumerate(order)}


def build_root_cause(
    ctx: ReviewContext, graph: PropagationGraph
) -> RootCause:
    """The first stage that INTRODUCED the problem."""
    report = ctx.report
    trace_stage = report.earliest_root_cause if report else None
    blocked = report.blocked_by_infrastructure if report else None

    outage = graph.node(ConditionId.INFRASTRUCTURE_OUTAGE)
    if outage is not None:
        return RootCause(
            stage=None,
            condition=ConditionId.INFRASTRUCTURE_OUTAGE,
            issue_en=outage.detail_en,
            issue_ja="依存サービスの障害により実行できませんでした。",
            evidence_en="Recorded by the run itself as a dependency failure.",
            impact_en=(
                "No stage can fairly be called the weak one: the pipeline was not given the "
                "input it needed. Restore the service and re-run before drawing any "
                "engineering conclusion."
            ),
            impact_ja=(
                "必要な入力が与えられておらず、技術的な根本原因は特定できません。"
                "サービス復旧後に再実行してください。"
            ),
            severity=Severity.CRITICAL,
            basis=Basis.OBSERVED,
            provenance=list(outage.provenance),
            trace_report_stage=trace_stage,
            agrees_with_trace_report=trace_stage is None,
            blocked_by_infrastructure=blocked,
        )

    sources = [
        n for n in graph.nodes
        if n.is_source and n.id is not ConditionId.MANUFACTURING_RISK
    ]
    if not sources:
        return RootCause(
            issue_en="No condition in the record explains a downstream engineering failure.",
            issue_ja="下流の技術的失敗を説明する条件は記録上ありません。",
            evidence_en="Every engineering rule and propagation check evaluated clean.",
            impact_en="Nothing to attribute.",
            severity=Severity.INFO,
            basis=Basis.VERIFIED,
            trace_report_stage=trace_stage,
            agrees_with_trace_report=trace_stage is None,
        )

    rank = _execution_rank(ctx)
    first = min(
        sources,
        key=lambda n: (
            rank.get(n.owner, len(rank)) if n.owner else -1,
            CONDITION_RANK[n.id],
            n.id.value,
        ),
    )
    stage = first.owner
    name_en = STAGE_NAMES[stage][0] if stage else "—"
    name_ja = STAGE_NAMES[stage][1] if stage else "—"

    downstream = [e for e in graph.edges if e.source is first.id]
    impact_en = (
        "Everything downstream of this point inherits it: "
        + "; ".join(e.mechanism_en for e in downstream[:2])
        if downstream else
        "This condition did not propagate further in the record."
    )

    return RootCause(
        stage=stage,
        stage_name_en=name_en,
        stage_name_ja=name_ja,
        condition=first.id,
        issue_en=first.detail_en,
        issue_ja=CONDITION_LABELS[first.id][1],
        evidence_en=(
            "; ".join(p.detail_en or p.ref for p in first.provenance[:3])
            or "derived from the stored execution record"
        ),
        impact_en=impact_en,
        impact_ja="この時点以降の判断はすべてこの条件を引き継いでいます。",
        severity=first.severity,
        basis=first.basis,
        provenance=list(first.provenance),
        trace_report_stage=trace_stage,
        agrees_with_trace_report=(trace_stage is None or trace_stage is stage),
        blocked_by_infrastructure=blocked,
    )


# ── §10 counterfactuals ───────────────────────────────────────────────────────

def build_counterfactuals(
    ctx: ReviewContext,
    near: list[NearMissAssessment],
    graph: PropagationGraph,
    trust: TrustDashboard,
    blocking_violations: list[RuleViolation] | None = None,
    blocking_missing: int = 0,
    limit: int = 4,
) -> list[Counterfactual]:
    """"What would have happened if this had held?" — computed, not guessed.

    The trust ladder is a pure function, so neutralising a condition and
    re-scoring gives a real number rather than an estimate. It remains an
    INFERENCE about a run that did not happen, and says so.

    Blocking rule violations are relaxed alongside the condition: a violation
    raised against the stage that owns the condition would not exist if that stage
    had succeeded. Holding them fixed was the difference between "risk drops from
    HIGH to LOW" and a counterfactual that could never change the risk band at
    all — which would make the whole section decorative.
    """
    if not graph.nodes:
        return []

    blocking = list(blocking_violations or ())
    baseline_risk = risk_band(
        trust, blocking_violations=len(blocking) + blocking_missing
    )
    candidates = [
        n for n in graph.nodes
        if CONDITION_AFFECTS.get(n.id) and n.id is not ConditionId.MANUFACTURING_RISK
    ]
    # Sources first: fixing a source is what actually removes a chain, and fixing
    # a consequence while its cause stands is the advice this section exists to
    # stop giving.
    candidates.sort(key=lambda n: (not n.is_source, CONDITION_RANK[n.id], n.id.value))

    out: list[Counterfactual] = []
    for node in candidates[:limit]:
        levels = CONDITION_AFFECTS[node.id]
        overrides = {level: 1.0 for level in levels}
        projected = recompute_with(ctx, near, overrides)

        deltas = [
            TrustDelta(
                level=m.level, label_en=m.label_en,
                before=trust.score(m.level), after=m.effective,
            )
            for m in projected.metrics
            if m.measured and abs(m.effective - trust.score(m.level)) >= 0.005
        ]
        chain = [node.label_en] + [
            graph.node(e.target).label_en          # type: ignore[union-attr]
            for e in graph.edges
            if e.source is node.id and graph.node(e.target) is not None
        ]
        # Violations owned by this stage would not have been raised had it succeeded.
        remaining = [v for v in blocking if v.responsible_stage is not node.owner]
        out.append(Counterfactual(
            condition=node.id,
            stage=node.owner,
            premise_en=(
                f"If {node.label_en.lower()} had not occurred"
                + (f" at {STAGE_NAMES[node.owner][0]}" if node.owner else "")
                + "…"
            ),
            premise_ja=f"{CONDITION_LABELS[node.id][1]}が発生していなかった場合…",
            chain_en=chain,
            trust_deltas=deltas,
            overall_before=trust.overall,
            overall_after=projected.overall,
            risk_before=baseline_risk,
            risk_after=risk_band(
                projected, blocking_violations=len(remaining) + blocking_missing
            ),
            basis=Basis.INFERRED,
        ))

    out.sort(key=lambda c: -c.overall_delta)
    return out


def level_label(level: TrustLevel) -> str:
    return TRUST_LABELS[level][0]
