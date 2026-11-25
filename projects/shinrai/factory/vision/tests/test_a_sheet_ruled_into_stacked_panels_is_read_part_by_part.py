"""A sheet whose frame is divided by a HORIZONTAL hand-ruled line is read one part per panel.

MEASURED 2026-10-24 on a customer fax: a 150 x 90 plate drawn above a 120 x 125 plate inside one
ruled frame, divided by a slightly slanted line. There was no vertical rule, so the whole sheet
was read as one part and the second part's hole landed on the first.

Negatives that matter: the letterhead's underline is also long and isolated but no frame stands
beside it; a lone wide part's own top edge is closed by its sides; no frame, no split.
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

from engineering_parser.geometry_cv import detect_panels_on_page  # noqa: E402

H, W = 1600, 1200


def _sheet(tmp_path: Path, *, frame: bool = True, divider: bool = True, lean: int = 0) -> Path:
    page = np.full((H, W), 255, dtype=np.uint8)
    cv2.putText(page, "ORDER SHEET", (150, 120), cv2.FONT_HERSHEY_SIMPLEX, 2.0, 0, 4)
    cv2.line(page, (120, 170), (1080, 170), 0, 3)                  # letterhead underline: isolated, no frame
    if frame:
        cv2.rectangle(page, (120 + lean, 400), (1080, 1500), 0, 2)
    cv2.rectangle(page, (350, 480), (750, 760), 0, 3)              # upper part
    cv2.circle(page, (550, 620), 25, 0, 3)
    cv2.rectangle(page, (350, 960), (700, 1380), 0, 3)             # lower part
    cv2.circle(page, (525, 1170), 20, 0, 3)
    if divider:
        cv2.line(page, (150, 880), (1050, 860), 0, 3)              # slanted, full width of the frame
    out = tmp_path / "stacked.png"
    cv2.imwrite(str(out), page)
    return out


def test_two_parts_stacked_inside_a_frame_become_two_panels(tmp_path):
    panels, _notes = detect_panels_on_page(_sheet(tmp_path))
    assert len(panels) == 2
    top, bottom = panels
    assert top.bbox[1] < 860 / H < bottom.bbox[1]                  # one above the rule, one below
    assert top.bbox[1] > 400 / H                                   # the letterhead is NOT in the first panel
    assert top.bbox[3] < bottom.bbox[1]


def test_the_letterhead_underline_alone_divides_nothing(tmp_path):
    panels, _ = detect_panels_on_page(_sheet(tmp_path, divider=False))
    assert panels == []


def test_a_rule_with_no_frame_around_it_divides_nothing(tmp_path):
    panels, _ = detect_panels_on_page(_sheet(tmp_path, frame=False))
    assert panels == []
