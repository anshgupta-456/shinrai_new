"""Information Loss · concept lifecycle · engineering knowledge graph (ADR-0008).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Answers the founder's original question directly: *where did semantic information
disappear?* — and refuses to answer it where the pipeline gave no evidence.
"""
from __future__ import annotations

import pytest

from factory_kernel.concepts import (
    CONTAINS,
    REQUIRED_PROPERTIES,
    ConceptClaim,
    ExpectedUnderstanding,
    incomplete_concepts,
    missing_properties,
)
from factory_kernel.semantic_flow import LifecycleEvent, analyse, flow_rows
from factory_kernel.trace import EvidenceRef, StageId
from factory_kernel.trace_store import TraceRecorder

HOLE = {"id": "h1", "kind": "hole", "diameter": 7.0, "center": [10.0, 10.0]}
CHAMFER = {"id": "c1", "kind": "feature", "feature_type": "chamfer", "params": {"size": 5.0}}
PLATE = {"id": "p", "kind": "rect", "corner": [0, 0], "width": 120.0, "height": 80.0}
EXTRUDE = {"kind": "extrude", "profile": "p", "height": 3.2}


def _ir(*features):
    return {"units": "mm", "entities": [PLATE], "features": list(features), "ops": [EXTRUDE]}


def _cited(key: str) -> ConceptClaim:
    return ConceptClaim(key=key, present=True, confidence=0.85, basis="drawing token",
                        evidence=[EvidenceRef(kind="ocr_span", text=key)])


def _run(tmp_path, stage_irs: list[tuple[StageId, dict]]):
    """Build a trace with one IR snapshot per given stage."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    for stage, ir in stage_irs:
        with rec.stage(stage) as st:
            st.set_ir(ir)
    rec.finish()
    blobs = {}
    for version, (_, ir) in zip(rec.trace.ir_versions, stage_irs):
        blobs[version.sha256] = ir
    return rec, blobs.get


# ── the knowledge graph ───────────────────────────────────────────────────────

def test_a_hole_without_a_diameter_is_incomplete_not_absent():
    """The distinction between 'we saw a hole' and 'we can machine it' —
    answered deterministically, with no second model asked for an opinion."""
    ir = _ir({"id": "h2", "kind": "hole", "center": [20.0, 20.0]})
    found = incomplete_concepts(ir)
    assert found == [("through_hole", "h2", ["diameter"])]


def test_property_aliases_are_honoured_across_lanes():
    """The IR spells the same property differently depending on the producing lane;
    a naming difference must not read as a missing property."""
    assert missing_properties("through_hole", {"dia": 7.0, "position": [1, 2]}) == []
    assert missing_properties("chamfer", {"params": {"chamfer_size": 5}}) == []


def test_a_complete_element_reports_nothing_missing():
    assert incomplete_concepts(_ir(HOLE, CHAMFER)) == []


def test_blind_holes_require_a_depth():
    ir = _ir({"id": "b1", "kind": "hole", "diameter": 5.0,
              "center": [1, 1], "params": {"depth": 3.0}})
    assert incomplete_concepts(ir) == []
    shallow = _ir({"id": "b1", "kind": "hole", "diameter": 5.0, "center": [1, 1],
                   "params": {"blind_depth": None}})
    assert incomplete_concepts(shallow) == []      # a plain through hole, not blind


def test_containment_relations_are_declared():
    assert "through_hole" in CONTAINS["bolt_circle"]
    assert set(REQUIRED_PROPERTIES["counterbore"]) >= {"cbore_diameter", "cbore_depth"}


# ── information loss ──────────────────────────────────────────────────────────

def test_loss_pinpoints_the_stage_that_dropped_a_concept(tmp_path):
    """12 → 12 → 11: the chamfer disappears at dimension_assignment."""
    rec, lookup = _run(tmp_path, [
        (StageId.BASE_FEATURE, _ir(HOLE, CHAMFER)),
        (StageId.DIMENSION_ASSIGNMENT, _ir(HOLE)),          # chamfer dropped here
        (StageId.MECHANICAL_REVIEW, _ir(HOLE)),
    ])
    expected = ExpectedUnderstanding(claims=[_cited("chamfer"), _cited("through_hole")])
    loss = analyse(trace=rec.trace, expected=expected, ir_lookup=lookup, final_ir=_ir(HOLE))

    step = loss.first_loss()
    assert step is not None
    assert step.stage is StageId.DIMENSION_ASSIGNMENT
    assert step.lost == ["chamfer"]
    assert step.delta == -1


def test_a_concept_that_never_entered_is_distinguished_from_one_that_was_lost(tmp_path):
    """Different failures needing different fixes: never-detected vs detected-then-dropped."""
    rec, lookup = _run(tmp_path, [(StageId.BASE_FEATURE, _ir(HOLE))])
    expected = ExpectedUnderstanding(claims=[_cited("chamfer"), _cited("through_hole")])
    loss = analyse(trace=rec.trace, expected=expected, ir_lookup=lookup, final_ir=_ir(HOLE))

    assert loss.never_entered == ["chamfer"]
    assert loss.first_loss() is None            # nothing was LOST — it never arrived
    life = next(l for l in loss.lifecycles if l.concept == "chamfer")
    assert life.outcome is LifecycleEvent.NEVER_ENTERED


def test_loss_counts_reconcile(tmp_path):
    rec, lookup = _run(tmp_path, [
        (StageId.BASE_FEATURE, _ir(HOLE, CHAMFER)),
        (StageId.DIMENSION_ASSIGNMENT, _ir(HOLE)),
    ])
    expected = ExpectedUnderstanding(claims=[_cited("chamfer"), _cited("through_hole")])
    loss = analyse(trace=rec.trace, expected=expected, ir_lookup=lookup, final_ir=_ir(HOLE))
    assert loss.expected_count == 2
    assert loss.final_count == 1
    assert loss.lost_total == 1
    assert "2 expected → 1 in the final IR" in loss.summary()


def test_stages_that_published_no_ir_are_flagged_as_blind_spots(tmp_path):
    """A loss cannot be pinned on a stage that produced no observable output —
    the same honesty rule as capability's UNOBSERVABLE exclusion."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:      # runs, publishes nothing
        st.set_confidence(0.9, basis="parsed")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(_ir(HOLE))
    rec.finish()
    blobs = {v.sha256: _ir(HOLE) for v in rec.trace.ir_versions}

    loss = analyse(trace=rec.trace,
                   expected=ExpectedUnderstanding(claims=[_cited("through_hole")]),
                   ir_lookup=blobs.get, final_ir=_ir(HOLE))
    assert StageId.FEATURE_RECOGNITION in loss.unobservable_stages


