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


# ── K-010: off-plate count without a rect profile ────────────────────────────

from factory_kernel.hole_normalize import holes_off_plate_count


def _hole(cx, cy, dia=10.0, hid="h1"):
    return {"kind": "hole", "id": hid, "center": [cx, cy], "diameter": dia}


def test_no_profile_counts_zero_not_all():
    # missing geometry must not read as misplaced holes (K-010)
    ir = {"entities": [], "features": [_hole(30, 30), _hole(60, 30, hid="h2")]}
    assert holes_off_plate_count(ir) == 0


def test_disk_part_holes_inside_are_not_off_plate():
    ir = {
        "entities": [{"kind": "circle", "id": "disk", "center": [50.0, 50.0], "diameter": 100.0}],
        "features": [_hole(50, 20, dia=10), _hole(50, 80, dia=10, hid="h2")],
    }
    assert holes_off_plate_count(ir) == 0


def test_disk_part_hole_outside_is_counted():
    ir = {
        "entities": [{"kind": "circle", "id": "disk", "center": [50.0, 50.0], "diameter": 100.0}],
        "features": [_hole(120, 50, dia=10)],
    }
    assert holes_off_plate_count(ir) == 1


def test_rect_behavior_unchanged():
    ir = {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 50}],
        "features": [_hole(50, 25), _hole(200, 25, hid="h2")],
    }
    assert holes_off_plate_count(ir) == 1
