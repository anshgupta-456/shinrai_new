"""Stage Capability metrics + dual-path persistence (ADR-0008 §5).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The properties under test are the three that decide whether a heatmap cell can be
acted on: cascades are excluded rather than counted as failures, unobservable output
is not a miss, and a rate below the sample threshold is never coloured.
"""
from __future__ import annotations

import pytest

from factory_kernel.capability import (
    MIN_SAMPLES,
    CapabilityCell,
    ExclusionReason,
    Outcome,
    RunKey,
    build_report,
    heatmap_rows,
    score_drawing,
    wilson,
)
from factory_kernel.concepts import ConceptClaim, ExpectedUnderstanding
from factory_kernel.dual_path import load, run_dual_path, save
from factory_kernel.trace import EvidenceRef, StageId, StageStatus
from factory_kernel.trace_store import TraceRecorder

PLATE_OCR = "SPHC 3.2t PLATE 120 x 80 4-φ7 C5"

IR_WITH_CHAMFER = {
    "units": "mm",
    "entities": [{"id": "p", "kind": "rect", "corner": [0, 0], "width": 120.0, "height": 80.0}],
    "features": [
        {"id": "h1", "kind": "hole", "diameter": 7.0, "center": [10.0, 10.0]},
        {"id": "c1", "kind": "feature", "feature_type": "chamfer"},
    ],
    "ops": [{"kind": "extrude", "profile": "p", "height": 3.2}],
}
IR_NO_CHAMFER = {**IR_WITH_CHAMFER, "features": IR_WITH_CHAMFER["features"][:1]}


def _cited(key: str, **kw) -> ConceptClaim:
    return ConceptClaim(key=key, present=True, confidence=0.85, basis="token",
                        evidence=[EvidenceRef(kind="ocr_span", text=key)], **kw)


def _trace_with(tmp_path, stage: StageId, ir: dict, *, status=StageStatus.PASS):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(stage) as st:
        st.set_status(status)
        st.set_ir(ir)
    rec.finish()
    store = {v.sha256: ir for v in rec.trace.ir_versions}
    return rec.trace, (lambda sha: store.get(sha))


# ── the core measurement ──────────────────────────────────────────────────────

def test_capability_reads_the_ir_at_the_owning_stage(tmp_path):
    """No per-stage labels needed: the trace already snapshots after every stage."""
    trace, lookup = _trace_with(tmp_path, StageId.FEATURE_RECOGNITION, IR_WITH_CHAMFER)
    expected = ExpectedUnderstanding(claims=[_cited("chamfer")])
    s = score_drawing(drawing_id="d1", trace=trace, expected=expected, ir_lookup=lookup)
    assert [x.outcome for x in s] == [Outcome.HIT]
    assert s[0].stage is StageId.FEATURE_RECOGNITION


def test_a_missing_concept_is_a_stage_local_miss(tmp_path):
    trace, lookup = _trace_with(tmp_path, StageId.FEATURE_RECOGNITION, IR_NO_CHAMFER)
    expected = ExpectedUnderstanding(claims=[_cited("chamfer")])
    s = score_drawing(drawing_id="d1", trace=trace, expected=expected, ir_lookup=lookup)
    assert s[0].outcome is Outcome.MISS


def test_capability_is_unforgiving_where_coverage_forgives(tmp_path):
    """Feature Recognition misses a chamfer; Mechanical Review repairs it. Coverage
    scores a hit end-to-end — capability must still record the detection miss, or
    repair silently hides a weak stage."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        st.set_ir(IR_NO_CHAMFER)
    with rec.stage(StageId.MECHANICAL_REVIEW) as st:
        st.set_ir(IR_WITH_CHAMFER)          # repaired downstream
    rec.finish()
    blobs = {}
    for v in rec.trace.ir_versions:
        blobs[v.sha256] = IR_NO_CHAMFER if v.stage is StageId.FEATURE_RECOGNITION else IR_WITH_CHAMFER

    s = score_drawing(drawing_id="d1", trace=rec.trace,
                      expected=ExpectedUnderstanding(claims=[_cited("chamfer")]),
                      ir_lookup=blobs.get)
    assert s[0].outcome is Outcome.MISS      # the repair does not launder the miss


# ── the three honesty rules ───────────────────────────────────────────────────

def test_a_cascaded_stage_is_excluded_not_failed(tmp_path):
    """An OCR outage must not tank Feature Recognition's capability."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    rec.block(StageId.FEATURE_RECOGNITION, code="upstream_artifact_missing", en="no ocr")
    rec.finish()
    s = score_drawing(drawing_id="d1", trace=rec.trace,
                      expected=ExpectedUnderstanding(claims=[_cited("chamfer")]))
    assert s[0].outcome is Outcome.EXCLUDED
    assert s[0].reason is ExclusionReason.CASCADE


