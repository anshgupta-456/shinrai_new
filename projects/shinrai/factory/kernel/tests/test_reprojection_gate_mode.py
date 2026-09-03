"""§6's threshold is uncalibrated, so the gate calibrates before it blocks.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

``MIN_VIEW_IOU = 0.85`` was chosen against one near-miss, not measured, and the plan's
own instruction is to calibrate it on the corpus first. So the check RUNS and is
RECORDED on every job — ``verify_report.reprojection`` stops being null — but until
``FACTORY_REPROJECTION_GATE=hard`` a mismatch is a warning the operator sees, not a
block. Two consumers key on the issue CODE alone (the API's quote-critical set, and
``clarify_policy.is_hard`` which treats unknown codes as hard), which is why advisory
mode uses a DIFFERENT code rather than the same code softened.
"""
from __future__ import annotations

import pytest

from factory_kernel.clarify_policy import is_hard
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.reproject import ReprojectionReport, ViewScore
from factory_kernel.verify import reprojection_gate_mode, verify_sketch_ir


def _plate():
    parsed = parse_sketch_ir({
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 60}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6.0}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def _mismatch() -> ReprojectionReport:
    return ReprojectionReport(
        scores=[ViewScore(view="front", iou=0.61, projected_dims=(100.0, 60.0), ok=False,
                          note="silhouette IoU 0.61 < 0.85")]
    )


def _match() -> ReprojectionReport:
    return ReprojectionReport(
        scores=[ViewScore(view="front", iou=0.97, projected_dims=(100.0, 60.0), ok=True)]
    )


def test_the_default_is_advisory(monkeypatch) -> None:
    monkeypatch.delenv("FACTORY_REPROJECTION_GATE", raising=False)
    assert reprojection_gate_mode() == "advisory"


def test_advisory_records_the_report_and_warns_without_blocking(monkeypatch) -> None:
    monkeypatch.delenv("FACTORY_REPROJECTION_GATE", raising=False)
    report = verify_sketch_ir(_plate(), ocr_text="", reprojection=_mismatch())
    assert report.reprojection is not None
    assert report.reprojection["ok"] is False
    assert report.reprojection["min_iou"] == 0.61
    issue = next(i for i in report.issues if i.code.startswith("reprojection"))
    assert issue.code == "reprojection_mismatch_advisory"
    assert issue.severity == "warn"
    assert report.ok, "an advisory finding must not fail verification"


def test_the_advisory_code_is_not_a_hard_clarify(monkeypatch) -> None:
    monkeypatch.delenv("FACTORY_REPROJECTION_GATE", raising=False)
    assert not is_hard("reprojection_mismatch_advisory")
    assert is_hard("reprojection_mismatch")


def test_hard_mode_blocks_with_the_quote_critical_code(monkeypatch) -> None:
    monkeypatch.setenv("FACTORY_REPROJECTION_GATE", "hard")
    report = verify_sketch_ir(_plate(), ocr_text="", reprojection=_mismatch())
    issue = next(i for i in report.issues if i.code.startswith("reprojection"))
    assert issue.code == "reprojection_mismatch"
    assert issue.severity == "error"
    assert not report.ok


def test_a_match_is_recorded_and_raises_nothing_in_either_mode(monkeypatch) -> None:
    for mode in ("advisory", "hard"):
        monkeypatch.setenv("FACTORY_REPROJECTION_GATE", mode)
        report = verify_sketch_ir(_plate(), ocr_text="", reprojection=_match())
        assert report.reprojection is not None and report.reprojection["ok"] is True
        assert not any(i.code.startswith("reprojection") for i in report.issues)


def test_no_report_means_not_checked_in_either_mode(monkeypatch) -> None:
    for mode in ("advisory", "hard"):
        monkeypatch.setenv("FACTORY_REPROJECTION_GATE", mode)
        report = verify_sketch_ir(_plate(), ocr_text="", reprojection=None)
        assert report.reprojection is None
        assert not any(i.code.startswith("reprojection") for i in report.issues)