def test_gained_concepts_are_recorded_too(tmp_path):
    """Information APPEARING without support is as interesting as information lost."""
    rec, lookup = _run(tmp_path, [
        (StageId.BASE_FEATURE, _ir(HOLE)),
        (StageId.MECHANICAL_REVIEW, _ir(HOLE, CHAMFER)),        # repair added it
    ])
    loss = analyse(trace=rec.trace,
                   expected=ExpectedUnderstanding(claims=[_cited("through_hole")]),
                   ir_lookup=lookup, final_ir=_ir(HOLE, CHAMFER))
    gained = [s for s in loss.steps if s.gained]
    assert gained and "chamfer" in gained[-1].gained


# ── the lifecycle ─────────────────────────────────────────────────────────────

def test_lifecycle_records_the_whole_journey(tmp_path):
    rec, lookup = _run(tmp_path, [
        (StageId.BASE_FEATURE, _ir(HOLE, CHAMFER)),
        (StageId.DIMENSION_ASSIGNMENT, _ir(HOLE)),
    ])
    loss = analyse(trace=rec.trace,
                   expected=ExpectedUnderstanding(claims=[_cited("chamfer")]),
                   ir_lookup=lookup, final_ir=_ir(HOLE))
    life = next(l for l in loss.lifecycles if l.concept == "chamfer")
    assert [e.event for e in life.events][:3] == [
        LifecycleEvent.EXPECTED, LifecycleEvent.DETECTED, LifecycleEvent.LOST,
    ]
    assert life.lost_at is StageId.DIMENSION_ASSIGNMENT
    assert life.label_en == "Chamfer"
    assert "expected → detected → lost" in life.trail()


def test_lifecycle_captures_why_a_concept_was_dismissed(tmp_path):
    """The debugging payoff: 'considered at 0.58 and rejected' is a threshold fix;
    'never seen' is a perception fix. The lifecycle distinguishes them."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        st.set_ir(_ir(HOLE))
        st.uncertain("low_confidence_chamfer",
                     en="chamfer detected at 0.58 confidence — carried as proposed")
    rec.finish()
    blobs = {v.sha256: _ir(HOLE) for v in rec.trace.ir_versions}

    loss = analyse(trace=rec.trace,
                   expected=ExpectedUnderstanding(claims=[_cited("chamfer")]),
                   ir_lookup=blobs.get, final_ir=_ir(HOLE))
    life = next(l for l in loss.lifecycles if l.concept == "chamfer")
    doubted = [e for e in life.events if e.event is LifecycleEvent.DOUBTED]
    assert doubted and "0.58" in doubted[0].detail_en


def test_a_present_but_incomplete_concept_is_not_a_clean_pass(tmp_path):
    """Detected is not the same as usable — the knowledge graph feeds the lifecycle."""
    naked = {"id": "h9", "kind": "hole", "center": [5.0, 5.0]}      # no diameter
    rec, lookup = _run(tmp_path, [(StageId.BASE_FEATURE, _ir(naked))])
    loss = analyse(trace=rec.trace,
                   expected=ExpectedUnderstanding(claims=[_cited("through_hole")]),
                   ir_lookup=lookup, final_ir=_ir(naked))
    life = next(l for l in loss.lifecycles if l.concept == "through_hole")
    assert life.outcome is LifecycleEvent.INCOMPLETE
    assert life.missing_properties == ["diameter"]


def test_flow_rows_are_flat_and_ui_ready(tmp_path):
    rec, lookup = _run(tmp_path, [(StageId.BASE_FEATURE, _ir(HOLE))])
    rows = flow_rows(analyse(trace=rec.trace,
                             expected=ExpectedUnderstanding(claims=[_cited("through_hole")]),
                             ir_lookup=lookup, final_ir=_ir(HOLE)))
    assert rows and set(rows[0]) == {
        "stage", "ir_version", "before", "after", "delta", "lost", "gained", "observable",
    }


def test_analysis_is_safe_without_an_ir_lookup(tmp_path):
    """Degrades to 'nothing observable' rather than raising."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    rec.finish()
    loss = analyse(trace=rec.trace,
                   expected=ExpectedUnderstanding(claims=[_cited("chamfer")]))
    assert loss.steps == []
    assert loss.never_entered == ["chamfer"]
