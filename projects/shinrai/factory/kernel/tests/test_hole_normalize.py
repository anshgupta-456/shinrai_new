"""Tests for plate-local hole normalization."""
from factory_kernel.hole_normalize import (
    hole_inside_disk,
    hole_inside_plate,
    holes_off_plate_count,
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


def test_disk_center_holes_not_false_off_plate():
    disk = {"kind": "circle", "id": "outer", "center": [0.0, 0.0], "diameter": 100.0}
    holes = [
        {"kind": "hole", "id": "h1", "center": [0.0, 0.0], "diameter": 6.0},
        {"kind": "hole", "id": "h2", "center": [0.0, 0.0], "diameter": 2.0},
    ]
    for h in holes:
        assert hole_inside_disk(h, disk)
    ir = {
        "units": "mm",
        "entities": [disk, {"kind": "circle", "id": "inner", "center": [0, 0], "diameter": 62}],
        "features": holes,
        "ops": [{"kind": "extrude", "profile": "outer", "height": 0.5}],
    }
    assert holes_off_plate_count(ir) == 0


def test_disk_without_rect_no_longer_counts_all_holes_off():
    """Regression: circle-only IR used to return len(holes) when no rect existed."""
    ir = {
        "units": "mm",
        "entities": [{"kind": "circle", "id": "outer", "center": [0, 0], "diameter": 2}],
        "features": [{"kind": "hole", "id": "h1", "center": [0, 0], "diameter": 6}],
        "ops": [{"kind": "extrude", "profile": "outer", "height": 1}],
    }
    # Hole Ø6 cannot fit in disk Ø2 — still off. But not "always all holes".
    assert holes_off_plate_count(ir) == 1
    ir["entities"][0]["diameter"] = 100
    assert holes_off_plate_count(ir) == 0
