"""Geometry-first engineering trust (§4, §6).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

One overall confidence answers nothing. *Which* part of the reconstruction can be
trusted, and *why not* — that is what a design reviewer needs. So trust is split
into eight levels arranged as a dependency graph, and the ordering is not
cosmetic:

    Drawing Interpretation
        └─ Geometry Integrity
             └─ Topology
                  ├─ Feature Trust
                  │    ├─ Dimension Trust
                  │    └─ Constraint Trust
                  └─ …
                       └─ Manufacturability
                            └─ Assembly Readiness

**A level can never claim more trust than the levels that support it.** A dimension
measured on geometry that is already inconsistent is not a trustworthy dimension,
however clean the OCR was. That is enforced here as a hard clamp over the support
graph, and the level that did the clamping is reported as ``capped_by`` — because
"39%" is useless and "39%, capped by Geometry Integrity" is a work order.

Two honesty rules, both carried over from :mod:`factory_kernel.capability`:

* **Unobservable is not failure.** A level nothing in the run could measure is
  marked ``measured=False``, is excluded from the overall score, and — critically —
  does **not** clamp anything downstream. Scoring a blind spot as zero would
  cascade a missing instrument into a fake engineering verdict.
* **``local`` and ``effective`` are both reported.** Collapsing them would hide
  whether a low score is this level's own fault or an inherited one.

Nothing here reads or writes geometry, and nothing here can change readiness — the
trace is write-only and the reviewer is advisory (ADR-0007).
"""
from __future__ import annotations

from collections.abc import Iterable

from factory_kernel.concepts import CONCEPTS
from factory_kernel.trace import StageId, StageStatus

from .context import ReviewContext
from .model import (
    TRUST_LABELS,
    TRUST_ORDER,
    Assertion,
    Basis,
    Correctness,
    NearMissAssessment,
    TraceRef,
    TraceRefKind,
    TrustDashboard,
    TrustLevel,
    TrustMetric,
    trust_index,
)

#: Which levels structurally support which. Not "everything above" — a real
#: dependency graph, so a clamp always names a defensible engineering reason.
SUPPORTS: dict[TrustLevel, tuple[TrustLevel, ...]] = {
    TrustLevel.DRAWING_INTERPRETATION: (),
    TrustLevel.GEOMETRY_INTEGRITY: (TrustLevel.DRAWING_INTERPRETATION,),
    TrustLevel.TOPOLOGY: (TrustLevel.GEOMETRY_INTEGRITY,),
    TrustLevel.FEATURE_TRUST: (TrustLevel.TOPOLOGY,),
    TrustLevel.DIMENSION_TRUST: (TrustLevel.GEOMETRY_INTEGRITY, TrustLevel.FEATURE_TRUST),
    TrustLevel.CONSTRAINT_TRUST: (TrustLevel.TOPOLOGY, TrustLevel.FEATURE_TRUST),
    TrustLevel.MANUFACTURABILITY: (
        TrustLevel.FEATURE_TRUST, TrustLevel.DIMENSION_TRUST, TrustLevel.CONSTRAINT_TRUST,
    ),
    TrustLevel.ASSEMBLY_READINESS: (
        TrustLevel.MANUFACTURABILITY, TrustLevel.CONSTRAINT_TRUST,
    ),
}

#: Weights for the overall score. Manufacturing consequence, not equal shares:
#: a wrong dimension costs a scrapped part, an unlabelled surface finish costs an
#: email. Unmeasured levels drop out and the remainder is renormalised.
WEIGHTS: dict[TrustLevel, float] = {
    TrustLevel.DRAWING_INTERPRETATION: 1.0,
    TrustLevel.GEOMETRY_INTEGRITY: 2.0,
    TrustLevel.TOPOLOGY: 1.5,
    TrustLevel.FEATURE_TRUST: 2.0,
    TrustLevel.DIMENSION_TRUST: 2.5,
    TrustLevel.CONSTRAINT_TRUST: 1.5,
    TrustLevel.MANUFACTURABILITY: 2.5,
    TrustLevel.ASSEMBLY_READINESS: 1.0,
}

