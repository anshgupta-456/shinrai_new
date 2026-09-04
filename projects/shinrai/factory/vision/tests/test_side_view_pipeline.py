"""A thick block: the side view's drawn depth becomes the thickness — end to end.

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
from engineering_parser.ink_faces import thick_extent_within  # noqa: E402

THICK, THIN = 4, 1
W, H = 1600, 800


def _sheet(tmp_path: Path) -> Path:
    """Front view 300 x 400 px (495 x 660 mm) with its width and height dimensioned; the
    side view 120 px wide beside it, sharing its rows, with its depth dimensioned."""
    page = np.full((H, W), 255, dtype=np.uint8)
    cv2.rectangle(page, (300, 200), (600, 600), 0, THICK)       # front view
    cv2.line(page, (300, 610), (300, 660), 0, THIN)
    cv2.line(page, (600, 610), (600, 660), 0, THIN)
    cv2.line(page, (300, 640), (600, 640), 0, THIN)             # width
    cv2.line(page, (290, 200), (240, 200), 0, THIN)
    cv2.line(page, (290, 600), (240, 600), 0, THIN)
    cv2.line(page, (250, 200), (250, 600), 0, THIN)             # height
    cv2.rectangle(page, (800, 200), (920, 600), 0, THICK)       # side view: 120 px = 198 mm
    cv2.line(page, (800, 610), (800, 660), 0, THIN)
    cv2.line(page, (920, 610), (920, 660), 0, THIN)
    cv2.line(page, (800, 640), (920, 640), 0, THIN)             # depth
    out = tmp_path / "page-1.png"
    cv2.imwrite(str(out), page)
    return out


def test_thick_extent_of_the_side_region(tmp_path):
    page = _sheet(tmp_path)
    got = thick_extent_within(page, (0.45, 0.2, 0.62, 0.9), dpi=200)
    assert got is not None
    (x0, _y0, x1, _y1), (pw, _ph) = got
    assert abs(x0 * W - 800) <= 2 and abs(x1 * W - 920) <= 2, "the side view's centreline extent"
    assert abs(pw - 120) <= 2


def test_the_side_views_depth_is_the_thickness(tmp_path):
    page = _sheet(tmp_path)
    regions = [
        {"id": "w", "page": 1, "bbox": [430, 618, 470, 632], "text": "495 mm"},
        {"id": "h", "page": 1, "bbox": [225, 380, 245, 420], "text": "660 mm"},
        {"id": "d", "page": 1, "bbox": [845, 618, 875, 632], "text": "198 mm"},
    ]
    ocr = "BLOCK SS400 495 mm 660 mm 198 mm t=32"
    res = asyncio.run(pipeline_a.run_pipeline_a(
        page, ocr_text=ocr, payload={"regions": regions, "metadata": {}}, vision_images=[page],
    ))
    ir = res.validation.ir
    assert ir is not None, res.validation.errors
    plate = next(e for e in ir.entities if e.kind == "rect")
    assert (plate.width, plate.height) == (495.0, 660.0)
    extrude = next(op for op in ir.ops if op.kind == "extrude")
    assert extrude.height == 198.0, "the drawn depth, not the t=32 misread"
    meta = ir.metadata or {}
    assert meta["thickness_source"] == "ink_span"
    assert meta.get("thickness_conflict") == [32.0, 198.0]
    assert meta["extent_binding"]["depth"]["value"] == 198.0
    assert any(c.code == "material_thickness_conflict" for c in ir.clarify)
