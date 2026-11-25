"""A sheet ruled into panels is read one part per panel.

MEASURED 2026-10-21 on a customer sheet: a a strip, a a strip and a 420 x 507
bent plate, side by side and divided by two full-height vertical rules. The contour splitter
(`detect_parts_on_page`) found no peers -- three parts of unlike size and aspect are not
peers -- so the whole sheet was read as ONE part from garbled text and came back as an L-shaped
solid (a 228 mm leg from the date `2/28`, a 23 mm gauge from `2.3`) that matched none of them.

The hard half of the test is the NEGATIVE: a tall strip's own edges are as long as a rule, and
must not be mistaken for one.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

HERE = Path(__file__).resolve().parent
for p in (HERE.parent, HERE.parent.parent / "kernel"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import factory_pipeline as FP  # noqa: E402
from engineering_parser.geometry_cv import detect_panels_on_page  # noqa: E402

H, W = 1200, 1700


def _page() -> "np.ndarray":
    return np.full((H, W), 255, dtype=np.uint8)


def _ruled_sheet(tmp_path: Path, *, rules: bool = True) -> Path:
    page = _page()
    # three unlike parts: a thin tall strip, a slightly wider strip, a big plate
    cv2.rectangle(page, (200, 300), (240, 900), 0, 3)        # strip, 600 px tall = 0.5 of the page
    cv2.rectangle(page, (700, 300), (770, 900), 0, 3)        # wider strip
    cv2.rectangle(page, (1180, 350), (1600, 900), 0, 3)      # plate
    for x, y in ((220, 400), (220, 600), (735, 400), (735, 700), (1300, 500)):
        cv2.circle(page, (x, y), 8, 0, 2)                    # a few holes so each panel has content
    cv2.putText(page, "SS2.3t 4pcs", (150, 230), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 0, 3)
    cv2.putText(page, "SS2.3t bend", (1150, 230), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 0, 3)
    if rules:
        cv2.line(page, (550, 150), (550, 1050), 0, 3)        # 0.75 of the page height
        cv2.line(page, (1050, 150), (1050, 1050), 0, 3)
    out = tmp_path / "ruled.png"
    cv2.imwrite(str(out), page)
    return out


def _lone_strip(tmp_path: Path) -> Path:
    """One tall part with a dimension line beside it, no rules. Its edges are 0.5 of the
    page high, the length of a rule."""
    page = _page()
    cv2.rectangle(page, (700, 300), (760, 900), 0, 3)
    cv2.line(page, (640, 300), (640, 900), 0, 1)             # the dimension line
    cv2.line(page, (620, 300), (700, 300), 0, 1)
    cv2.line(page, (620, 900), (700, 900), 0, 1)
    cv2.circle(page, (730, 400), 8, 0, 2)
    out = tmp_path / "lone.png"
    cv2.imwrite(str(out), page)
    return out


def test_two_rules_make_three_panels_left_to_right(tmp_path) -> None:
    panels, notes = detect_panels_on_page(_ruled_sheet(tmp_path))
    assert len(panels) == 3, notes
    xs = [round((o.bbox[0] + o.bbox[2]) / 2, 2) for o in panels]
    assert xs == sorted(xs)
    # each panel stays on its own side of the rules (x = 550 and 1050 of 1700)
    assert panels[0].bbox[2] < 550 / W and panels[1].bbox[0] > 550 / W and panels[1].bbox[2] < 1050 / W
    assert panels[2].bbox[0] > 1050 / W


def test_a_tall_part_alone_is_not_a_sheet_of_panels(tmp_path) -> None:
    panels, notes = detect_panels_on_page(_lone_strip(tmp_path))
    assert panels == [] and notes[0] == "rules=0", notes


def test_a_sheet_without_rules_is_not_split(tmp_path) -> None:
    panels, _ = detect_panels_on_page(_ruled_sheet(tmp_path, rules=False))
    assert panels == []


def test_the_pipeline_splits_a_ruled_sheet(tmp_path) -> None:
    parts = FP._parts_on_page(_ruled_sheet(tmp_path))
    assert len(parts) == 3


def test_the_pipeline_accepts_the_split_when_the_model_agrees_or_has_no_opinion(tmp_path) -> None:
    sheet = _ruled_sheet(tmp_path)
    assert len(FP._parts_on_page(sheet, 3)) == 3
    assert len(FP._parts_on_page(sheet, None)) == 3


def test_a_model_that_saw_one_part_vetoes_a_panel_split(tmp_path) -> None:
    # A rule can divide two views of ONE part. A wrong split is unrecoverable (every later
    # lane reads the crop), so the model that looked outvotes a rule.
    sheet = _ruled_sheet(tmp_path)
    assert FP._parts_on_page(sheet, 1) == []
    assert FP._parts_on_page(sheet, 0) == []
