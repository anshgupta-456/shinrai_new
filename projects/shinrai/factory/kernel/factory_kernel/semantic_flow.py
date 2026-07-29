"""Information Loss + Concept Lifecycle — where semantic content disappeared.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design: ADR-0008 §Information Loss / §Semantic Flow.

Coverage says WHAT survived end to end. Root cause says WHICH STAGE is to blame.
This says **where the information went**, stage by stage:

    drawing (expected)   12 concepts
    base_feature         12 → 12
    dimension_assignment 12 → 12
    feature_recognition  12 → 11    ✗ LOST: chamfer
    mechanical_review    11 → 11
    cad_generation       11 → 11

and per concept, its whole life:

    chamfer
      expected    from the drawing ("C5")
      detected    feature_recognition, confidence 0.58
      rejected    below threshold 0.60
      absent      never entered the Engineering IR
      → missing from CAD

Everything here is computed from what ADR-0007 already persists: the per-stage IR
snapshots plus the stage's own uncertainties and warnings. No new instrumentation.

!!! warning "Attribution is only as good as observability"
    A concept can only be shown to disappear *at* a stage that published an IR. On
    the deterministic lane ``parse_drawing_pages`` (Feature Recognition) does not
    snapshot, so a loss there surfaces at the next stage that did. Those steps are
    marked ``observable=False`` so the graph never blames the wrong stage — the same
    honesty rule as capability's ``UNOBSERVABLE`` exclusion.
"""
from __future__ import annotations

from collections.abc import Callable
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from factory_kernel.concepts import (
    CONCEPTS,
    ExpectedUnderstanding,
    concepts_in_ir,
    incomplete_concepts,
)
from factory_kernel.trace import EngineeringTrace, StageId

IRLookup = Callable[[str], "dict[str, Any] | None"]


class LifecycleEvent(str, Enum):
    EXPECTED = "expected"        # the drawing communicates it
    DETECTED = "detected"        # it entered the Engineering IR
    PERSISTED = "persisted"      # it survived a stage unchanged
    INCOMPLETE = "incomplete"    # present but missing a required property
    DOUBTED = "doubted"          # a stage recorded uncertainty about it
    LOST = "lost"                # it was in the IR and then was not
    NEVER_ENTERED = "never_entered"   # expected, never reached the IR at all
    GAINED = "gained"            # appeared without an expectation supporting it


class ConceptEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    event: LifecycleEvent
    stage: StageId | None = None
    ir_version: int | None = None
    detail_en: str = ""
    confidence: float | None = None


class ConceptLifecycle(BaseModel):
    """One concept's whole life through the pipeline."""

    model_config = ConfigDict(extra="ignore")
    concept: str
    label_en: str = ""
    events: list[ConceptEvent] = Field(default_factory=list)
    #: terminal state — what actually happened to it
    outcome: LifecycleEvent = LifecycleEvent.NEVER_ENTERED
    lost_at: StageId | None = None
    missing_properties: list[str] = Field(default_factory=list)

    def trail(self) -> str:
        return " → ".join(e.event.value for e in self.events)


class FlowStep(BaseModel):
    """One stage's effect on the concept set."""

    model_config = ConfigDict(extra="ignore")
    stage: StageId
    ir_version: int | None = None
    before: int = 0
    after: int = 0
    lost: list[str] = Field(default_factory=list)
    gained: list[str] = Field(default_factory=list)
    #: False when this stage published no IR, so its own effect cannot be isolated
    observable: bool = True

    @property
    def delta(self) -> int:
        return self.after - self.before


class InformationLoss(BaseModel):
    model_config = ConfigDict(extra="ignore")
    expected_count: int = 0
    final_count: int = 0
    steps: list[FlowStep] = Field(default_factory=list)
    lifecycles: list[ConceptLifecycle] = Field(default_factory=list)
    #: expected concepts that never reached the IR at any point
    never_entered: list[str] = Field(default_factory=list)
    #: stages that ran without publishing an IR — attribution blind spots
    unobservable_stages: list[StageId] = Field(default_factory=list)

    @property
    def lost_total(self) -> int:
        return sum(len(s.lost) for s in self.steps) + len(self.never_entered)

    def first_loss(self) -> FlowStep | None:
        """Earliest stage where a concept demonstrably disappeared."""
        return next((s for s in self.steps if s.lost and s.observable), None)

    def summary(self) -> str:
        return (
            f"{self.expected_count} expected → {self.final_count} in the final IR "
            f"({self.lost_total} lost)"
        )


