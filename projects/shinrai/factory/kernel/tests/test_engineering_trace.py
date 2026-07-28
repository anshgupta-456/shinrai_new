"""Engineering Trace — model, recorder, dependency graph, root-cause report.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Covers ADR-0007's three load-bearing rules:
  * ``confidence_basis`` is required whenever a confidence is reported;
  * trace failure never fails the job;
  * rerun invalidation is COMPUTED from requires/produces, not hand-listed.
"""
from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from factory_kernel.stage_graph import (
    STAGE_SPECS,
    execution_order,
    invalidation_set,
    rerun_plan,
)
from factory_kernel.trace import (
    STAGE_ORDER,
    EngineeringTrace,
    FaultClass,
    NextAction,
    ReviewQuestion,
    StageId,
    StageStatus,
    StageTrace,
    Verdict,
    diff_ir,
    ir_sha256,
)
from factory_kernel.trace_report import build_report, is_infrastructure_code, stage_ladder
from factory_kernel.trace_store import (
    NullRecorder,
    TraceRecorder,
    load_ir_blob,
    load_trace,
    read_events,
)

# ── fixtures ──────────────────────────────────────────────────────────────────

BASE_IR = {
    "units": "mm",
    "view": "top",
    "entities": [{"id": "plate", "kind": "rect", "w": 120.0, "h": 80.0}],
    "features": [],
    "dimensions": [{"id": "ocr_w", "kind": "linear", "value": 120.0}],
    "ops": [{"kind": "extrude", "height": 3.2}],
    "metadata": {},
}

WITH_FEATURES = {
    **BASE_IR,
    "features": [
        {"id": "h1", "kind": "hole", "diameter": 9.0, "center": [30.0, 40.0]},
        {"id": "c1", "kind": "feature", "feature_type": "chamfer", "params": {"size": 5.0}},
    ],
}


# ── IR delta ──────────────────────────────────────────────────────────────────

def test_diff_detects_added_removed_and_modified():
    delta = diff_ir(BASE_IR, WITH_FEATURES)
    assert {r.key for r in delta.added} == {"feature:h1", "feature:c1"}
    assert not delta.removed
    assert delta.counts_before["features"] == 0
    assert delta.counts_after["features"] == 2

    back = diff_ir(WITH_FEATURES, BASE_IR)
    assert {r.key for r in back.removed} == {"feature:h1", "feature:c1"}
    assert not back.added


def test_diff_reports_dotted_field_paths():
    after = json.loads(json.dumps(BASE_IR))
    after["entities"][0]["h"] = 78.0
    delta = diff_ir(BASE_IR, after)
    change = next(c for c in delta.modified if c.key == "entity:plate")
    assert change.path == "h"
    assert (change.before, change.after) == (80.0, 78.0)


def test_diff_ignores_metadata_churn():
    """metadata carries ocr_text and a fresh verify_report on nearly every stage;
    diffing it would drown the engineering signal."""
    noisy = json.loads(json.dumps(BASE_IR))
    noisy["metadata"] = {"ocr_text": "x" * 4000, "verify_report": {"ok": False}}
    assert diff_ir(BASE_IR, noisy).is_empty


def test_diff_tracks_scalars_and_manufacturing():
    after = {**BASE_IR, "units": "in", "manufacturing": {"material": "SPHC"}}
    paths = {c.path for c in diff_ir(BASE_IR, after).modified}
    assert "units" in paths
    assert "manufacturing.material" in paths


def test_first_version_has_no_before():
    delta = diff_ir(None, BASE_IR)
    assert {r.key for r in delta.added} == {"entity:plate", "dimension:ocr_w", "op:0"}
    assert delta.counts_before == {c: 0 for c in delta.counts_before}


def test_ir_sha_is_content_addressed():
    reordered = {k: BASE_IR[k] for k in reversed(list(BASE_IR))}
    assert ir_sha256(BASE_IR) == ir_sha256(reordered)
    assert ir_sha256(BASE_IR) != ir_sha256(WITH_FEATURES)


# ── the confidence_basis rule ─────────────────────────────────────────────────

