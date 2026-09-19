"""§6.1 leftover classical producers: empty set when they find nothing, never a skip."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry import call


def _blank(h=80, w=120):
    return np.full((h, w), 255, dtype=np.uint8)


def test_fld_is_a_tuple():
    page = _blank()
    page[40:42, 10:110] = 0
    out = call("contrib.fld", page)
    assert isinstance(out, tuple)


def test_fletcher_puts_small_lettering_in_text_not_graphics():
    page = _blank(100, 140)
    page[20:80, 10:14] = 0
    page[20:80, 126:130] = 0
    page[30:38, 40:44] = 0
    page[30:38, 48:51] = 0
    page[30:38, 55:58] = 0
    out = call("split.measure", page)
    assert "text" in out and "graphics" in out
    assert len(out["text"]) >= 1
    assert len(out["graphics"]) >= 1


def test_dimension_line_near_phi_is_typed_dimension_not_outline():
    segs = (
        {"points": np.array([[40.0, 16.0], [160.0, 16.0]], dtype=float), "producer": "edlines"},
        {"points": np.array([[40.0, 50.0], [40.0, 150.0]], dtype=float), "producer": "edlines"},
    )
    out = call(
        "typing.measure",
        segs,
        outline={"points": ((40.0, 50.0), (160.0, 50.0), (160.0, 150.0), (40.0, 150.0))},
        regions=({"id": "ocr_017", "normalized_text": "φ12", "bbox": (90.0, 8.0, 110.0, 22.0)},),
        geometry=(),
    )
    roles = {round(float(item["points"][0][1])): item["role"] for item in out}
    assert roles[16] == "dimension"
    assert roles[50] == "outline"


def test_obround_is_a_slot_without_a_diameter():
    import cv2

    page = _blank(80, 160)
    cv2.rectangle(page, (50, 30), (110, 50), 0, 2)
    cv2.circle(page, (50, 40), 10, 0, 2)
    cv2.circle(page, (110, 40), 10, 0, 2)
    slots = call("slots.measure", page)
    assert len(slots) >= 1
    slot = slots[0]
    assert slot["kind"] == "slot"
    assert "length_px" in slot
    assert "width_px" in slot
    assert "diameter_mm" not in slot


def test_corners_are_a_tuple_of_subpixel_points():
    page = _blank(80, 80)
    page[20:22, 20:60] = 0
    page[58:60, 20:60] = 0
    page[20:60, 20:22] = 0
    page[20:60, 58:60] = 0
    out = call("corners.measure", page)
    assert isinstance(out, tuple)
    assert all(len(pt) == 2 for pt in out)
