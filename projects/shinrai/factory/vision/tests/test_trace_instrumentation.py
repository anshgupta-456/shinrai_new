"""Pipeline A instrumentation — the trace must be write-only.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

ADR-0007's first rule: no gate reads the trace, so tracing ON and tracing OFF
must produce byte-identical geometry. These tests run the real deterministic
Pipeline A (no VLM, no sidecars) both ways and compare.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from factory_kernel.trace import StageId, StageStatus
from factory_kernel.trace_store import NullRecorder, TraceRecorder
from pipeline_a import run_pipeline_a

OCR = "PLATE 120mm x 80mm  t=10  4-φ7"
PAYLOAD = {"chunks": [{"content": OCR}], "regions": [], "metadata": {}}
DRAWING = Path("plate.pdf")   # never opened: the deterministic lane parses OCR text


def _run(recorder):
    return asyncio.run(
        run_pipeline_a(DRAWING, ocr_text=OCR, payload=PAYLOAD, recorder=recorder)
    )


def _ir_json(result) -> str | None:
    if result.validation.ir is None:
        return None
    return json.dumps(result.validation.ir.model_dump(), sort_keys=True, default=str)


def test_tracing_does_not_change_the_geometry(tmp_path):
    """The load-bearing invariant: observability is write-only."""
    untraced = _run(NullRecorder())
    traced = _run(TraceRecorder(tmp_path, job_id="j1"))

    assert _ir_json(untraced) == _ir_json(traced)
    assert untraced.confidence == traced.confidence
    assert untraced.validation.ok == traced.validation.ok
    assert [c.code for c in untraced.validation.clarify] == [
        c.code for c in traced.validation.clarify
    ]


def test_deterministic_lane_records_its_stages(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    _run(rec)
    recorded = {st.stage for st in rec.trace.stages}

    # Every stage the deterministic lane genuinely owns must be attributable.
    assert StageId.FEATURE_RECOGNITION in recorded
    assert StageId.RELATIONSHIP_CONSTRAINT in recorded
    assert StageId.CAD_PLANNING in recorded
    # Drawing understanding + mechanical understanding belong to the caller
    # (factory_pipeline), so Pipeline A alone must not claim them.
    assert StageId.DRAWING_UNDERSTANDING not in recorded
    assert StageId.MECHANICAL_UNDERSTANDING not in recorded


def test_every_reported_confidence_states_its_basis(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    _run(rec)
    for st in rec.trace.stages:
        if st.confidence is not None:
            assert st.confidence_basis.strip(), f"{st.stage.value} reported a bare confidence"


def test_stages_are_timed(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    _run(rec)
    assert all(st.ended_at for st in rec.trace.stages)
    assert rec.trace.total_duration_ms() >= 0.0


def test_ir_versions_are_ordered_and_attributed(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    _run(rec)
    versions = rec.trace.ir_versions
    if not versions:
        return  # the drawing was blocked before any IR was built — still valid
    assert [v.version for v in versions] == list(range(1, len(versions) + 1))
    for v in versions:
        assert v.stage in {st.stage for st in rec.trace.stages}
        assert v.sha256


def test_a_blocked_workspace_is_recorded_as_blocked_not_failed(tmp_path):
    """An unresolved manufacturing constraint is fail-closed, not a crash — the
    trace must distinguish them so root cause does not blame the wrong stage."""
    rec = TraceRecorder(tmp_path, job_id="j1")
    asyncio.run(
        run_pipeline_a(
            DRAWING,
            ocr_text="see sheet 2",           # nothing resolvable
            payload={"chunks": [], "regions": [], "metadata": {}},
            recorder=rec,
        )
    )
    planning = rec.trace.latest(StageId.CAD_PLANNING)
    assert planning is not None
    assert planning.status is StageStatus.BLOCKED
    assert planning.next_action.value == "ask_operator"
    assert [w.code for w in planning.warnings if w.severity == "error"]
    assert planning.error is None      # blocked by a gate, not by an exception


def test_unread_pages_block_planning_with_their_own_code(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    asyncio.run(
        run_pipeline_a(
            DRAWING,
            ocr_text="PLATE 120mm x 80mm t=10 4-φ7",
            payload={
                "chunks": [{"content": OCR}],
                "regions": [],
                # page 2 was never read — the ledger the caller established
                "metadata": {"source_pages": {"read_pages": [1], "expected_pages": 2}},
            },
            vision_images=[Path("p1.png"), Path("p2.png")],
            recorder=rec,
        )
    )
    planning = rec.trace.latest(StageId.CAD_PLANNING)
    assert planning is not None and planning.status is StageStatus.BLOCKED
    assert "source_pages_unread" in [w.code for w in planning.warnings]
    assert planning.understanding["task_understood"] is False


def test_photo_input_blocks_feature_recognition(tmp_path):
    rec = TraceRecorder(tmp_path, job_id="j1")
    asyncio.run(
        run_pipeline_a(
            Path("snap.jpg"),
            ocr_text="",
            payload={"chunks": [], "regions": []},
            recorder=rec,
        )
    )
    entry = rec.trace.latest(StageId.FEATURE_RECOGNITION)
    assert entry is not None and entry.status is StageStatus.BLOCKED
    assert "photo_input" in [w.code for w in entry.warnings]


def test_null_recorder_writes_nothing_to_disk(tmp_path):
    _run(NullRecorder())
    assert not list(tmp_path.iterdir())


def test_a_missing_opencv_is_reported_rather_than_silently_survived(tmp_path, monkeypatch):
    """A dead CV lane must leave a mark in the trace.

    Without OpenCV, circular features come from OCR callouts alone — a hole that
    is drawn but not called out is unrecoverable. That is a real recall ceiling,
    and it used to produce no signal whatsoever: the detectors returned
    ``available=False`` and every consumer treated it as "no circles found",
    which is what a hole-free drawing also looks like.
    """
    from engineering_parser import circles

    monkeypatch.setattr(circles, "cv2", None)
    monkeypatch.setattr(circles, "CV_IMPORT_ERROR", "ImportError: No module named 'cv2'")

    rec = TraceRecorder(tmp_path, job_id="j1")
    _run(rec)

    entry = rec.trace.latest(StageId.FEATURE_RECOGNITION)
    assert entry is not None
    assert "opencv_missing" in [w.code for w in entry.warnings]
    assert entry.output.summary["cv_backend_available"] is False


def test_a_present_opencv_raises_no_warning(tmp_path, monkeypatch):
    """The converse — the warning must not cry wolf on a correctly built image."""
    from engineering_parser import circles, geometry_cv

    monkeypatch.setattr(circles, "cv2", object())
    monkeypatch.setattr(geometry_cv, "cv2", object())

    rec = TraceRecorder(tmp_path, job_id="j1")
    _run(rec)

    entry = rec.trace.latest(StageId.FEATURE_RECOGNITION)
    assert entry is not None
    assert "opencv_missing" not in [w.code for w in entry.warnings]
    assert entry.output.summary["cv_backend_available"] is True


def test_missing_opencv_is_not_classified_as_an_infrastructure_outage():
    """Load-bearing naming guard — do not "fix" this code to ``*_unavailable``.

    ``is_infrastructure_code()`` treats that suffix as a failed dependency, and a
    single infrastructure finding blanks the engineering root cause for the WHOLE
    run (``_earliest_root_cause`` returns None, downstream findings demote to
    CASCADE). Since OpenCV is currently absent on every deploy, renaming this
    would suppress root-cause analysis on every job — and it would be wrong
    anyway: the stage was not starved, only narrowed.
    """
    from factory_kernel.trace_report import is_infrastructure_code

    assert not is_infrastructure_code("opencv_missing")