def test_a_starved_stage_is_excluded(tmp_path):
    """Confidence 0.00 and degraded means it produced nothing usable — same treatment."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.DRAWING_UNDERSTANDING) as st:
        st.set_status(StageStatus.DEGRADED)
        st.set_confidence(0.0, basis="read_pages / expected_pages")
    rec.finish()
    s = score_drawing(drawing_id="d1", trace=rec.trace,
                      expected=ExpectedUnderstanding(claims=[_cited("units", qualifier="mm")]))
    assert s[0].outcome is Outcome.EXCLUDED
    assert s[0].reason is ExclusionReason.CASCADE


def test_unobservable_output_is_excluded_not_counted_as_a_miss(tmp_path):
    """On the deterministic lane, parse_drawing_pages never snapshots an IR — its
    capability is genuinely unobservable until the stage adapters land. Scoring that
    as a miss would invent a failure."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        st.set_confidence(0.9, basis="parsed")      # ran fine, published no IR
    rec.finish()
    s = score_drawing(drawing_id="d1", trace=rec.trace,
                      expected=ExpectedUnderstanding(claims=[_cited("chamfer")]),
                      ir_lookup=lambda sha: None)
    assert s[0].outcome is Outcome.EXCLUDED
    assert s[0].reason is ExclusionReason.UNOBSERVABLE


