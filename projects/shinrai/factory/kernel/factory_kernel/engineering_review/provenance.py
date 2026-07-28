"""Artifact provenance (§8) and pipeline observability review (§15).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

Two questions, one mechanism.

**§8 — where did this come from?** Every element in the reconstructed model is
traced from the stage that created it, through the stages that changed it, to the
stages that consumed it. That is what turns "dimension d_h looks wrong" into
"``d_h`` was introduced by Base Feature with no supporting annotation and was then
consumed by Dimension Assignment, CAD Planning and CAD Generation" — an
accusation with a paper trail rather than a hunch.

**§15 — could this stage have been measured at all?** A stage that mutates the
Engineering IR but publishes no artifact is invisible to attribution: when its
output is wrong, blame lands on whoever published next. Reporting that is not
pedantry — it is the reason a root cause can be confidently wrong, and it is a
defect in the *pipeline*, not in the drawing.

Both are derived from the declared contract (``STAGE_SPECS``) checked against what
the run actually recorded. Divergence between the two is itself the finding.
"""
from __future__ import annotations

from factory_kernel.stage_graph import STAGE_SPECS
from factory_kernel.trace import STAGE_NAMES, StageId, stage_index

from .context import ReviewContext
from .model import (
    ArtifactFlow,
    ElementProvenance,
    ObservabilityGap,
    ProvenanceRisk,
    TraceRef,
    TraceRefKind,
)

#: Artifacts supplied to the run rather than produced by it.
SEEDED = frozenset({"source_doc"})

#: Collections whose elements end up in the emitted solid. An unevidenced element
#: here is a manufacturing risk; elsewhere it is a documentation gap.
_GEOMETRY_BEARING = frozenset({"entities", "features", "dimensions", "ops"})


def build_element_provenance(ctx: ReviewContext) -> list[ElementProvenance]:
    """Producer → consumer for every Engineering IR element the run touched."""
    cad_ran = ctx.ran(StageId.CAD_GENERATION)
    out: list[ElementProvenance] = []

    for key, hist in sorted(ctx.elements.items()):
        consumers = ctx.ir_consumers_after(hist.created_version)
        if hist.created_by is not None:
            consumers = [c for c in consumers if c is not hist.created_by]
        survives = hist.present_at_end and cad_ran

        risk, reason = _element_risk(hist, survives)
        out.append(ElementProvenance(
            key=key,
            collection=hist.collection,
            element_type=hist.element_type,
            created_by=hist.created_by,
            created_at_version=hist.created_version,
            source=hist.source,
            evidenced=hist.evidenced,
            evidence=list(hist.evidence),
            modified_by=sorted(set(hist.modified_by), key=stage_index),
            consumers=consumers,
            removed_by=hist.removed_by,
            survives_to_cad=survives,
            risk=risk,
            risk_reason_en=reason,
        ))
    return out


def _element_risk(hist, survives: bool) -> tuple[ProvenanceRisk, str]:
    """How much the absence of evidence for this element actually costs."""
    if hist.removed_by is not None:
        return (
            ProvenanceRisk.LOW,
            f"Removed by {hist.removed_by.value} before the model was committed; it does "
            "not reach manufacturing.",
        )
    if hist.evidenced:
        return ProvenanceRisk.NONE, "Traceable to a value read off the drawing."
    if hist.collection == "dimensions":
        return (
            ProvenanceRisk.CRITICAL if survives else ProvenanceRisk.ELEVATED,
            "Introduced without a supporting annotation on the drawing. The drawing owns "
            "numbers, so this size is not authoritative"
            + (" and it reached the emitted model." if survives else "."),
        )
    if hist.collection in _GEOMETRY_BEARING:
        return (
            ProvenanceRisk.ELEVATED,
            "Proposed by the reconstruction rather than read from the drawing. Topology may "
            "legitimately be inferred, but this element was never confirmed against the sheet.",
        )
    return ProvenanceRisk.LOW, "Carried without direct drawing evidence; not geometry-bearing."


