"""§4A.2 / 5f — Test 17 geometry half: gapped outline, blob holes, recorded style."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.freehand import measure


def _gapped_rectangle():
    page = np.full((200, 220), 255, dtype=np.uint8)
    page[40:44, 40:140] = 0
    page[40:160, 40:44] = 0
    page[156:160, 40:160] = 0
    page[70:160, 156:160] = 0
    return page


def _dot_blobs():
    page = np.full((120, 120), 255, dtype=np.uint8)
    yy, xx = np.ogrid[:120, :120]
    for cx, cy in ((40, 40), (80, 40)):
        page[(xx - cx) ** 2 + (yy - cy) ** 2 <= 25] = 0
    return page


def test_gapped_rectangle_still_has_an_outline_and_a_recorded_style():
    out = measure(_gapped_rectangle())
    assert out["sheet_style"] in {"cad_ink", "hand_drawn", "mixed"}
    assert len(out["outline"]) == 1
    assert len(out["outline"][0]["points"]) >= 3
    assert out["quantity_boxes"] == ()


def test_dot_blobs_are_holes_without_a_fabricated_diameter():
    out = measure(_dot_blobs())
    assert len(out["holes"]) >= 1
    for hole in out["holes"]:
        assert hole["status"] == "proposed"
        assert "radius_px" in hole
        assert "diameter_mm" not in hole
        assert hole["producer"] == "dot_blob"
    assert out["sheet_style"] in {"cad_ink", "hand_drawn", "mixed"}


def test_boxed_times_four_is_quantity():
    page = np.full((80, 80), 255, dtype=np.uint8)
    page[20:22, 20:55] = 0
    page[48:50, 20:55] = 0
    page[20:50, 20:22] = 0
    page[20:50, 53:55] = 0
    out = measure(
        page,
        regions=({"id": "qty", "text": "×4", "bbox": (24.0, 24.0, 50.0, 46.0)},),
    )
    assert len(out["quantity_boxes"]) == 1
    assert out["quantity_boxes"][0]["quantity"] == 4


def test_sheet_style_is_not_a_dispatch_cad_page_still_runs():
    page = np.full((100, 100), 255, dtype=np.uint8)
    page[20:24, 20:80] = 0
    page[76:80, 20:80] = 0
    page[20:80, 20:24] = 0
    page[20:80, 76:80] = 0
    out = measure(page)
    assert "sheet_style" in out
    assert "outline" in out
    assert "holes" in out
