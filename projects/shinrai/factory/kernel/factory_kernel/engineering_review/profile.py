"""Capability profile (§13) and engineering learning report (§16).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-review-orchestrator.md · ADR-0009.

§13 turns one run into a statement about what this system is and is not good at
*on this kind of drawing*. §16 turns that into a work item for the engineers
improving SHINRAI.

Two disciplines carried straight from :mod:`factory_kernel.capability`, because
breaking either would make the profile actively misleading:

* **Unmeasured is not weak.** A concept nothing in this run could observe goes on
  the ``unmeasured`` list — a labelling worklist — never on the weakness list. A
  grey cell painted red sends the roadmap somewhere it does not need to go.
* **Stage-local, not end-to-end.** If detection missed a chamfer and a later
  repair restored it, the *capability* statement is still "chamfer detection is
  weak here", because that is the thing that needs improving.

**Nothing here retrains anything.** This subsystem analyses completed executions;
the learning report is prose for a human engineer's backlog, not a gradient.
"""
from __future__ import annotations

from factory_kernel.capability import ExclusionReason, Outcome
from factory_kernel.concepts import CONCEPTS
from factory_kernel.trace import STAGE_NAMES, StageId

from .context import ReviewContext
from .model import (
    Basis,
    CapabilityNote,
    CapabilityProfile,
    Correctness,
    LearningOpportunity,
    NearMissAssessment,
    RootCause,
    TrustDashboard,
    TrustLevel,
)

#: Drawing modality, inferred from what the reading stage recorded. Used only to
#: label the capability profile — never to change how anything is scored.
_MODALITY_HINTS: tuple[tuple[str, str], ...] = (
    ("handwritten", "handwritten"),
    ("sketch", "hand-sketched"),
    ("photo", "photographed"),
    ("scan", "scanned"),
    ("order_form", "order form"),
)


def _drawing_type(ctx: ReviewContext) -> str:
    """A human label for what kind of drawing this was."""
    doc = str(
        ctx.understanding(StageId.DRAWING_UNDERSTANDING).get("document_type")
        or ctx.understanding(StageId.MECHANICAL_UNDERSTANDING).get("document_type")
        or ""
    ).lower()
    dispatch = str(ctx.metadata.get("dispatch") or "").lower()
    blob = f"{doc} {dispatch}"
    modality = next((label for token, label in _MODALITY_HINTS if token in blob), "")
    family = ctx.part_family
    family = "" if family in ("", "unknown") else family.replace("_", " ")
    parts = [p for p in (modality, family) if p]
    return " ".join(parts) if parts else "unclassified drawing"


def build_profile(
    ctx: ReviewContext,
    near: list[NearMissAssessment],
    trust: TrustDashboard,
) -> CapabilityProfile:
    """What this drawing proved about the system's capability."""
    strengths: list[CapabilityNote] = []
    weaknesses: list[CapabilityNote] = []

    for n in near:
        note = CapabilityNote(
            concept=n.concept, label_en=n.label_en, stage=n.owner,
            outcome=n.outcome, detail_en=n.reason_en,
        )
        if n.outcome is Correctness.CORRECT:
            strengths.append(note)
        else:
            weaknesses.append(note)

    # Levels that held are capability statements in their own right, and they are
    # the ones a reader otherwise never sees — a review that lists only failures
    # reads as an indictment rather than an assessment.
    for metric in trust.metrics:
        if not metric.measured:
            continue
        if metric.effective >= 0.90 and not metric.capped:
            strengths.append(CapabilityNote(
                concept=metric.level.value, label_en=metric.label_en,
                outcome=Correctness.CORRECT,
                detail_en=f"{metric.effective:.0%} — {metric.basis_en}",
            ))
        elif metric.effective < 0.60 and not metric.capped:
            # A capped level's weakness belongs to whatever capped it, not here.
            weaknesses.append(CapabilityNote(
                concept=metric.level.value, label_en=metric.label_en,
                outcome=Correctness.INCORRECT,
                detail_en=f"{metric.effective:.0%} — {metric.basis_en}",
            ))

    strengths.sort(key=lambda n: n.label_en)
    weaknesses.sort(key=lambda n: n.label_en)

    # Unmeasured means "this run could not tell". A concept the final model DID
    # answer for is measured, whatever the stage-local capability sample says — so
    # anything already rated is excluded here. Listing it in both places would put
    # the same concept on the labelling worklist and the weakness list at once,
    # which are contradictory instructions.
    rated = {n.concept for n in strengths} | {n.concept for n in weaknesses}
    unmeasured = {
        s.concept for s in (ctx.dual.samples if ctx.has_dual_path else [])
        if s.outcome is Outcome.EXCLUDED and s.reason is not ExclusionReason.NONE
    }
    unmeasured |= {m.level.value for m in trust.metrics if not m.measured}
    unmeasured -= rated

    drawing_type = _drawing_type(ctx)
    if weaknesses:
        summary = (
            f"On this {drawing_type}, {len(strengths)} engineering decision(s) were made "
            f"reliably and {len(weaknesses)} were not."
        )
    elif strengths:
        summary = (
            f"On this {drawing_type}, every engineering decision the record can measure was "
            "made reliably."
        )
    else:
        summary = (
            f"On this {drawing_type}, nothing in the record could be measured; treat this "
            "run as unassessed rather than as passing."
        )

    return CapabilityProfile(
        drawing_type=drawing_type,
        difficulty=ctx.difficulty,
        strengths=strengths,
        weaknesses=weaknesses,
        unmeasured=sorted(set(unmeasured)),
        summary_en=summary,
    )


