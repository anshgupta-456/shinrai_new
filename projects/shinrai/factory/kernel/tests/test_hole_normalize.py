"""Tests for plate-local hole normalization."""
from factory_kernel.hole_normalize import (
    hole_inside_plate,
    normalize_holes_in_plate,
    redistribute_linear_holes,
)


def test_redistribute_six_holes_on_midline():
    rect = {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 125, "height": 40}
    holes = [
        {"kind": "hole", "id": f"h{i}", "center": [30.0, 180.0], "diameter": 7.0}
        for i in range(1, 7)
    ]
    fixed = redistribute_linear_holes(holes, rect)
    assert len(fixed) == 6
    for h in fixed:
        assert hole_inside_plate(h, rect)
    ys = {h["center"][1] for h in fixed}
    assert ys == {20.0}


def test_normalize_repairs_off_plate_vision():
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 125, "height": 40}],
        "features": [
            {"kind": "hole", "id": f"h{i}", "center": [16.5 + i * 20, 180.0], "diameter": 7.0}
            for i in range(6)
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3}],
    }
    out, notes = normalize_holes_in_plate(ir)
    assert notes and notes[0]["code"] == "hole_position_adjusted"
    for h in out["features"]:
        assert hole_inside_plate(h, out["entities"][0])
