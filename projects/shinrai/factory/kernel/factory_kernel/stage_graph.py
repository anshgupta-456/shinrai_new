"""The stage dependency graph — what makes targeted rerun computed, not guessed.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: docs/pipelines/engineering-trace-observability.md §4/§6 · ADR-0007.

Every stage declares the artifact keys it **requires** and **produces**. Rerunning
a stage invalidates exactly the stages whose ``requires`` intersect the transitive
closure of that stage's ``produces``. That is the literal answer to *"only rerun
Feature Recognition — not OCR, not CAD Planning"*: the set is derived, and the
operator sees it before anything runs.

Lives in the kernel (not vision) so the API, the benchmark and the debug UI can
plan a rerun without importing the heavy vision tree.

!!! note "Presentation order vs data order"
    ``STAGE_ORDER`` is the order stages are *shown* and the order the report walks
    to find the earliest root cause. The *data* order is this graph. They differ in
    one real place: on the deterministic Pipeline A path the constraint graph is
    built **before** the base feature (``build_constraint_graph`` →
    ``ir_from_constraints``), while the requested presentation puts Relationship &
    Constraint after Dimension Assignment. The graph records the truth; the ladder
    records the narrative.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from factory_kernel.trace import STAGE_ORDER, StageId, stage_index

# ── artifact keys (the inter-stage bus) ───────────────────────────────────────
A_SOURCE_DOC = "source_doc"          # document path + rendered page images
A_OCR_PAYLOAD = "ocr_payload"        # ingest sidecar payload (chunks/regions)
A_OCR_TEXT = "ocr_text"              # flattened OCR/doc markdown text
A_DOC_MARKDOWN = "doc_markdown"      # Unlimited-OCR / PixelRAG markdown
A_SOURCE_PAGES = "source_pages"      # read/unread page ledger
A_DISPATCH = "dispatch"              # input classification (drawing/photo/…)
A_EXTRACTION_PLAN = "extraction_plan"
#: the conductor/designer's ESTIMATE, before the drawing is parsed
A_PART_FAMILY_ESTIMATE = "part_family_estimate"
#: the deterministic parser's verdict — this is what the constraint graph uses
A_PART_FAMILY = "part_family"
A_DESIGNER_BRIEF = "designer_brief"
A_PART_CATALOG = "part_catalog"
A_CONSTRAINT_GRAPH = "constraint_graph"
A_BASE_PROFILE = "base_profile"      # outline entity + extrude/revolve op
A_FEATURES = "features"              # detected engineering features
A_DIMENSIONS = "dimensions"          # dimensions bound to features
A_SKETCH_IR = "sketch_ir"            # the Engineering IR itself
A_CAD_PLAN = "cad_plan"              # workspace + operation tree
A_CAD_ARTIFACTS = "cad_artifacts"    # scad/cadquery/step/dxf/stl/preview
A_VERIFY_REPORT = "verify_report"
A_ENVELOPE = "envelope"              # HITL v2 EngineeringIR envelope


@dataclass(frozen=True)
class StageSpec:
    """Static declaration for one stage. ``requires``/``produces`` are the only
    things the rerun planner trusts — keep them honest or invalidation is unsound."""

    id: StageId
    requires: tuple[str, ...] = ()
    produces: tuple[str, ...] = ()
    #: may the orchestrator rerun this stage once on ``next_action=rerun_self``
    retryable: bool = False
    #: an LLM/VLM runs here — reruns cost GPU, and the UI says so
    uses_model: bool = False
    #: stages currently fused into one implementation (design Part 2, Phase 6)
    fused_with: tuple[StageId, ...] = field(default_factory=tuple)


STAGE_SPECS: dict[StageId, StageSpec] = {
    StageId.DRAWING_UNDERSTANDING: StageSpec(
        id=StageId.DRAWING_UNDERSTANDING,
        requires=(A_SOURCE_DOC,),
        produces=(A_OCR_PAYLOAD, A_OCR_TEXT, A_DOC_MARKDOWN, A_SOURCE_PAGES, A_DISPATCH),
    ),
    StageId.MECHANICAL_UNDERSTANDING: StageSpec(
        id=StageId.MECHANICAL_UNDERSTANDING,
        requires=(A_OCR_TEXT, A_SOURCE_PAGES),
        produces=(A_EXTRACTION_PLAN, A_PART_FAMILY_ESTIMATE, A_DESIGNER_BRIEF, A_PART_CATALOG),
        uses_model=True,
    ),
    # Detection precedes the constraint graph: `parse_drawing_pages` reads the
    # drawing and decides the part family, which `build_constraint_graph` consumes.
    StageId.FEATURE_RECOGNITION: StageSpec(
        id=StageId.FEATURE_RECOGNITION,
        requires=(A_SOURCE_DOC, A_OCR_TEXT, A_OCR_PAYLOAD, A_EXTRACTION_PLAN),
        produces=(A_FEATURES, A_PART_FAMILY),
        retryable=True,
        uses_model=True,
    ),
    StageId.RELATIONSHIP_CONSTRAINT: StageSpec(
        id=StageId.RELATIONSHIP_CONSTRAINT,
        requires=(A_OCR_TEXT, A_PART_FAMILY, A_FEATURES),
        produces=(A_CONSTRAINT_GRAPH,),
    ),
    StageId.BASE_FEATURE: StageSpec(
        id=StageId.BASE_FEATURE,
        requires=(A_OCR_TEXT, A_CONSTRAINT_GRAPH),
        produces=(A_BASE_PROFILE, A_SKETCH_IR),
    ),
    StageId.CAD_PLANNING: StageSpec(
        id=StageId.CAD_PLANNING,
        requires=(A_CONSTRAINT_GRAPH, A_SOURCE_PAGES),
        produces=(A_CAD_PLAN,),
    ),
    StageId.DIMENSION_ASSIGNMENT: StageSpec(
        id=StageId.DIMENSION_ASSIGNMENT,
        requires=(A_OCR_PAYLOAD, A_SKETCH_IR),
        produces=(A_DIMENSIONS, A_SKETCH_IR),
    ),
    StageId.MECHANICAL_REVIEW: StageSpec(
        id=StageId.MECHANICAL_REVIEW,
        requires=(A_SKETCH_IR, A_OCR_TEXT),
        produces=(A_VERIFY_REPORT, A_SKETCH_IR),
        uses_model=True,
    ),
    # verify_report is a REQUIREMENT, not just an ordering hint: `verify.py` is the
    # final authority and CAD is never emitted from geometry it has not cleared.
    StageId.CAD_GENERATION: StageSpec(
        id=StageId.CAD_GENERATION,
        requires=(A_SKETCH_IR, A_CAD_PLAN, A_VERIFY_REPORT),
        produces=(A_CAD_ARTIFACTS,),
    ),
    StageId.HITL: StageSpec(
        id=StageId.HITL,
        requires=(A_SKETCH_IR, A_VERIFY_REPORT),
        produces=(A_ENVELOPE,),
    ),
}


def _originates(sid: StageId, key: str) -> bool:
    """The stage creates ``key`` rather than refining it."""
    s = STAGE_SPECS[sid]
    return key in s.produces and key not in s.requires


def _refines(sid: StageId, key: str) -> bool:
    """The stage reads ``key`` and writes it back — a revision, not a creation.

    ``sketch_ir`` is the case that matters: Base Feature creates it, Dimension
    Assignment and Mechanical Review each refine it, and CAD Generation consumes
    it. Modelling every producer as a dependency of every consumer would make those
    refiners mutually dependent — a cycle. Refiners are instead chained in
    presentation order, which is exactly what the IR version chain records.
    """
    s = STAGE_SPECS[sid]
    return key in s.produces and key in s.requires


def _dependencies(sid: StageId, universe: set[StageId]) -> set[StageId]:
    """Stages that must complete before ``sid`` can run."""
    deps: set[StageId] = set()
    for key in STAGE_SPECS[sid].requires:
        for other in universe:
            if other is sid:
                continue
            if _originates(other, key):
                deps.add(other)
            elif _refines(other, key) and stage_index(other) < stage_index(sid):
                # an earlier refiner's revision must land first
                deps.add(other)
    return deps


def invalidation_set(stage: StageId) -> set[StageId]:
    """Stages that must rerun when ``stage`` reruns — the transitive closure over
    artifact edges, excluding ``stage`` itself.

    Conservative by construction: a stage that consumes an artifact produced by
    several stages is invalidated by any of them. Better to rerun one stage too
    many than to serve a stale downstream result as fresh.
    """
    universe = set(STAGE_SPECS)
    dirty: set[StageId] = {stage}
    changed = True
    while changed:
        changed = False
        for sid in universe:
            if sid in dirty:
                continue
            # A stage is invalidated when any stage it DEPENDS ON is dirty. Using
            # the dependency relation (not raw key overlap) keeps a refiner from
            # invalidating an earlier refiner of the same key, which would make the
            # rerun set grow backwards through the pipeline.
            if _dependencies(sid, universe) & dirty:
                dirty.add(sid)
                changed = True
    return dirty - {stage}


def rerun_plan(stage: StageId, *, completed: set[StageId] | None = None) -> dict[str, list[str]]:
    """The plan shown to the operator BEFORE a rerun executes.

    ``completed`` is the set of stages the trace already has; anything outside it
    is reported as ``skipped`` rather than silently promised.
    """
    known = completed if completed is not None else set(STAGE_SPECS)
    affected = invalidation_set(stage)
    rerun = [stage] + [s for s in STAGE_ORDER if s in affected]
    replayed = [
        s for s in STAGE_ORDER
        if s in known and s is not stage and s not in affected
    ]
    skipped = [s for s in STAGE_ORDER if s not in known and s is not stage and s not in affected]
    return {
        "rerun": [s.value for s in rerun],
        "replayed": [s.value for s in replayed],
        "skipped": [s.value for s in skipped],
    }


class CyclicStageGraph(ValueError):
    """The declared requires/produces contain a cycle — no run order exists."""


def execution_order(stages: set[StageId]) -> list[StageId]:
    """Topological run order over the ARTIFACT graph, tie-broken by STAGE_ORDER.

    Presentation order must not drive execution. ``STAGE_ORDER`` puts Relationship
    & Constraint after Dimension Assignment because that reads well; the code
    builds the constraint graph *before* the base feature. Sorting by presentation
    order would schedule Base Feature before its own input existed — the graph is
    the authority here, and the ladder stays the narrative.

    A stage whose requirement no selected stage produces is treated as externally
    seeded (the source document) and does not constrain the order.
    """
    selected = set(stages)
    pending = {sid: _dependencies(sid, selected) for sid in selected}

    ordered: list[StageId] = []
    remaining = set(selected)
    while remaining:
        ready = sorted(
            (sid for sid in remaining if not (pending[sid] & remaining)),
            key=stage_index,
        )
        if not ready:
            raise CyclicStageGraph(
                f"cycle among {sorted(s.value for s in remaining)} — "
                "a stage requires an artifact only a later stage produces"
            )
        nxt = ready[0]
        ordered.append(nxt)
        remaining.discard(nxt)
    return ordered


def spec(stage: StageId) -> StageSpec:
    return STAGE_SPECS[stage]
