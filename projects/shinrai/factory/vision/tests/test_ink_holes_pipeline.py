"""Pipeline A places the holes a sheet DREW — end to end on a real page.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for _p in (KERNEL, VISION):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

import pipeline_a  # noqa: E402

THICK, THIN = 4, 1
W, H = 1200, 800


def _sheet(tmp_path: Path) -> Path:
    """The dimensioned 300 x 400 px plate (495 x 660 mm) with two drawn holes."""
    page = np.full((H, W), 255, dtype=np.uint8)
    cv2.rectangle(page, (300, 200), (600, 600), 0, THICK)
    cv2.line(page, (300, 610), (300, 660), 0, THIN)
    cv2.line(page, (600, 610), (600, 660), 0, THIN)
    cv2.line(page, (300, 640), (600, 640), 0, THIN)
    cv2.line(page, (290, 200), (240, 200), 0, THIN)
    cv2.line(page, (290, 600), (240, 600), 0, THIN)
    cv2.line(page, (250, 200), (250, 600), 0, THIN)
    cv2.circle(page, (360, 260), 12, 0, THICK)   # 60 px in, 60 px down from the top
    cv2.circle(page, (540, 540), 12, 0, THICK)
    out = tmp_path / "page-1.png"
    cv2.imwrite(str(out), page)
    return out


def test_drawn_holes_are_placed_in_the_plate_frame(tmp_path):
    page = _sheet(tmp_path)
    regions = [
        {"id": "w", "page": 1, "bbox": [430, 618, 470, 632], "text": "495 mm"},
        {"id": "h", "page": 1, "bbox": [225, 380, 245, 420], "text": "660 mm"},
    ]
    ocr = "PLATE 495 mm 660 mm t6 2-φ40"
    res = asyncio.run(pipeline_a.run_pipeline_a(
        page, ocr_text=ocr, payload={"regions": regions, "metadata": {"ocr_text": ocr}}, vision_images=[page],
    ))
    ir = res.validation.ir
    assert ir is not None, res.validation.errors
    plate = next(e for e in ir.entities if e.kind == "rect")
    assert (plate.width, plate.height) == (495.0, 660.0)
    holes = sorted((f for f in ir.features if getattr(f, "kind", "") == "hole"), key=lambda f: f.center[1])
    assert len(holes) == 2, [c.code for c in ir.clarify]
    s = 300 / 495  # px per mm
    lo, hi = holes
    # (540, 540) px → 240 px in, 60 px up from the bottom; (360, 260) → 60 px in, 340 px up
    assert abs(lo.center[0] - 240 / s) < 3 and abs(lo.center[1] - 60 / s) < 3
    assert abs(hi.center[0] - 60 / s) < 3 and abs(hi.center[1] - 340 / s) < 3
    assert all(f.diameter == 40.0 for f in holes), "the printed 2-φ40 is the authority; the ink agrees"
    meta = ir.metadata or {}
    assert meta.get("placed_from") == "ink"
    assert "count_matches_callout" in meta["ink_holes"]["notes"]
    assert not any(c.code == "hole_pattern_unresolved" for c in ir.clarify)