#: Below this an engineering level is treated as not holding.
GATE = 0.60


def _ref(kind: TraceRefKind, ref: str, *, stage: StageId | None = None,
         version: int | None = None, detail: str = "") -> TraceRef:
    return TraceRef(kind=kind, ref=ref, stage=stage, ir_version=version, detail_en=detail)


def _obs(text: str, refs: Iterable[TraceRef] = (), ja: str = "") -> Assertion:
    return Assertion(basis=Basis.OBSERVED, statement_en=text, statement_ja=ja,
                     provenance=list(refs))


def _ver(text: str, refs: Iterable[TraceRef] = (), ja: str = "") -> Assertion:
    return Assertion(basis=Basis.VERIFIED, statement_en=text, statement_ja=ja,
                     provenance=list(refs))


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, round(float(value), 4)))


class _Measure:
    """A level's own reading, before support clamping is applied."""

    __slots__ = ("local", "measured", "basis", "supporting", "contradicting", "impact")

    def __init__(self, local: float, *, measured: bool = True, basis: str = "",
                 supporting: list[Assertion] | None = None,
                 contradicting: list[Assertion] | None = None,
                 impact: str = "") -> None:
        self.local = _clamp(local)
        self.measured = measured
        self.basis = basis
        self.supporting = supporting or []
        self.contradicting = contradicting or []
        self.impact = impact


def _unmeasured(reason: str, impact: str = "") -> _Measure:
    return _Measure(0.0, measured=False, basis=f"not measurable — {reason}", impact=impact)


# ── level measurements ────────────────────────────────────────────────────────

def _drawing_interpretation(ctx: ReviewContext) -> _Measure:
    st = ctx.stage(StageId.DRAWING_UNDERSTANDING)
    if st is None:
        return _unmeasured(
            "Drawing Understanding did not report",
            "Nothing downstream can be attributed to source legibility.",
        )
    u = ctx.understanding(StageId.DRAWING_UNDERSTANDING)
    expected = int(u.get("pages_expected") or ctx.page_count or 1)
    read = int(u.get("pages_read") or 0)
    ratio = _clamp(read / expected) if expected else 0.0

    supporting: list[Assertion] = []
    contradicting: list[Assertion] = []
    ref = _ref(TraceRefKind.STAGE, StageId.DRAWING_UNDERSTANDING.value,
               stage=StageId.DRAWING_UNDERSTANDING)

    if read >= expected and expected:
        supporting.append(_obs(
            f"All {expected} sheet(s) of the source document were read.", [ref],
            f"図面 {expected} 枚をすべて読み取りました。"))
    elif expected:
        contradicting.append(_obs(
            f"{expected - read} of {expected} sheet(s) were never read; anything drawn on "
            "them is absent from the reconstruction by construction.", [ref],
            f"{expected} 枚中 {expected - read} 枚が未読です。"))

    chars = int(u.get("ocr_chars") or u.get("doc_chars") or 0)
    if chars > 0:
        supporting.append(_obs(
            f"{chars} characters of drawing annotation were recovered.", [ref]))
    else:
        contradicting.append(_obs(
            "No drawing annotation was recovered, so no dimension can be traced to a "
            "written value.", [ref]))

    score = ratio if chars > 0 else min(ratio, 0.25)
    if st.status in (StageStatus.FAIL, StageStatus.BLOCKED):
        score = min(score, 0.1)
        contradicting.append(_obs(
            f"Drawing Understanding terminated {st.status.value}.", [ref]))

    return _Measure(
        score,
        basis="pages read ÷ pages expected, floored when no annotation text was recovered",
        supporting=supporting, contradicting=contradicting,
        impact="Every downstream reading is bounded by what was legible on the sheet.",
    )