def _doubts_for(trace: EngineeringTrace, concept: str) -> list[ConceptEvent]:
    """Uncertainties and warnings a stage recorded that name this concept — how the
    lifecycle learns that a chamfer was *considered* and dismissed."""
    events: list[ConceptEvent] = []
    for st in trace.stages:
        for unc in st.uncertainties:
            blob = f"{unc.code} {unc.statement_en}".lower()
            if concept in blob:
                events.append(ConceptEvent(
                    event=LifecycleEvent.DOUBTED, stage=st.stage,
                    detail_en=unc.statement_en or unc.code,
                    confidence=st.confidence,
                ))
        for warn in st.warnings:
            if concept in f"{warn.code} {warn.message_en}".lower():
                events.append(ConceptEvent(
                    event=LifecycleEvent.DOUBTED, stage=st.stage,
                    detail_en=warn.message_en or warn.code,
                ))
    return events


def analyse(
    *,
    trace: EngineeringTrace,
    expected: ExpectedUnderstanding,
    ir_lookup: IRLookup | None = None,
    final_ir: dict[str, Any] | None = None,
) -> InformationLoss:
    """Trace every expected concept through the per-stage IR snapshots."""
    expected_keys = expected.evidenced_keys() or expected.keys()

    # ── the flow: concept sets at each published IR version, in order ──
    snapshots: list[tuple[StageId, int, set[str]]] = []
    if ir_lookup is not None:
        for version in trace.ir_versions:
            ir = ir_lookup(version.sha256)
            if ir is not None:
                snapshots.append((version.stage, version.version, set(concepts_in_ir(ir))))

    steps: list[FlowStep] = []
    previous: set[str] = set()
    for stage, version, present in snapshots:
        steps.append(FlowStep(
            stage=stage, ir_version=version,
            before=len(previous), after=len(present),
            lost=sorted(previous - present),
            gained=sorted(present - previous),
        ))
        previous = present

    published = {s.stage for s in steps}
    unobservable = [
        st.stage for st in trace.latest_per_stage()
        if st.stage not in published and st.ir_version_after is None
    ]

    final = set(concepts_in_ir(final_ir)) if final_ir is not None else previous
    incomplete = {c: gaps for c, _, gaps in incomplete_concepts(final_ir)}

    # ── per-concept lifecycles ──
    lifecycles: list[ConceptLifecycle] = []
    never: list[str] = []
    for key in sorted(expected_keys):
        spec = CONCEPTS.get(key)
        life = ConceptLifecycle(concept=key, label_en=spec.label_en if spec else key)
        claim = expected.claim(key)
        life.events.append(ConceptEvent(
            event=LifecycleEvent.EXPECTED,
            detail_en=claim.basis if claim else "asserted by the independent reading",
            confidence=claim.confidence if claim else None,
        ))

        entered = False
        for stage, version, present in snapshots:
            if key in present and not entered:
                entered = True
                life.events.append(ConceptEvent(
                    event=LifecycleEvent.DETECTED, stage=stage, ir_version=version,
                    detail_en=f"entered the Engineering IR at IR_v{version}",
                ))
            elif key in present:
                life.events.append(ConceptEvent(
                    event=LifecycleEvent.PERSISTED, stage=stage, ir_version=version))
            elif entered:
                life.events.append(ConceptEvent(
                    event=LifecycleEvent.LOST, stage=stage, ir_version=version,
                    detail_en=f"absent from IR_v{version}"))
                life.lost_at = stage
                entered = False

        life.events.extend(_doubts_for(trace, key))

        if key in final:
            gaps = incomplete.get(key) or []
            if gaps:
                life.missing_properties = gaps
                life.outcome = LifecycleEvent.INCOMPLETE
                life.events.append(ConceptEvent(
                    event=LifecycleEvent.INCOMPLETE,
                    detail_en=f"present but missing required {', '.join(gaps)}",
                ))
            else:
                life.outcome = LifecycleEvent.PERSISTED
        elif life.lost_at is not None:
            life.outcome = LifecycleEvent.LOST
        else:
            life.outcome = LifecycleEvent.NEVER_ENTERED
            never.append(key)
            life.events.append(ConceptEvent(
                event=LifecycleEvent.NEVER_ENTERED,
                detail_en="expected from the drawing but never reached the Engineering IR",
            ))
        lifecycles.append(life)

    return InformationLoss(
        expected_count=len(expected_keys),
        final_count=len(final & expected_keys),
        steps=steps,
        lifecycles=lifecycles,
        never_entered=never,
        unobservable_stages=unobservable,
    )


def flow_rows(loss: InformationLoss) -> list[dict[str, Any]]:
    """Flat rows for the CLI and the debug UI."""
    return [
        {
            "stage": s.stage.value,
            "ir_version": s.ir_version,
            "before": s.before,
            "after": s.after,
            "delta": s.delta,
            "lost": s.lost,
            "gained": s.gained,
            "observable": s.observable,
        }
        for s in loss.steps
    ]
