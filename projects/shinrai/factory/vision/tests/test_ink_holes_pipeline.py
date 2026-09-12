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


def test_the_hole_lane_runs_without_a_thick_line_face(tmp_path):
    """The lane USED to be gated on `part_face`: no face, no holes, no record of why. That
    coupled hole placement to a lane measured at 41 % coverage on printed drawings (30 %
    overall), so every drawing the face missed lost its holes silently — complex_drawing_1
    (2026-09-05): 244 interior fragments, no face, nine holes dimensioned by the reader and
    none placed by anyone. A frame does not need the face, so the face now decides only
    where the circles come from.
    """
    import numpy as np
    import cv2 as _cv2
    import pipeline_a

    # A one-weight outline: the contour lane still finds a blob, so the hint gets past
    # its early return, but nothing is THICK so `part_face` yields no face — which is the
    # state complex_drawing_1 is in.
    page = np.full((900, 1200), 255, dtype=np.uint8)
    _cv2.rectangle(page, (200, 200), (900, 700), 0, 1)
    _cv2.line(page, (200, 450), (900, 450), 0, 1)   # a dimension chain across the inside
    png = tmp_path / "noface.png"
    _cv2.imwrite(str(png), page)

    from engineering_parser import parse_drawing_page
    from engineering_parser.ink_faces import part_face

    face, _notes = part_face(png, dpi=200)
    assert face is None, "fixture must not yield a face"

    parse = parse_drawing_page(png, regions=[], ocr_text="")
    _binding, holes, _src, _poly, _asp = pipeline_a._extent_binding_hint([png], png, parse, ocr_text="")
    assert holes is not None, "the lane must run without a face, not return nothing"
    # it ran, and the record says which evidence it used rather than staying silent
    assert any(n.startswith("source=") for n in holes.notes), holes.notes
    assert not any(n == "source=ink_face" for n in holes.notes), holes.notes


def test_a_thick_line_face_still_owns_its_holes(tmp_path):
    """The mutation guard on the decoupling: where a face IS found, nothing changes — its
    own hole candidates are used and the record says so. If this ever reads `cv_circles`
    the change has silently swapped the stronger evidence for the weaker one."""
    import numpy as np
    import cv2 as _cv2
    import pipeline_a
    from engineering_parser import parse_drawing_page
    from engineering_parser.ink_faces import part_face

    page = np.full((900, 1200), 255, dtype=np.uint8)
    _cv2.rectangle(page, (300, 200), (900, 700), 0, 5)   # THICK outline
    _cv2.circle(page, (600, 450), 45, 0, 5)              # a thick hole inside it
    png = tmp_path / "face.png"
    _cv2.imwrite(str(png), page)

    face, notes = part_face(png, dpi=200)
    assert face is not None, notes

    parse = parse_drawing_page(png, regions=[], ocr_text="")
    _binding, holes, _src, _poly, _asp = pipeline_a._extent_binding_hint([png], png, parse, ocr_text="")
    assert holes is not None
    assert "source=ink_face" in holes.notes, holes.notes


def test_the_hole_symbol_matcher_is_used_when_enabled_and_off_by_default(tmp_path, monkeypatch):
    """Wiring, both ways. Default OFF keeps the Hough path; switched on, the mark matcher
    supplies the candidates and the record says which — measured on complex_drawing_1,
    Hough finds 0 hole-sized circles there and the matcher finds 32 against a budget of 35.5.
    """
    import numpy as np
    import cv2 as _cv2
    import importlib
    import pipeline_a
    from engineering_parser import parse_drawing_page

    page = np.full((900, 1400), 255, dtype=np.uint8)
    _cv2.rectangle(page, (200, 200), (1100, 700), 0, 1)      # one-weight outline: no face
    for cx in (400, 650, 900):                                # hole marks inside it
        _cv2.circle(page, (cx, 450), 11, 0, 2)
        _cv2.line(page, (cx - 16, 450), (cx + 16, 450), 0, 2)
        _cv2.line(page, (cx, 434), (cx, 466), 0, 2)
    png = tmp_path / "marks_plate.png"
    _cv2.imwrite(str(png), page)
    parse = parse_drawing_page(png, regions=[], ocr_text="")

    _b, off, _src, _poly, _asp = pipeline_a._extent_binding_hint([png], png, parse, ocr_text="")
    assert off is not None and "source=cv_circles" in off.notes, off.notes

    monkeypatch.setenv("FACTORY_HOLE_SYMBOLS", "1")
    importlib.reload(pipeline_a)
    try:
        _b, on, _src, _poly, _asp = pipeline_a._extent_binding_hint([png], png, parse, ocr_text="")
        assert on is not None and "source=hole_symbols" in on.notes, on.notes
    finally:
        monkeypatch.delenv("FACTORY_HOLE_SYMBOLS", raising=False)
        importlib.reload(pipeline_a)