def _geometry_integrity(ctx: ReviewContext) -> _Measure:
    if ctx.final_ir is None:
        return _unmeasured(
            "no Engineering IR was committed",
            "No solid was reconstructed, so no geometry claim can be made.",
        )
    ir = ctx.final_ir
    supporting: list[Assertion] = []
    contradicting: list[Assertion] = []
    checks: list[float] = []

    entities = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
    outline = [e for e in entities if e.get("kind") in ("rect", "circle", "polygon")]
    ir_ref = _ref(TraceRefKind.IR_VERSION, "final")
    if outline:
        checks.append(1.0)
        supporting.append(_ver(
            f"A closed base profile is present ({outline[0].get('kind')}).", [ir_ref],
            "基本形状（閉じた輪郭）が存在します。"))
    else:
        checks.append(0.0)
        contradicting.append(_ver(
            "No closed base profile is present; the solid has no outline to build on.",
            [ir_ref], "閉じた基本形状がありません。"))

    ops = [o for o in (ir.get("ops") or []) if isinstance(o, dict)]
    solid = [o for o in ops if o.get("kind") in ("extrude", "revolve", "sheet_bend")]
    if solid:
        thickness = any(o.get("height") or o.get("angle") for o in solid)
        checks.append(1.0 if thickness else 0.5)
        (supporting if thickness else contradicting).append(_ver(
            f"Primary operation {solid[0].get('kind')} is present"
            + ("" if thickness else " but carries no magnitude."),
            [ir_ref]))
    else:
        checks.append(0.0)
        contradicting.append(_ver(
            "No primary solid operation is present; the profile was never given depth.",
            [ir_ref]))

    if ir.get("units"):
        checks.append(1.0)
        supporting.append(_obs(f"Units are established as {ir.get('units')}.", [ir_ref]))
    else:
        checks.append(0.0)
        contradicting.append(_ver(
            "Units were never established; every length in the model is a bare number.",
            [ir_ref]))

    degraded = {c for c in ctx.warning_codes() if c.startswith("degraded_")}
    if degraded:
        checks.append(0.25)
        contradicting.append(_obs(
            "The reconstruction fell back to a simplified shape rather than the one the "
            "drawing describes, so the outline is an approximation.",
            [_ref(TraceRefKind.FINDING, c, detail=f"recorded by the run as {c}")
             for c in sorted(degraded)],
            "図面の形状ではなく簡略形状に置き換えられており、外形は近似です。"))

    score = sum(checks) / len(checks) if checks else 0.0
    return _Measure(
        score,
        basis="base profile present · primary operation with magnitude · units established · "
              "no degraded-geometry acceptance",
        supporting=supporting, contradicting=contradicting,
        impact="Features, dimensions and constraints all attach to this geometry; if it is "
               "wrong, everything measured on it inherits the error.",
    )


def _topology(ctx: ReviewContext) -> _Measure:
    if ctx.final_ir is None:
        return _unmeasured("no Engineering IR was committed")
    ir = ctx.final_ir
    supporting: list[Assertion] = []
    contradicting: list[Assertion] = []

    entity_ids = {
        str(e.get("id")) for e in (ir.get("entities") or [])
        if isinstance(e, dict) and e.get("id")
    }
    feature_ids = {
        str(f.get("id")) for f in (ir.get("features") or [])
        if isinstance(f, dict) and f.get("id")
    }
    known = entity_ids | feature_ids

    dangling: list[str] = []
    for rel in ir.get("relationships") or []:
        if not isinstance(rel, dict):
            continue
        for member in rel.get("members") or rel.get("refs") or []:
            if isinstance(member, str) and member and member not in known:
                dangling.append(f"{rel.get('id') or rel.get('type') or 'relationship'}→{member}")

    parity = {
        c for c in ctx.warning_codes()
        if c in {"topology_mismatch", "feature_count_underfit", "qa_drawing_mismatch"}
    }

    score = 1.0
    if dangling:
        score -= min(0.5, 0.15 * len(dangling))
        contradicting.append(_ver(
            f"{len(dangling)} relationship reference(s) point at entities that are not in "
            f"the model: {', '.join(sorted(dangling)[:4])}.",
            [_ref(TraceRefKind.IR_ELEMENT, d) for d in sorted(dangling)[:4]]))
    else:
        supporting.append(_ver("Every relationship resolves to an element in the model."))

    if parity:
        score -= 0.3
        contradicting.append(_obs(
            "The reconstructed part and the drawing disagree on structure — the shape "
            "class or the feature count does not match what is drawn.",
            [_ref(TraceRefKind.FINDING, c, detail=f"recorded by the run as {c}")
             for c in sorted(parity)],
            "再構成部品と図面の構造が一致していません。"))
    else:
        supporting.append(_ver(
            "The reconstructed structure matches the drawing; no disagreement was recorded."))

    family = ctx.part_family
    if family and family != "unknown":
        supporting.append(_obs(f"Part family settled as {family}."))
    else:
        score -= 0.15
        contradicting.append(_obs(
            "The part family was never settled, so no family-specific structural check ran."))

    return _Measure(
        score,
        basis="relationship references resolve · no reported structural disagreement · "
              "part family settled",
        supporting=supporting, contradicting=contradicting,
        impact="Feature placement and constraint resolution both assume the topology holds.",
    )


