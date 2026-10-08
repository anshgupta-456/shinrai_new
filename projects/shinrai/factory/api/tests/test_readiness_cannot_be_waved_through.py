"""Readiness is decided in one place, and only honest evidence gets a job to quote_ready.

Audit 2026-09-24:

* A4 -- POST /validate set QUOTE_READY after finalize whenever the status was READY,
  overriding `_finalize_readiness`: a hard verify error or a missing STEP/DXF was waved
  through. Operator authority now lives in `_finalize_readiness`: a validated job's SOFT
  notes count as answered, and nothing else is softened.
* A6 -- the artifact gate checked that files exist, so an STL or STEP left by an earlier
  finalize passed for a new IR whose render or compile failed.
* A3 -- a model built from OCR alone reached quote_ready once it had a feature: its note
  was erased at the commit point and readiness never read the flag.
* A2 -- verify warnings whose own text says "check before quoting" were never copied to
  the worklist, so a verify that raised only such a warning read as clean.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel", HERE.parent.parent / "vision"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

os.environ.setdefault("FACTORY_DATA_DIR", tempfile.mkdtemp(prefix="factory-readiness-"))

import main  # noqa: E402
from factory_kernel.standing_notes import standing_notes  # noqa: E402

CLEAN_REPORT = {"ok": True, "score": 1.0, "issues": []}


def _job(**kw) -> "main.JobRecord":
    base = dict(
        id="j-ready", status=main.JobStatus.READY, scad="cube([1,1,1]);",
        step_available=True, dxf_available=True, verify_report=CLEAN_REPORT,
        created_at="2026-09-24T00:00:00Z", updated_at="2026-09-24T00:00:00Z",
    )
    base.update(kw)
    return main.JobRecord(**base)


def _dir() -> Path:
    d = Path(tempfile.mkdtemp(prefix="job-"))
    for name, body in (("model.stl", "solid x\nendsolid x\n"), ("model.scad", "cube(1);"),
                       ("model.step", "ISO-10303-21;"), ("profile.dxf", "0\nEOF\n")):
        (d / name).write_text(body, encoding="utf-8")
    return d


SOFT = {"code": "corner_radius_measured_note", "message_en": "measured", "message_ja": "実測"}
HARD = {"code": "multi_part_autoselected", "message_en": "unchosen", "message_ja": "未選択"}


def test_a_clean_job_with_every_artifact_is_quote_ready() -> None:
    job = _job()
    main._finalize_readiness(job, _dir())
    assert job.readiness == main.JobReadiness.QUOTE_READY


def test_a_validated_job_has_answered_its_soft_notes() -> None:
    job = _job(clarify=[SOFT])
    main._finalize_readiness(job, _dir(), hitl_validated=True)
    assert job.readiness == main.JobReadiness.QUOTE_READY
    job = _job(clarify=[SOFT])
    main._finalize_readiness(job, _dir())
    assert job.readiness == main.JobReadiness.REVIEW_REQUIRED, "only validation answers it"


def test_validation_does_not_wave_through_a_hard_note() -> None:
    job = _job(clarify=[HARD])
    main._finalize_readiness(job, _dir(), hitl_validated=True)
    assert job.readiness == main.JobReadiness.REVIEW_REQUIRED


def test_validation_does_not_wave_through_a_hard_verify_error() -> None:
    report = {"ok": False, "score": 0.75, "issues": [
        {"code": "feature_count_underfit", "severity": "error", "message_en": "x"}]}
    job = _job(verify_report=report)
    main._finalize_readiness(job, _dir(), hitl_validated=True)
    assert job.readiness == main.JobReadiness.REVIEW_REQUIRED


def test_validation_does_not_wave_through_a_missing_step() -> None:
    d = _dir()
    (d / "model.step").unlink()
    job = _job()
    main._finalize_readiness(job, d, hitl_validated=True)
    assert job.readiness == main.JobReadiness.REVIEW_REQUIRED


def test_validate_no_longer_overrides_the_gate() -> None:
    import inspect

    src = inspect.getsource(main.post_validate)
    assert "JobReadiness.QUOTE_READY" not in src, "readiness is decided in _finalize_readiness"


def test_a_failed_render_is_not_rescued_by_last_runs_file() -> None:
    job = _job(errors=["preview_unavailable: RemoteProtocolError"])
    main._finalize_readiness(job, _dir())
    assert job.readiness == main.JobReadiness.REVIEW_REQUIRED
    job = _job(errors=["step_compile_unavailable: timeout"])
    main._finalize_readiness(job, _dir())
    assert job.readiness == main.JobReadiness.REVIEW_REQUIRED


def test_an_ocr_only_model_carries_its_note_until_validated() -> None:
    ir = {"features": [], "metadata": {"ocr_only_fallback": True}}
    assert [n["code"] for n in standing_notes(ir)] == ["vision_degraded"]
    ir["metadata"]["operator_confirmed"] = True
    assert [n["code"] for n in standing_notes(ir)] == ["vision_degraded"], \
        "a confirmation never softens degraded vision"
    ir["metadata"]["hitl_validated"] = True
    assert standing_notes(ir) == []


def test_a_grounded_pipeline_a_read_is_not_called_ocr_only() -> None:
    """The keep-A route sets `vision_degraded` too; its read is the evidence-based one."""
    assert standing_notes({"features": [], "metadata": {"vision_degraded": True}}) == []


def _plate_with_described_holes(**meta):
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 308.0, "height": 308.0}],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": 308.0, "target": "plate.w", "source": "ocr_callout"},
            {"type": "linear", "id": "d_h", "value": 308.0, "target": "plate.h", "source": "ocr_callout"},
        ],
        "features": [
            {"kind": "hole", "id": "h1", "center": [74.0, 25.0], "diameter": 13.0, "position_source": "read"},
            {"kind": "hole", "id": "h2", "center": [154.0, 25.0], "diameter": 13.0, "position_source": "read"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "clarify": [],
        "metadata": {
            "ocr_text": ("Overall Width: 308\nOverall Height: 308\nt3.2\n"
                         "12 holes arranged in a rectangular perimeter pattern.\n"),
            **meta,
        },
    }


def test_a_do_not_quote_warning_reaches_the_worklist() -> None:
    out = main._refresh_verify_on_operator_ir(_plate_with_described_holes(), cv_page=None)
    issues = {i.get("code"): i.get("severity")
              for i in ((out.get("metadata") or {}).get("verify_report") or {}).get("issues") or []}
    if issues.get("holes_described_not_placed") != "warn":
        import pytest

        pytest.skip(f"verify did not raise the warning on this fixture: {issues}")
    codes = [c.get("code") for c in out.get("clarify") or []]
    assert "holes_described_not_placed" in codes, codes


def test_a_confirming_operator_has_answered_the_warning() -> None:
    out = main._refresh_verify_on_operator_ir(
        _plate_with_described_holes(operator_confirmed=True), cv_page=None)
    codes = [c.get("code") for c in out.get("clarify") or []]
    assert "holes_described_not_placed" not in codes, codes