def build_artifact_flow(ctx: ReviewContext) -> list[ArtifactFlow]:
    """Declared vs actual producer/consumer sets for every inter-stage artifact.

    The declared contract lives in ``STAGE_SPECS``; the actual flow lives in what
    each stage recorded as its input and output refs. Where they disagree, the
    contract is a promise the run did not keep — and a rerun planned from that
    contract would be planning against fiction.
    """
    declared_producers: dict[str, list[StageId]] = {}
    declared_consumers: dict[str, list[StageId]] = {}
    for sid, spec in STAGE_SPECS.items():
        for key in spec.produces:
            declared_producers.setdefault(key, []).append(sid)
        for key in spec.requires:
            declared_consumers.setdefault(key, []).append(sid)

    actual_producers: dict[str, list[StageId]] = {}
    actual_consumers: dict[str, list[StageId]] = {}
    for st in ctx.trace.latest_per_stage():
        for key in st.output.refs:
            actual_producers.setdefault(key, []).append(st.stage)
        for key in st.input.refs:
            actual_consumers.setdefault(key, []).append(st.stage)

    ran = set(ctx.latest_stages)
    keys = sorted(
        set(declared_producers) | set(declared_consumers)
        | set(actual_producers) | set(actual_consumers)
    )

    out: list[ArtifactFlow] = []
    for key in keys:
        dp = sorted(set(declared_producers.get(key, ())), key=stage_index)
        dc = sorted(set(declared_consumers.get(key, ())), key=stage_index)
        ap = sorted(set(actual_producers.get(key, ())), key=stage_index)
        ac = sorted(set(actual_consumers.get(key, ())), key=stage_index)
        seeded = key in SEEDED
        out.append(ArtifactFlow(
            key=key,
            declared_producers=dp, actual_producers=ap,
            declared_consumers=dc, actual_consumers=ac,
            seeded=seeded,
            # Only judge a stage that actually ran: an artifact nobody was there to
            # publish is a skipped stage, not a broken contract.
            orphaned=bool(ap) and not ac and not seeded,
            unsourced=bool(ac) and not ap and not seeded,
            undeclared=bool(ap) and not dp,
        ))
    # Keep declared-but-never-run artifacts out of the "unsourced" alarm entirely.
    for flow in out:
        if flow.unsourced and not (set(flow.declared_producers) & ran):
            flow.unsourced = False
    return out


def build_observability(ctx: ReviewContext) -> list[ObservabilityGap]:
    """Stages whose contribution this run could not isolate.

    A stage is measurable when it either published an artifact or snapshotted the
    Engineering IR. A stage that did neither, yet changed the IR, is an
    attribution blind spot: its error will be charged to the next stage that
    published, which is exactly how a confident root cause becomes a wrong one.
    """
    out: list[ObservabilityGap] = []
    ir_publishers = {snap.stage for snap in ctx.snapshots}

    for sid in sorted(ctx.latest_stages, key=stage_index):
        st = ctx.latest_stages[sid]
        spec = STAGE_SPECS.get(sid)
        published = sorted(set(st.output.refs))
        declared = sorted(spec.produces) if spec else []
        mutated = st.ir_version_after is not None and st.ir_delta is not None and not st.ir_delta.is_empty
        snapshotted = sid in ir_publishers

        attributable = bool(published) or snapshotted
        if attributable and not (declared and not published):
            continue

        name_en = STAGE_NAMES[sid][0]
        if mutated and not published and not snapshotted:
            issue = (
                "This stage changed the Engineering IR but published nothing and left no "
                "snapshot, so its contribution cannot be separated from the next stage's."
            )
            recommendation = (
                f"Publish a normalized artifact for {name_en} "
                + (f"({', '.join(declared)}) " if declared else "")
                + "so its output can be measured and rerun independently."
            )
        elif declared and not published:
            issue = (
                f"{name_en} declares {', '.join(declared)} but recorded no published output, "
                "so a rerun planned from the declared contract would replay artifacts that "
                "were never captured."
            )
            recommendation = (
                "Record the declared artifacts on the stage's output refs, or correct the "
                "declaration in STAGE_SPECS so the graph matches the code."
            )
        elif not attributable:
            issue = (
                f"{name_en} published no artifact and no IR snapshot; nothing it did is "
                "independently observable."
            )
            recommendation = (
                f"Publish at least one artifact from {name_en} so it can be attributed."
            )
        else:
            continue

        out.append(ObservabilityGap(
            stage=sid,
            stage_name_en=name_en,
            mutated_ir=mutated,
            published_artifacts=published,
            declared_artifacts=declared,
            attribution_possible=attributable,
            issue_en=issue,
            recommendation_en=recommendation,
        ))
    return out


def provenance_refs(rows: list[ElementProvenance], limit: int = 6) -> list[TraceRef]:
    """The highest-risk element references, for citing in a finding."""
    ranked = sorted(
        rows,
        key=lambda r: (
            -{"critical": 3, "elevated": 2, "low": 1, "none": 0}[r.risk.value],
            r.key,
        ),
    )
    return [
        TraceRef(
            kind=TraceRefKind.IR_ELEMENT, ref=r.key, stage=r.created_by,
            ir_version=r.created_at_version, detail_en=r.risk_reason_en,
        )
        for r in ranked[:limit]
        if r.risk is not ProvenanceRisk.NONE
    ]