def _feature_trust(ctx: ReviewContext, near: list[NearMissAssessment]) -> _Measure:
    feature_kinds = {k for k, c in CONCEPTS.items() if c.kind.value == "feature"}
    relevant = [n for n in near if n.concept in feature_kinds]
    if not relevant:
        if not ctx.has_dual_path:
            return _unmeasured(
                "no independent reading was available to say which features the drawing has",
                "Feature recall cannot be scored, so a missed feature would be invisible.",
            )
        return _Measure(
            1.0,
            basis="no machining feature was expected on this drawing",
            supporting=[_ver("The drawing communicates no machining features to recognise.")],
            impact="Nothing depends on feature recall for this part.",
        )

    completion = sum(n.completion for n in relevant) / len(relevant)
    supporting = [
        _ver(f"{n.label_en}: {n.reason_en}",
             [_ref(TraceRefKind.CONCEPT, n.concept, stage=n.owner)])
        for n in relevant if n.outcome is Correctness.CORRECT
    ]
    contradicting = [
        _ver(f"{n.label_en}: {n.reason_en}",
             [_ref(TraceRefKind.CONCEPT, n.concept, stage=n.owner)])
        for n in relevant if n.outcome is not Correctness.CORRECT
    ]
    return _Measure(
        completion,
        basis="mean completion over every machining feature the drawing communicates "
              "(a detected-but-incomplete feature scores partial, not full)",
        supporting=supporting, contradicting=contradicting,
        impact="Dimensions bind to features; an unrecognised feature cannot receive one.",
    )


def _dimension_trust(ctx: ReviewContext) -> _Measure:
    dims = ctx.elements_in("dimensions")
    if not dims:
        if ctx.final_ir is None:
            return _unmeasured("no Engineering IR was committed")
        return _unmeasured(
            "the model carries no dimensions to check",
            "Nothing can be manufactured from geometry with no stated sizes.",
        )

    live = [d for d in dims if d.present_at_end]
    if not live:
        return _unmeasured("every dimension was removed before the model was committed")

    grounded = [d for d in live if d.evidenced]
    ungrounded = [d for d in live if not d.evidenced]

    supporting = [_ver(
        f"{len(grounded)} of {len(live)} dimensions are backed by a value read off the drawing.",
        [_ref(TraceRefKind.IR_ELEMENT, d.key, stage=d.created_by) for d in grounded[:6]],
        f"寸法 {len(live)} 件中 {len(grounded)} 件が図面の記載値に基づいています。",
    )] if grounded else []

    contradicting: list[Assertion] = []
    if ungrounded:
        listing = ", ".join(d.key.split(":", 1)[-1] for d in ungrounded[:6])
        contradicting.append(_ver(
            f"{len(ungrounded)} dimension(s) were introduced with no supporting annotation "
            f"on the drawing: {listing}. These are not authoritative.",
            [_ref(TraceRefKind.IR_ELEMENT, d.key, stage=d.created_by,
                  detail=f"introduced by {d.created_by.value if d.created_by else 'unknown'}")
             for d in ungrounded[:6]],
            f"図面に裏付けのない寸法 {len(ungrounded)} 件が導入されました: {listing}。",
        ))

    return _Measure(
        len(grounded) / len(live),
        basis="dimensions traceable to a drawing annotation ÷ dimensions in the model "
              "(the drawing owns numbers)",
        supporting=supporting, contradicting=contradicting,
        impact="An unsupported dimension propagates into the solid and into quotation "
               "without ever having been read off the sheet.",
    )