def test_confidence_without_basis_is_rejected_by_the_model():
    with pytest.raises(ValidationError):
        StageTrace(stage=StageId.BASE_FEATURE, confidence=0.9)


def test_confidence_with_basis_is_accepted():
    st = StageTrace(stage=StageId.BASE_FEATURE, confidence=0.9, confidence_basis="verify.score")
    assert st.confidence == 0.9


def test_recorder_discards_an_underived_confidence_instead_of_storing_it(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.entry.confidence = 0.77          # bypass the setter, as a careless caller would
    entry = rec.trace.latest(StageId.BASE_FEATURE)
    assert entry.confidence is None
    assert "confidence_basis_missing" in [w.code for w in entry.warnings]


def test_set_confidence_requires_a_basis(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with pytest.raises(ValueError):
        with rec.stage(StageId.BASE_FEATURE) as st:
            st.set_confidence(0.5, basis="   ")


# ── recorder lifecycle ────────────────────────────────────────────────────────

def test_recorder_versions_ir_and_computes_delta(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(BASE_IR)
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        st.set_ir(WITH_FEATURES)

    assert [v.version for v in rec.trace.ir_versions] == [1, 2]
    second = rec.trace.latest(StageId.FEATURE_RECOGNITION)
    assert second.ir_version_before == 1
    assert second.ir_version_after == 2
    assert {r.key for r in second.ir_delta.added} == {"feature:h1", "feature:c1"}
    assert second.ir_delta.summary() == "+2 −0 ~0"


def test_identical_ir_dedupes_to_one_blob(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(BASE_IR)
    with rec.stage(StageId.DIMENSION_ASSIGNMENT) as st:
        st.set_ir(dict(BASE_IR))
    blobs = list((tmp_path / "trace" / "ir").glob("*.json"))
    assert len(blobs) == 1
    assert rec.trace.ir_versions[0].sha256 == rec.trace.ir_versions[1].sha256
    assert rec.trace.latest(StageId.DIMENSION_ASSIGNMENT).ir_delta.is_empty


def test_reruns_append_rather_than_overwrite(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    for _ in range(2):
        with rec.stage(StageId.FEATURE_RECOGNITION) as st:
            st.set_confidence(0.5, basis="test")
    attempts = rec.trace.attempts(StageId.FEATURE_RECOGNITION)
    assert [a.attempt for a in attempts] == [1, 2]
    assert rec.trace.latest(StageId.FEATURE_RECOGNITION).attempt == 2


def test_stage_exception_is_recorded_then_reraised(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with pytest.raises(RuntimeError):
        with rec.stage(StageId.CAD_GENERATION):
            raise RuntimeError("emit blew up")
    entry = rec.trace.latest(StageId.CAD_GENERATION)
    assert entry.status is StageStatus.FAIL
    assert entry.next_action is NextAction.ABORT
    assert "emit blew up" in entry.error


def test_trace_persists_and_round_trips(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="job-7", tenant_id="t1")
    with rec.stage(StageId.DRAWING_UNDERSTANDING) as st:
        st.set_confidence(1.0, basis="read_pages/expected_pages")
        st.set_understanding({"units": "mm", "pages_read": [1]})
    rec.finish()

    loaded = load_trace(tmp_path)
    assert loaded is not None
    assert loaded.job_id == "job-7"
    assert loaded.latest(StageId.DRAWING_UNDERSTANDING).understanding["units"] == "mm"
    assert len(read_events(tmp_path)) == 1


def test_ir_blob_is_readable_back(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(WITH_FEATURES)
    sha = rec.trace.ir_versions[0].sha256
    assert load_ir_blob(tmp_path, sha)["features"][0]["id"] == "h1"


def test_trace_failure_never_fails_the_job(tmp_path):
    """An unwritable trace directory degrades observability, never the pipeline."""
    blocker = tmp_path / "trace"
    blocker.write_text("not a directory", encoding="utf-8")   # trace/ cannot be created
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(BASE_IR).set_confidence(0.9, basis="test")
    assert rec.finish().latest(StageId.BASE_FEATURE).confidence == 0.9


def test_null_recorder_is_inert_but_api_compatible():
    rec = NullRecorder()
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(BASE_IR).set_confidence(0.5, basis="test").note("x").warn("w")
    assert rec.trace.latest(StageId.BASE_FEATURE) is not None
    assert rec.finish().ended_at is not None


def test_skip_and_block_are_distinct(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    rec.skip(StageId.FEATURE_RECOGNITION, reason_en="Pipeline A cleared its gate")
    rec.block(StageId.CAD_GENERATION, code="source_pages_unread", en="pages missing")
    assert rec.trace.latest(StageId.FEATURE_RECOGNITION).status is StageStatus.SKIPPED
    blocked = rec.trace.latest(StageId.CAD_GENERATION)
    assert blocked.status is StageStatus.BLOCKED
    assert blocked.next_action is NextAction.ASK_OPERATOR


# ── the dependency graph ──────────────────────────────────────────────────────

def test_rerunning_feature_recognition_spares_ocr_and_understanding():
    """The prompt's example: rerun Feature Recognition — do NOT rerun OCR.

    Everything *downstream* of detection does rerun, including the constraint
    graph and base feature: on the deterministic lane `parse_drawing_pages`
    decides the part family that `build_constraint_graph` consumes, so a changed
    detection genuinely changes them. Sparing them would serve a stale constraint
    graph built from the old features.
    """
    affected = invalidation_set(StageId.FEATURE_RECOGNITION)
    # spared — nothing detection produces feeds them
    assert StageId.DRAWING_UNDERSTANDING not in affected
    assert StageId.MECHANICAL_UNDERSTANDING not in affected
    # genuinely downstream of detection
    for stage in (
        StageId.RELATIONSHIP_CONSTRAINT, StageId.BASE_FEATURE, StageId.DIMENSION_ASSIGNMENT,
        StageId.CAD_PLANNING, StageId.MECHANICAL_REVIEW, StageId.CAD_GENERATION, StageId.HITL,
    ):
        assert stage in affected, f"{stage.value} should be invalidated"


def test_a_late_refiner_does_not_invalidate_an_earlier_one():
    """`sketch_ir` is refined by several stages. Mechanical Review writing it back
    must not drag Dimension Assignment — which ran BEFORE it — into the rerun set,
    or the rerun would grow backwards through the pipeline."""
    affected = invalidation_set(StageId.MECHANICAL_REVIEW)
    assert affected == {StageId.CAD_GENERATION, StageId.HITL}
    assert StageId.DIMENSION_ASSIGNMENT not in affected
    assert StageId.BASE_FEATURE not in affected


def test_cad_generation_cannot_run_before_verification():
    """verify.py is the final authority — emit must DEPEND on its report, not
    merely happen to follow it."""
    from factory_kernel.stage_graph import A_VERIFY_REPORT

    assert A_VERIFY_REPORT in STAGE_SPECS[StageId.CAD_GENERATION].requires
    order = execution_order(set(STAGE_SPECS))
    assert order.index(StageId.MECHANICAL_REVIEW) < order.index(StageId.CAD_GENERATION)


def test_execution_order_is_topological_not_presentational():
    """STAGE_ORDER puts Relationship & Constraint after Dimension Assignment
    because it reads well. The code builds the constraint graph first, and
    execution must follow the code."""
    order = execution_order(set(STAGE_SPECS))
    assert order.index(StageId.FEATURE_RECOGNITION) < order.index(StageId.RELATIONSHIP_CONSTRAINT)
    assert order.index(StageId.RELATIONSHIP_CONSTRAINT) < order.index(StageId.BASE_FEATURE)
    assert order.index(StageId.BASE_FEATURE) < order.index(StageId.DIMENSION_ASSIGNMENT)
    # and it genuinely differs from presentation order
    assert order != list(STAGE_ORDER)


def test_execution_order_satisfies_every_declared_requirement():
    """The property that makes the orchestrator sound: by the time a stage runs,
    something has produced everything it declared."""
    order = execution_order(set(STAGE_SPECS))
    available: set[str] = {"source_doc"}
    for sid in order:
        spec_ = STAGE_SPECS[sid]
        missing = set(spec_.requires) - available
        assert not missing, f"{sid.value} runs before {sorted(missing)} exists"
        available |= set(spec_.produces)


def test_rerunning_drawing_understanding_invalidates_everything_downstream():
    affected = invalidation_set(StageId.DRAWING_UNDERSTANDING)
    assert affected == set(STAGE_SPECS) - {StageId.DRAWING_UNDERSTANDING}


def test_rerunning_the_last_stage_invalidates_nothing():
    assert invalidation_set(StageId.HITL) == set()


def test_invalidation_terminates_and_never_returns_the_stage_itself():
    for stage in STAGE_SPECS:
        assert stage not in invalidation_set(stage)


def test_rerun_plan_partitions_every_known_stage():
    completed = set(STAGE_SPECS)
    plan = rerun_plan(StageId.FEATURE_RECOGNITION, completed=completed)
    total = set(plan["rerun"]) | set(plan["replayed"]) | set(plan["skipped"])
    assert total == {s.value for s in STAGE_ORDER}
    assert "drawing_understanding" in plan["replayed"]
    assert plan["rerun"][0] == "feature_recognition"


def test_execution_order_follows_pipeline_order():
    got = execution_order({StageId.CAD_GENERATION, StageId.BASE_FEATURE, StageId.HITL})
    assert got == [StageId.BASE_FEATURE, StageId.CAD_GENERATION, StageId.HITL]


def test_every_stage_has_a_spec():
    assert set(STAGE_SPECS) == set(STAGE_ORDER)


# ── root-cause report ─────────────────────────────────────────────────────────

def _lookup(store: dict[str, dict]):
    return lambda sha: store.get(sha)


def test_root_cause_is_the_earliest_stage_that_lost_a_feature(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(WITH_FEATURES)
    with rec.stage(StageId.DIMENSION_ASSIGNMENT) as st:
        st.set_ir(BASE_IR)          # both features dropped here
    with rec.stage(StageId.CAD_GENERATION) as st:
        st.set_confidence(1.0, basis="emit ok")

    report = build_report(rec.trace)
    assert report.earliest_root_cause is StageId.DIMENSION_ASSIGNMENT
    finding = report.root_cause_finding
    assert finding.question is ReviewQuestion.INTENT_LOST
    assert finding.verdict is Verdict.CONFIRMED
    assert "Dimension Assignment" in report.overall_en


def test_missing_chamfer_is_attributed_to_feature_recognition(tmp_path):
    """The prompt's worked example: OCR says C5, no chamfer reaches the IR."""
    store: dict[str, dict] = {}
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        st.set_ir(BASE_IR)
    store[rec.trace.ir_versions[-1].sha256] = BASE_IR

    report = build_report(rec.trace, ocr_text="PLATE 120x80 t3.2  C5", ir_lookup=_lookup(store))
    assert report.earliest_root_cause is StageId.FEATURE_RECOGNITION
    assert report.root_cause_finding.code == "missing_chamfer"
    assert report.recommended_action.action is NextAction.RERUN_SELF


def test_a_carried_but_unrealised_feature_is_not_a_detection_failure(tmp_path):
    """ADR-0006: a chamfer carried as `proposed` was detected — the CAD gap is a
    realisation concern, not a root cause at Feature Recognition."""
    store: dict[str, dict] = {}
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        st.set_ir(WITH_FEATURES)
    store[rec.trace.ir_versions[-1].sha256] = WITH_FEATURES

    report = build_report(rec.trace, ocr_text="PLATE 120x80 C5", ir_lookup=_lookup(store))
    assert not [f for f in report.findings if f.code == "missing_chamfer"]


def test_ungrounded_dimension_is_flagged_as_invented(tmp_path):
    store: dict[str, dict] = {}
    invented = {
        **BASE_IR,
        "dimensions": [
            *BASE_IR["dimensions"],
            {"id": "guess_1", "kind": "linear", "value": 55.0, "source": "vlm"},
        ],
    }
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(BASE_IR)
    store[rec.trace.ir_versions[-1].sha256] = BASE_IR
    with rec.stage(StageId.DIMENSION_ASSIGNMENT) as st:
        st.set_ir(invented)
    store[rec.trace.ir_versions[-1].sha256] = invented

    report = build_report(rec.trace, ir_lookup=_lookup(store))
    finding = next(f for f in report.findings if f.question is ReviewQuestion.INFORMATION_INVENTED)
    assert finding.stage is StageId.DIMENSION_ASSIGNMENT
    assert finding.verdict is Verdict.CONFIRMED
    assert report.recommended_action.action is NextAction.ASK_OPERATOR


def test_ocr_sourced_dimension_is_not_invented(tmp_path):
    store: dict[str, dict] = {}
    grounded = {
        **BASE_IR,
        "dimensions": [*BASE_IR["dimensions"], {"id": "ocr_h", "kind": "linear", "value": 80.0, "source": "ocr"}],
    }
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(BASE_IR)
    store[rec.trace.ir_versions[-1].sha256] = BASE_IR
    with rec.stage(StageId.DIMENSION_ASSIGNMENT) as st:
        st.set_ir(grounded)
    store[rec.trace.ir_versions[-1].sha256] = grounded

    report = build_report(rec.trace, ir_lookup=_lookup(store))
    assert not [f for f in report.findings if f.question is ReviewQuestion.INFORMATION_INVENTED]


def test_downstream_failure_is_attributed_to_the_producing_stage(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(BASE_IR)
    rec.block(StageId.CAD_GENERATION, code="emit_failed", en="no solid op")

    report = build_report(rec.trace)
    downstream = [f for f in report.findings if f.question is ReviewQuestion.DOWNSTREAM_IMPOSSIBLE]
    assert downstream and downstream[0].stage is StageId.BASE_FEATURE


def test_clean_run_reports_no_root_cause(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(BASE_IR).set_confidence(0.99, basis="deterministic")
    with rec.stage(StageId.CAD_GENERATION) as st:
        st.set_confidence(1.0, basis="emit ok")

    report = build_report(rec.trace)
    assert report.earliest_root_cause is None
    assert report.recommended_action.action is NextAction.PROCEED


def test_operator_rejection_is_a_decision_not_a_loss(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        st.set_ir(WITH_FEATURES)
    with rec.stage(StageId.HITL, actor="operator:kunio") as st:
        st.set_ir(BASE_IR)

    report = build_report(rec.trace)
    assert not [f for f in report.findings if f.question is ReviewQuestion.INTENT_LOST]


def test_parity_disagreement_is_confirmed_at_its_own_stage(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.MECHANICAL_REVIEW) as st:
        st.warn("feature_count_underfit", severity="error", en="fewer features than OCR implies")
    report = build_report(rec.trace)
    assert report.earliest_root_cause is StageId.MECHANICAL_REVIEW
    assert report.root_cause_finding.question is ReviewQuestion.DRAWING_MISUNDERSTOOD


# ── infrastructure vs engineering (the live-run defect) ───────────────────────

def test_a_dead_dependency_is_never_an_engineering_root_cause(tmp_path):
    """Regression for the first live corpus run: the OCR sidecar was down, and
    the report blamed Feature Recognition — sending someone to rewrite a stage
    that had been handed zero characters of text."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.DRAWING_UNDERSTANDING) as st:
        st.set_status(StageStatus.DEGRADED)
        st.set_confidence(0.0, basis="read_pages / expected_pages")
        st.warn("ingest_degraded", severity="warn", en="ingest sidecar unreachable")
        st.warn("source_pages_unread", severity="error", en="0 of 1 pages read")
    with rec.stage(StageId.FEATURE_RECOGNITION) as st:
        st.set_status(StageStatus.FAIL)
        st.warn("vision_request_failed: 501 ", severity="error", en="no VLM")

    report = build_report(rec.trace)
    assert report.earliest_root_cause is None
    assert report.blocked_by_infrastructure is StageId.DRAWING_UNDERSTANDING
    assert report.recommended_action.action is NextAction.ESCALATE
    assert "Restore the dependency" in report.recommended_action.rationale_en
    assert len(report.infrastructure_faults) == 2


def test_a_starved_stage_outranks_a_later_hard_failure(tmp_path):
    """Status alone ranked a `degraded` stage below a later `fail`. A stage that
    produced NOTHING (confidence 0.00) is the earlier, truer fault."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.DRAWING_UNDERSTANDING) as st:
        st.set_status(StageStatus.DEGRADED)
        st.set_confidence(0.0, basis="read_pages / expected_pages")
    with rec.stage(StageId.CAD_GENERATION) as st:
        st.set_status(StageStatus.FAIL)

    report = build_report(rec.trace)
    assert report.blocked_by_infrastructure is StageId.DRAWING_UNDERSTANDING
    assert report.earliest_root_cause is None


def test_engineering_findings_below_an_outage_are_demoted_not_dropped(tmp_path):
    """They stay visible — hiding them would lose real signal — but they can
    never be selected as root cause, because the stage never got fair input."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.DRAWING_UNDERSTANDING) as st:
        st.set_status(StageStatus.DEGRADED)
        st.warn("ingest_degraded", severity="warn", en="sidecar down")
    with rec.stage(StageId.MECHANICAL_REVIEW) as st:
        st.warn("feature_count_underfit", severity="error", en="fewer features than OCR implies")

    report = build_report(rec.trace)
    demoted = [f for f in report.findings if f.code == "parity_disagreement"]
    assert demoted and demoted[0].fault_class is FaultClass.CASCADE
    assert report.earliest_root_cause is None


def test_a_healthy_run_still_attributes_engineering_errors(tmp_path):
    """No regression: without an outage, a real engineering fault is still named."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.BASE_FEATURE) as st:
        st.set_ir(WITH_FEATURES)
    with rec.stage(StageId.DIMENSION_ASSIGNMENT) as st:
        st.set_ir(BASE_IR)          # drops both features — a genuine loss

    report = build_report(rec.trace)
    assert report.blocked_by_infrastructure is None
    assert report.earliest_root_cause is StageId.DIMENSION_ASSIGNMENT
    assert report.root_cause_finding.fault_class is FaultClass.ENGINEERING


@pytest.mark.parametrize("code", [
    "ingest_degraded", "qa_unavailable", "vision_request_failed: 501 ",
    "pipeline_timeout", "preview_unavailable", "ECONNREFUSED",
    "upstream service returned 503",
])
def test_infrastructure_codes_are_recognised(code):
    assert is_infrastructure_code(code)


@pytest.mark.parametrize("code", [
    "feature_count_underfit", "bend_geometry", "missing_chamfer",
    "elements_removed", "ungrounded_dimension", "",
])
def test_engineering_codes_are_not_mistaken_for_infrastructure(code):
    assert not is_infrastructure_code(code)


# ── UI projection ─────────────────────────────────────────────────────────────

def test_stage_ladder_is_ordered_and_carries_the_basis(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.CAD_GENERATION) as st:
        st.set_confidence(1.0, basis="artifacts present")
    with rec.stage(StageId.DRAWING_UNDERSTANDING) as st:
        st.set_confidence(0.5, basis="read_pages/expected_pages")

    rows = stage_ladder(rec.trace)
    assert [r["stage"] for r in rows] == ["drawing_understanding", "cad_generation"]
    assert rows[0]["confidence_basis"] == "read_pages/expected_pages"


def test_public_summary_keeps_stages_but_trims_bulky_output(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    with rec.stage(StageId.DRAWING_UNDERSTANDING) as st:
        st.set_output(blob={"pages": ["x" * 900]}, lane="pixelrag")
    public = rec.trace.to_public(verbosity="summary")
    summary = public["stages"][0]["output"]["summary"]
    assert summary["lane"] == "pixelrag"
    assert "blob" not in summary
    assert rec.trace.to_public(verbosity="full")["stages"][0]["output"]["summary"]["blob"]


def test_trace_model_round_trips_through_json():
    trace = EngineeringTrace(job_id="j1")
    trace.stages.append(StageTrace(stage=StageId.HITL, confidence=1.0, confidence_basis="operator"))
    again = EngineeringTrace.model_validate(json.loads(json.dumps(trace.model_dump(mode="json"))))
    assert again.latest(StageId.HITL).confidence == 1.0
