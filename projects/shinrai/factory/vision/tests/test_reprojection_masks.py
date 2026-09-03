"""The page mask is comparable to the model's projection by construction, and its
absence is "not checked", never "failed".

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The drawings here are synthesised — a framed sheet with one drawn part outline — so the
expected IoU is known rather than eyeballed. The two numbers that matter are the ones
from the measured defect: a 495 x 660 solid against its own drawing must score high, and
a 991 x 911 solid against that SAME drawing must score below the gate, because that is
the exact failure ``verify_report.reprojection = null`` was hiding.
"""
from __future__ import annotations

from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

import reprojection_masks as rm  # noqa: E402
from factory_kernel.ir import parse_sketch_ir  # noqa: E402
from factory_kernel.reproject import MIN_VIEW_IOU  # noqa: E402


def _sheet(tmp_path: Path, part_w: int, part_h: int, *, name: str = "sheet.png") -> Path:
    """An A-size-ish white page with a ruled border and ONE rectangular part outline."""
    page = np.full((1200, 1600), 255, dtype=np.uint8)
    cv2.rectangle(page, (20, 20), (1579, 1179), 0, 3)              # the sheet frame
    x0, y0 = 800 - part_w // 2, 600 - part_h // 2
    cv2.rectangle(page, (x0, y0), (x0 + part_w, y0 + part_h), 0, 4)  # the part
    out = tmp_path / name
    cv2.imwrite(str(out), page)
    return out


def _plate(w: float, h: float):
    parsed = parse_sketch_ir({
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6.0}],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def test_the_true_part_scores_high_against_its_own_drawing(tmp_path: Path) -> None:
    page = _sheet(tmp_path, 495, 660)
    mask = rm.front_mask_from_page(page)
    assert mask is not None
    assert rm.score_front(_plate(495, 660), mask) >= 0.9


def test_the_measured_wrong_plate_scores_below_the_gate(tmp_path: Path) -> None:
    """991 x 911 on a drawing of 495 x 660 — every numeric gate passed it; the silhouette
    cannot, at any threshold in the plausible range."""
    page = _sheet(tmp_path, 495, 660)
    mask = rm.front_mask_from_page(page)
    assert mask is not None
    iou = rm.score_front(_plate(991, 911), mask)
    assert iou < MIN_VIEW_IOU
    assert iou < 0.8


def test_the_report_is_none_when_there_is_no_page(tmp_path: Path) -> None:
    assert rm.front_mask_from_page(None) is None
    assert rm.front_mask_from_page(tmp_path / "missing.png") is None
    assert rm.reprojection_report(_plate(495, 660), None) is None
    assert rm.build_view_scorer(None) is None


def test_an_unreadable_page_is_not_checked_rather_than_failed(tmp_path: Path) -> None:
    """The characterization harness writes a stub PNG that cv2 cannot decode. That must
    produce NO report, because an empty one reads as a mismatch."""
    stub = tmp_path / "stub.png"
    stub.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    assert rm.front_mask_from_page(stub) is None
    assert rm.reprojection_report(_plate(10, 10), stub) is None


def test_the_report_carries_one_front_view_and_agrees_with_score_front(tmp_path: Path) -> None:
    page = _sheet(tmp_path, 495, 660)
    report = rm.reprojection_report(_plate(495, 660), page)
    assert report is not None and report.available
    assert [s.view for s in report.scores] == ["front"]
    assert report.ok
    mask = rm.front_mask_from_page(page)
    assert abs(report.scores[0].iou - rm.score_front(_plate(495, 660), mask)) < 1e-9


def test_the_scorer_prefers_the_edge_that_matches_the_ink(tmp_path: Path) -> None:
    page = _sheet(tmp_path, 495, 660)
    scorer = rm.build_view_scorer(page)
    assert scorer is not None
    assert scorer(_plate(495, 660)) > scorer(_plate(991, 660))
    assert scorer(_plate(495, 660)) > scorer(_plate(495, 911))


def test_orientation_is_not_mirrored(tmp_path: Path) -> None:
    """A tall part and a wide part must not be confused by the y-flip: each matches its
    own drawing better than the other's."""
    tall = _sheet(tmp_path, 300, 900, name="tall.png")
    wide = _sheet(tmp_path, 900, 300, name="wide.png")
    tall_mask = rm.front_mask_from_page(tall)
    wide_mask = rm.front_mask_from_page(wide)
    assert tall_mask is not None and wide_mask is not None
    assert rm.score_front(_plate(300, 900), tall_mask) > rm.score_front(_plate(300, 900), wide_mask)
    assert rm.score_front(_plate(900, 300), wide_mask) > rm.score_front(_plate(900, 300), tall_mask)


def test_the_mask_is_cached_per_file_content(tmp_path: Path) -> None:
    page = _sheet(tmp_path, 495, 660)
    first = rm.front_mask_from_page(page)
    second = rm.front_mask_from_page(page)
    assert first is second, "the CV pass must not run twice for one unchanged page"