def _constraint_trust(ctx: ReviewContext) -> _Measure:
    graph = ctx.constraint_graph
    workspace = ctx.cad_workspace
    if not graph and not workspace and not ctx.ran(StageId.RELATIONSHIP_CONSTRAINT):
        return _unmeasured(
            "no constraint graph was published by this run",
            "Whether the model's relationships are complete cannot be established.",
        )

    supporting: list[Assertion] = []
    contradicting: list[Assertion] = []
    ref = _ref(TraceRefKind.ARTIFACT, "constraint_graph",
               stage=StageId.RELATIONSHIP_CONSTRAINT)

    u = ctx.understanding(StageId.RELATIONSHIP_CONSTRAINT)
    resolved = int(u.get("constraints") or len(graph.get("constraints") or []) or 0)
    unresolved_items = u.get("unresolved") or graph.get("unresolved") or []
    unresolved = len(unresolved_items) if isinstance(unresolved_items, list) else int(unresolved_items or 0)
    total = resolved + unresolved

    if total:
        score = resolved / total
        if unresolved:
            contradicting.append(_ver(
                f"{unresolved} of {total} constraints were never resolved.", [ref]))
        else:
            supporting.append(_ver(f"All {total} constraints resolved.", [ref]))
    else:
        score = 0.5
        contradicting.append(_obs(
            "The constraint graph carries no constraints, so relationships between "
            "features are unstated.", [ref]))

    stage = ctx.stage(StageId.RELATIONSHIP_CONSTRAINT)
    if stage is not None and stage.confidence is not None:
        score = (score + stage.confidence) / 2
        supporting.append(_obs(
            f"Relationship & Constraint reported {stage.confidence:.2f} confidence "
            f"({stage.confidence_basis or 'basis unstated'}).",
            [ref]))

    return _Measure(
        score,
        basis="resolved ÷ total constraints, averaged with the constraint stage's own "
              "stated confidence",
        supporting=supporting, contradicting=contradicting,
        impact="Unresolved constraints leave the operation order and feature placement "
               "under-determined for CAD planning.",
    )


