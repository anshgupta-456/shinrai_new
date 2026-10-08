"""A guess the pipeline flagged is still flagged after the API commit point.

Audit 2026-09-24, finding A1. `_refresh_verify_on_operator_ir` rebuilds the clarify list
from `standing_notes` plus verify errors -- for the pipeline's own first finalize too, not
only for operator submissions -- and every note that existed only as text was erased
there. The 80 x 80 flange of 2026-09-12 (holes laid out on a midline, shipped
`quote_ready`) is the laid-out-holes case, and `stamp_complexity_clarify` had already
been fixed for it; the fix was undone at this hand-off.

Also pinned: a note on the IR used to make `parse_sketch_ir` report not-ok, and the
refresh returned before verifying -- so the jobs that carried a note were the ones that
reached readiness with no verify report at all.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel", HERE.parent.parent / "vision"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import main  # noqa: E402


def _flange(*, position_source: str = "midline_default", **meta):
    """80 x 80 plate, `4-φ9`, four holes on the midline -- counted right, placed by us."""
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 80.0, "height": 80.0}],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": 80.0, "target": "plate.w", "source": "ocr_callout"},
            {"type": "linear", "id": "d_h", "value": 80.0, "target": "plate.h", "source": "ocr_callout"},
        ],
        "features": [
            {"kind": "hole", "id": f"h{i}", "center": [16.0 * i, 40.0], "diameter": 9.0,
             "position_source": position_source}
            for i in range(1, 5)
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        # What the pipeline raised -- the reset throws this text away either way.
        "clarify": [{"code": "hole_position", "message_en": "laid out", "message_ja": "仮配置"}],
        "metadata": {
            "ocr_text": "Overall Width: 80\nOverall Height: 80\n4-φ9\nt=3.2\n",
            "verify_report": {"ok": True, "score": 1.0, "issues": []},
            **meta,
        },
    }


def _codes(ir: dict) -> list[str]:
    return [str(c.get("code")) for c in (ir.get("clarify") or [])]


def test_laid_out_holes_keep_their_note_through_the_commit() -> None:
    out = main._refresh_verify_on_operator_ir(_flange(), cv_page=None)
    assert "hole_position" in _codes(out), _codes(out)


def test_located_holes_carry_no_note() -> None:
    out = main._refresh_verify_on_operator_ir(_flange(position_source="read"), cv_page=None)
    assert "hole_position" not in _codes(out), _codes(out)


def test_a_job_with_a_note_is_still_verified_at_the_commit() -> None:
    out = main._refresh_verify_on_operator_ir(_flange(), cv_page=None)
    report = (out.get("metadata") or {}).get("verify_report")
    assert isinstance(report, dict) and "ok" in report, "the refresh skipped verify"


def test_the_pipelines_hard_decisions_survive_too() -> None:
    out = main._refresh_verify_on_operator_ir(
        _flange(position_source="read",
                gauge_unread={"proposed": 3.0, "used": 3.2},
                multi_part_autoselected=True,
                pcd_inferred={"how": "0.8od", "pcd": 64.0}),
        cv_page=None,
    )
    codes = _codes(out)
    for code in ("gauge_unread", "multi_part_autoselected", "pcd_inferred"):
        assert code in codes, codes


def test_a_confirming_operator_answers_the_confirm_notes_but_not_the_part_choice() -> None:
    out = main._refresh_verify_on_operator_ir(
        _flange(gauge_unread={"proposed": 3.0, "used": 3.2},
                multi_part_autoselected=True, operator_confirmed=True),
        cv_page=None,
    )
    codes = _codes(out)
    assert "hole_position" not in codes and "gauge_unread" not in codes, codes
    assert "multi_part_autoselected" in codes, codes


def _flat_on_a_bend_sheet(**meta):
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 500.0, "height": 120.0}],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": 500.0, "target": "plate.w", "source": "ocr_callout"},
            {"type": "linear", "id": "d_h", "value": 120.0, "target": "plate.h", "source": "ocr_callout"},
        ],
        "features": [
            {"kind": "hole", "id": f"h{i}", "center": [100.0 * i, 60.0], "diameter": 9.0,
             "position_source": "read"}
            for i in range(1, 4)
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "clarify": [],
        "metadata": {
            "ocr_text": "L曲げ t3.2\nℓ=500\nOverall Width: 500\nOverall Height: 120\n3-φ9\n",
            "cv_circle_count": 3,
            **meta,
        },
    }


def test_a_confirmed_flat_blank_is_not_rebuilt_as_a_bend() -> None:
    """Audit E2: the commit-point bend repair replaced a flat blank the operator had
    confirmed, although the repair block below it leaves a confirmed IR alone."""
    out = main._refresh_verify_on_operator_ir(
        _flat_on_a_bend_sheet(operator_confirmed=True), cv_page=None)
    assert not any(o.get("kind") == "sheet_bend" for o in out.get("ops") or [])
    assert len([f for f in out.get("features") or [] if f.get("kind") == "hole"]) == 3


def test_a_bend_rebuild_that_would_lose_the_holes_is_not_accepted() -> None:
    """Audit E2: the commit-point bend repair is kept only when it verifies BETTER. An L
    rebuilt without the three holes the sheet calls out (`3-φ9`) does not, so the flat
    model and its holes stay, the same answer the pipeline's own repair loop gives."""
    out = main._refresh_verify_on_operator_ir(_flat_on_a_bend_sheet(), cv_page=None)
    assert not any(o.get("kind") == "sheet_bend" for o in out.get("ops") or [])
    assert len([f for f in out.get("features") or [] if f.get("kind") == "hole"]) == 3


def test_an_accepted_bend_rebuild_keeps_the_flat_records_underneath() -> None:
    ir = _flat_on_a_bend_sheet()
    ir["features"] = []
    # The legs are STATED: an L is built only from legs the text gives (see
    # kernel/tests/test_hole_sizes_are_not_legs.py), and `ℓ=500` is the bar's length.
    ir["metadata"]["ocr_text"] = (
        "L曲げ t3.2\nℓ=500\nOverall Length: 120 mm\nOverall Height: 60 mm\n"
    )
    out = main._refresh_verify_on_operator_ir(ir, cv_page=None)
    if not any(o.get("kind") == "sheet_bend" for o in out.get("ops") or []):
        import pytest

        pytest.skip("the bend repair did not verify better on this fixture")
    assert (out.get("metadata") or {}).get("cv_circle_count") == 3, \
        "the flat IR's record was kept underneath the rebuilt L"


def test_the_commit_verify_reads_the_whole_text() -> None:
    """Audit A5: a callout past the 4000-character cap still reaches the final verify."""
    ir = _flange(position_source="read")
    ir["features"] = ir["features"][:2]                       # two modelled
    head = "Overall Width: 80\nOverall Height: 80\nt=3.2\n" + ("doc lane prose " * 300)
    full = head + "\n6-φ9\n"
    ir["metadata"]["ocr_text"] = full[:4000]
    ir["metadata"]["ocr_text_full"] = full
    out = main._refresh_verify_on_operator_ir(ir, cv_page=None)
    codes = [i.get("code") for i in (out["metadata"]["verify_report"] or {}).get("issues") or []]
    assert "feature_count_underfit" in codes, codes
    del ir["metadata"]["ocr_text_full"]
    out = main._refresh_verify_on_operator_ir(ir, cv_page=None)
    codes = [i.get("code") for i in (out["metadata"]["verify_report"] or {}).get("issues") or []]
    assert "feature_count_underfit" not in codes, "the truncated text hides the callout"