#: Failure pattern → what to change. Keyed on the OWNING STAGE of the weakest
#: capability, because the improvement always belongs to a stage even when the
#: symptom does not.
_IMPROVEMENTS: dict[StageId, tuple[str, str]] = {
    StageId.DRAWING_UNDERSTANDING: (
        "Annotations on this drawing style were not fully recovered.",
        "Route this modality through the handwriting-capable reading path before feature "
        "recognition, so detection is given the annotation set rather than working around it.",
    ),
    StageId.MECHANICAL_UNDERSTANDING: (
        "The part was characterised before enough of the drawing had been read.",
        "Defer the part characterisation until the reading ledger reports full page coverage, "
        "so the estimate is not made from a partial sheet.",
    ),
    StageId.FEATURE_RECOGNITION: (
        "Features present on the drawing were not recovered as machining features.",
        "Extend the feature vocabulary for this part family and re-check detection against "
        "the annotation callouts already recovered.",
    ),
    StageId.DIMENSION_ASSIGNMENT: (
        "Sizes were assigned without a corresponding annotation on the sheet.",
        "Refuse to assign a dimension with no source annotation; raise an operator query "
        "instead, so an assumption is never presented as a specification.",
    ),
    StageId.RELATIONSHIP_CONSTRAINT: (
        "Relationships between features were left unresolved.",
        "Close hole patterns and symmetry relations from the recovered feature set before "
        "planning, so positions are constrained rather than assumed.",
    ),
    StageId.BASE_FEATURE: (
        "The base profile did not settle from the available evidence.",
        "Prefer the labelled outline dimensions over collapsed entity extents when "
        "establishing the base profile.",
    ),
    StageId.CAD_PLANNING: (
        "The construction plan did not settle.",
        "Surface the unresolved planning inputs as an operator query rather than proceeding "
        "on an under-determined plan.",
    ),
    StageId.MECHANICAL_REVIEW: (
        "The reconstruction could not be reconciled with the drawing.",
        "Report the specific disagreement to the operator at review time rather than "
        "repairing silently.",
    ),
}


def build_learning(
    ctx: ReviewContext,
    profile: CapabilityProfile,
    root_cause: RootCause,
    trust: TrustDashboard,
    counterfactual_gain: float = 0.0,
    limit: int = 3,
) -> list[LearningOpportunity]:
    """Structured feedback for the engineers improving SHINRAI.

    One entry per weak capability whose owning stage has a stated improvement.
    Expected gain is quoted from the §10 counterfactual, so this section cannot
    promise more than the analysis supports.
    """
    out: list[LearningOpportunity] = []
    seen: set[StageId] = set()

    ordered = list(profile.weaknesses)
    if root_cause.stage is not None:
        # The root cause leads, whatever the alphabet says.
        ordered.sort(key=lambda n: (n.stage is not root_cause.stage, n.label_en))

    for note in ordered:
        stage = note.stage
        if stage is None or stage in seen:
            continue
        improvement = _IMPROVEMENTS.get(stage)
        if improvement is None:
            continue
        seen.add(stage)

        pattern, suggestion = improvement
        concept = CONCEPTS.get(note.concept)
        target = _TARGET_LEVEL.get(stage)
        gain = counterfactual_gain if stage is root_cause.stage else 0.0
        out.append(LearningOpportunity(
            drawing_type=profile.drawing_type,
            weak_capability=concept.label_en if concept else note.label_en,
            failure_pattern_en=f"{pattern} Observed here as: {note.detail_en}",
            suggested_improvement_en=suggestion,
            expected_improvement_en=(
                f"Projected overall engineering trust gain of {gain:+.0%} on this drawing."
                if gain else
                f"Would remove the {note.label_en.lower()} weakness on this drawing class; "
                "the corpus heatmap measures whether it generalises."
            ),
            expected_trust_gain=round(gain, 4),
            target_level=target,
            stage=stage,
            basis=Basis.RECOMMENDED,
        ))
        if len(out) >= limit:
            break
    return out


_TARGET_LEVEL: dict[StageId, TrustLevel] = {
    StageId.DRAWING_UNDERSTANDING: TrustLevel.DRAWING_INTERPRETATION,
    StageId.MECHANICAL_UNDERSTANDING: TrustLevel.ASSEMBLY_READINESS,
    StageId.BASE_FEATURE: TrustLevel.GEOMETRY_INTEGRITY,
    StageId.FEATURE_RECOGNITION: TrustLevel.FEATURE_TRUST,
    StageId.DIMENSION_ASSIGNMENT: TrustLevel.DIMENSION_TRUST,
    StageId.RELATIONSHIP_CONSTRAINT: TrustLevel.CONSTRAINT_TRUST,
    StageId.CAD_PLANNING: TrustLevel.MANUFACTURABILITY,
    StageId.MECHANICAL_REVIEW: TrustLevel.MANUFACTURABILITY,
}


def stage_label(stage: StageId | None) -> str:
    return STAGE_NAMES[stage][0] if stage else "—"