def _manufacturability(ctx: ReviewContext) -> _Measure:
    supporting: list[Assertion] = []
    contradicting: list[Assertion] = []
    vr = ctx.verify_report
    if not vr and ctx.final_ir is None:
        return _unmeasured("no model was produced to assess")

    score = 0.5
    ref = _ref(TraceRefKind.ARTIFACT, "verify_report", stage=StageId.MECHANICAL_REVIEW)
    if vr:
        ok = bool(vr.get("ok"))
        raw = vr.get("score")
        vscore = float(raw) if isinstance(raw, (int, float)) else (1.0 if ok else 0.0)
        score = vscore
        issues = vr.get("issues") or []
        if ok and not issues:
            supporting.append(_ver(
                "The deterministic geometry check passed with no open issues.", [ref],
                "決定的な形状検証に問題なく合格しました。"))
        else:
            codes = sorted({
                str(i.get("code") if isinstance(i, dict) else i) for i in issues
            })[:6]
            contradicting.append(_ver(
                "The deterministic geometry check reports: " + (", ".join(codes) or "not passing"),
                [ref], "形状検証に指摘があります。"))
    else:
        contradicting.append(_obs(
            "No deterministic geometry check result is recorded for this model.", [ref]))

    incomplete = ctx.incomplete
    if incomplete:
        penalty = min(0.4, 0.1 * len(incomplete))
        score -= penalty
        contradicting.append(_ver(
            "Feature(s) present but not machinable as stated: " + ", ".join(
                f"{k} (missing {', '.join(v)})" for k, v in sorted(incomplete.items())[:4]),
            [_ref(TraceRefKind.CONCEPT, k) for k in sorted(incomplete)[:4]]))

    readiness = (ctx.readiness or "").strip()
    if readiness:
        supporting.append(_obs(f"The job's own manufacturing readiness is {readiness}."))
        if readiness == "quote_ready":
            score = max(score, 0.7)
        elif readiness == "draft":
            score = min(score, 0.5)

    return _Measure(
        score,
        basis="the deterministic geometry check's own verdict, reduced for features that "
              "are present but not machinable as stated",
        supporting=supporting, contradicting=contradicting,
        impact="This is what a shop would be asked to cut.",
    )


#: What a fully specified part carries. Absence is not fatal on its own, but it
#: bounds what can be released without asking the customer.
_READINESS_ITEMS: tuple[tuple[str, str, float], ...] = (
    ("material", "material specification", 0.30),
    ("tolerance", "dimensional tolerance", 0.25),
    ("surface_finish", "surface finish", 0.15),
    ("heat_treatment", "heat treatment", 0.10),
    ("drawing_number", "drawing identification", 0.20),
)


def _assembly_readiness(ctx: ReviewContext) -> _Measure:
    if ctx.final_ir is None:
        return _unmeasured("no Engineering IR was committed")
    mfg = ctx.manufacturing
    meta = ctx.metadata
    supporting: list[Assertion] = []
    contradicting: list[Assertion] = []
    ref = _ref(TraceRefKind.IR_VERSION, "final")

    score = 0.0
    for key, label, weight in _READINESS_ITEMS:
        value = mfg.get(key) or meta.get(key)
        if value:
            score += weight
            supporting.append(_obs(f"{label.capitalize()} is stated ({value}).", [ref]))
        else:
            contradicting.append(_ver(
                f"No {label} reached the model; it must be confirmed with the customer "
                "before the part can be ordered.", [ref]))

    return _Measure(
        score,
        basis="weighted presence of the specifications a shop needs before cutting: "
              + ", ".join(label for _, label, _ in _READINESS_ITEMS),
        supporting=supporting, contradicting=contradicting,
        impact="Determines whether this can be released to a supplier or only quoted.",
    )


# ── composition ───────────────────────────────────────────────────────────────

def _measure_all(ctx: ReviewContext, near: list[NearMissAssessment]) -> dict[TrustLevel, _Measure]:
    return {
        TrustLevel.DRAWING_INTERPRETATION: _drawing_interpretation(ctx),
        TrustLevel.GEOMETRY_INTEGRITY: _geometry_integrity(ctx),
        TrustLevel.TOPOLOGY: _topology(ctx),
        TrustLevel.FEATURE_TRUST: _feature_trust(ctx, near),
        TrustLevel.DIMENSION_TRUST: _dimension_trust(ctx),
        TrustLevel.CONSTRAINT_TRUST: _constraint_trust(ctx),
        TrustLevel.MANUFACTURABILITY: _manufacturability(ctx),
        TrustLevel.ASSEMBLY_READINESS: _assembly_readiness(ctx),
    }