def test_a_stage_that_never_ran_is_excluded(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    rec.finish()
    s = score_drawing(drawing_id="d1", trace=rec.trace,
                      expected=ExpectedUnderstanding(claims=[_cited("chamfer")]))
    assert s[0].reason is ExclusionReason.STAGE_ABSENT


def test_hypotheses_are_not_scored_by_default(tmp_path):
    """An unevidenced expectation must not become a capability failure."""
    trace, lookup = _trace_with(tmp_path, StageId.FEATURE_RECOGNITION, IR_NO_CHAMFER)
    hypothesis = ExpectedUnderstanding(claims=[
        ConceptClaim(key="chamfer", present=True, confidence=0.4, basis="hunch"),
    ])
    assert score_drawing(drawing_id="d1", trace=trace, expected=hypothesis, ir_lookup=lookup) == []


# ── aggregation, intervals, gating ────────────────────────────────────────────

def test_exclusions_never_enter_the_denominator():
    cell = CapabilityCell(stage=StageId.FEATURE_RECOGNITION, concept="chamfer",
                          hits=3, misses=1, excluded=50)
    assert cell.n == 4
    assert cell.rate == 0.75


def test_a_cell_below_the_threshold_is_grey_not_red():
    thin = CapabilityCell(stage=StageId.FEATURE_RECOGNITION, concept="thread",
                          hits=0, misses=MIN_SAMPLES - 1)
    assert thin.rate == 0.0                 # a 0% rate…
    assert thin.band() == "grey"            # …but not enough evidence to say so
    assert "insufficient" in thin.label()


def test_a_cell_at_the_threshold_is_coloured():
    solid = CapabilityCell(stage=StageId.FEATURE_RECOGNITION, concept="thread",
                           hits=0, misses=MIN_SAMPLES)
    assert solid.sufficient and solid.band() == "red"
    assert "n=" in solid.label()


def test_bands_split_on_the_documented_thresholds():
    def band(h, n):
        return CapabilityCell(stage=StageId.FEATURE_RECOGNITION, concept="x",
                              hits=h, misses=n - h).band()
    assert band(19, 20) == "green"
    assert band(16, 20) == "amber"
    assert band(10, 20) == "red"


def test_wilson_is_wide_at_small_n_and_tight_at_large_n():
    lo_s, hi_s = wilson(5, 5)
    lo_l, hi_l = wilson(500, 500)
    assert (hi_s - lo_s) > (hi_l - lo_l)
    assert 0.0 <= lo_s <= hi_s <= 1.0


def test_report_emits_overall_and_per_difficulty_cells(tmp_path):
    trace, lookup = _trace_with(tmp_path, StageId.FEATURE_RECOGNITION, IR_WITH_CHAMFER)
    samples = []
    for i, diff in enumerate(("easy", "easy", "complex")):
        samples += score_drawing(drawing_id=f"d{i}", trace=trace, difficulty=diff,
                                 expected=ExpectedUnderstanding(claims=[_cited("chamfer")]),
                                 ir_lookup=lookup)
    report = build_report(samples)
    assert report.drawings == 3
    assert report.cell(StageId.FEATURE_RECOGNITION, "chamfer", "all").n == 3
    assert report.cell(StageId.FEATURE_RECOGNITION, "chamfer", "easy").n == 2
    assert report.cell(StageId.FEATURE_RECOGNITION, "chamfer", "complex").n == 1


def test_grey_list_is_the_labeling_worklist(tmp_path):
    trace, lookup = _trace_with(tmp_path, StageId.FEATURE_RECOGNITION, IR_WITH_CHAMFER)
    s = score_drawing(drawing_id="d1", trace=trace,
                      expected=ExpectedUnderstanding(claims=[_cited("chamfer")]),
                      ir_lookup=lookup)
    report = build_report(s)
    assert [c.concept for c in report.grey()] == ["chamfer"]     # n=1 < MIN_SAMPLES


def test_heatmap_rows_carry_a_band_and_an_n_per_difficulty(tmp_path):
    trace, lookup = _trace_with(tmp_path, StageId.FEATURE_RECOGNITION, IR_WITH_CHAMFER)
    s = score_drawing(drawing_id="d1", trace=trace, difficulty="easy",
                      expected=ExpectedUnderstanding(claims=[_cited("chamfer")]),
                      ir_lookup=lookup)
    row = heatmap_rows(build_report(s))[0]
    assert row["concept"] == "chamfer"
    assert row["easy"] == "grey" and row["easy_n"] == 1
    assert row["label_en"] == "Chamfer"


def test_run_key_makes_runs_comparable_or_visibly_not():
    a = RunKey(pipeline_sha="abc", model_id="gemma26b")
    b = RunKey(pipeline_sha="abc", model_id="qwen9b")
    assert a != b                    # a model swap is a different run, by construction


# ── dual-path persistence ─────────────────────────────────────────────────────

def test_dual_path_runs_end_to_end_and_round_trips(tmp_path):
    trace, lookup = _trace_with(tmp_path, StageId.FEATURE_RECOGNITION, IR_NO_CHAMFER)
    result = run_dual_path(
        drawing_id="d1", trace=trace, final_ir=IR_NO_CHAMFER,
        ocr_text=PLATE_OCR, difficulty="easy", ir_lookup=lookup,
    )
    assert result.ran
    assert "chamfer" in result.comparison.coverage.missed_concepts
    assert result.samples

    assert save(tmp_path, result)
    again = load(tmp_path)
    assert again is not None
    assert again.comparison.coverage.missed_concepts == result.comparison.coverage.missed_concepts


def test_dual_path_says_it_could_not_run_rather_than_reporting_agreement(tmp_path):
    """No drawing text means the reader had nothing to read. Reporting 'no
    divergence' would be false confidence."""
    trace, _ = _trace_with(tmp_path, StageId.FEATURE_RECOGNITION, IR_NO_CHAMFER)
    result = run_dual_path(drawing_id="d1", trace=trace, final_ir=IR_NO_CHAMFER, ocr_text="  ")
    assert not result.ran
    assert "no drawing text" in result.skipped_reason
    assert result.samples == []


def test_dual_path_load_is_none_when_absent(tmp_path):
    assert load(tmp_path) is None


@pytest.mark.parametrize("against", ["expected", "golden"])
def test_run_records_whether_it_measured_agreement_or_correctness(tmp_path, against):
    trace, lookup = _trace_with(tmp_path, StageId.FEATURE_RECOGNITION, IR_NO_CHAMFER)
    result = run_dual_path(
        drawing_id="d1", trace=trace, final_ir=IR_NO_CHAMFER, ocr_text=PLATE_OCR,
        ir_lookup=lookup, run=RunKey(against=against),
    )
    assert result.comparison.coverage.against == against