def _apply_supports(
    measures: dict[TrustLevel, _Measure],
    overrides: dict[TrustLevel, float] | None = None,
) -> list[TrustMetric]:
    """Clamp each level to its weakest support and record which one bound it.

    ``overrides`` replaces a level's LOCAL score before clamping — that is how a
    counterfactual asks "what if this had held?" without a second scoring model.
    """
    overrides = overrides or {}
    effective: dict[TrustLevel, float] = {}
    metrics: list[TrustMetric] = []

    for level in TRUST_ORDER:
        m = measures[level]
        local = _clamp(overrides.get(level, m.local))
        label_en, label_ja = TRUST_LABELS[level]

        capped_by: TrustLevel | None = None
        value = local
        if m.measured:
            for support in SUPPORTS[level]:
                sm = measures[support]
                if not sm.measured:
                    continue                      # a blind spot must not cascade as failure
                ceiling = effective.get(support, 1.0)
                if ceiling < value:
                    value = ceiling
                    capped_by = support
        else:
            value = 0.0

        effective[level] = _clamp(value)
        metrics.append(TrustMetric(
            level=level,
            label_en=label_en, label_ja=label_ja,
            local=local, effective=_clamp(value),
            capped_by=capped_by,
            basis_en=m.basis,
            supporting=m.supporting, contradicting=m.contradicting,
            downstream_impact_en=m.impact,
            measured=m.measured,
        ))
    return metrics


def _overall(metrics: list[TrustMetric]) -> float:
    scored = [m for m in metrics if m.measured]
    if not scored:
        return 0.0
    total = sum(WEIGHTS[m.level] for m in scored)
    return _clamp(sum(m.effective * WEIGHTS[m.level] for m in scored) / total)


def _narrative(metrics: list[TrustMetric], overall: float) -> tuple[str, str]:
    weak = [m for m in metrics if m.measured and m.effective < GATE]
    if not weak:
        return (
            f"Every engineering level holds at or above {GATE:.0%}; overall engineering "
            f"trust is {overall:.0%}.",
            f"すべての技術レベルが {GATE:.0%} 以上を維持しており、総合技術信頼度は {overall:.0%} です。",
        )
    first = min(weak, key=lambda m: trust_index(m.level))
    capped = [m for m in metrics if m.capped_by is not None]
    tail = ""
    if capped:
        names = ", ".join(m.label_en for m in capped[:3])
        tail = f" {names} could not be rated above the level supporting them."
    return (
        f"Trust first falls below {GATE:.0%} at {first.label_en} ({first.effective:.0%}).{tail} "
        f"Overall engineering trust is {overall:.0%}.",
        f"{first.label_ja}（{first.effective:.0%}）で信頼度が {GATE:.0%} を下回ります。"
        f"総合技術信頼度は {overall:.0%} です。",
    )


def build_trust(ctx: ReviewContext, near: list[NearMissAssessment]) -> TrustDashboard:
    """The geometry-first trust dashboard for one completed run."""
    measures = _measure_all(ctx, near)
    metrics = _apply_supports(measures)
    overall = _overall(metrics)
    weak = [m for m in metrics if m.measured and m.effective < GATE]
    narrative_en, narrative_ja = _narrative(metrics, overall)
    return TrustDashboard(
        metrics=metrics,
        overall=overall,
        weakest_level=min(weak, key=lambda m: trust_index(m.level)).level if weak else None,
        narrative_en=narrative_en,
        narrative_ja=narrative_ja,
    )


def recompute_with(
    ctx: ReviewContext,
    near: list[NearMissAssessment],
    overrides: dict[TrustLevel, float],
) -> TrustDashboard:
    """Re-score the ladder with some levels' LOCAL readings replaced.

    The counterfactual engine (§10) and the recovery ranker (§11) both need "what
    would the numbers be if this had held?". Because the ladder is a pure
    function, that question has a real answer rather than an estimate — and both
    callers get the SAME answer, so a recommendation can never promise a gain the
    counterfactual does not show.
    """
    measures = _measure_all(ctx, near)
    metrics = _apply_supports(measures, overrides)
    overall = _overall(metrics)
    weak = [m for m in metrics if m.measured and m.effective < GATE]
    return TrustDashboard(
        metrics=metrics,
        overall=overall,
        weakest_level=min(weak, key=lambda m: trust_index(m.level)).level if weak else None,
    )
