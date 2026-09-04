"""hole_pattern.expand_pattern_features — a pattern stated once becomes its holes."""
from __future__ import annotations

import math

from factory_kernel.hole_pattern import expand_pattern_features
from factory_kernel.ir import parse_sketch_ir


def _disk(features, diameter=200.0):
    return {
        "units": "mm", "view": "front",
        "entities": [{"id": "disk", "kind": "circle", "center": [0, 0], "diameter": diameter}],
        "dimensions": [], "features": features,
        "ops": [{"kind": "extrude", "profile": "disk", "height": 10, "op": "add"}],
    }


def _bolt_circle(count=8, pcd=150.0, dia=9.0, **extra):
    return {"kind": "feature", "id": "bc1", "feature_type": "bolt_circle", "center": None,
            "params": {"count": count, "pcd": pcd, "hole_dia": dia, **extra}, "confidence": 0.7}


def test_bolt_circle_expands_around_the_disk_centre():
    out, notes = expand_pattern_features(_disk([_bolt_circle()]))
    holes = [f for f in out["features"] if f["kind"] == "hole"]
    assert len(holes) == 8 and "bc1:expanded=8" in notes
    # centres are rounded to 3 decimals, so the radius check is to a hundredth
    assert all(abs(math.hypot(*h["center"]) - 75.0) < 1e-2 for h in holes)
    assert all(h["diameter"] == 9.0 for h in holes)
    assert out["metadata"]["pattern_expansion"]["added"] == 8
    assert parse_sketch_ir(out).ir is not None, "the expanded document is a valid IR"


def test_a_pattern_the_model_also_enumerated_is_not_expanded_again():
    holes = [{"kind": "hole", "id": f"h{i}", "center": [75 * math.cos(i), 75 * math.sin(i)], "diameter": 9}
             for i in range(8)]
    ir = _disk([*holes, _bolt_circle()])
    out, notes = expand_pattern_features(ir)
    assert out is ir and "bc1:already_enumerated" in notes


def test_a_bolt_circle_that_does_not_fit_the_outline_is_refused():
    out, notes = expand_pattern_features(_disk([_bolt_circle(pcd=195.0)]))
    assert "bc1:bolt_circle_outside" in notes
    assert not [f for f in out["features"] if f["kind"] == "hole"]


def test_hole_array_is_solved_in_the_base_profile_frame_not_a_cutout_rect():
    """An L-bracket path with a rect WINDOW cut out of it: the grid must be placed in
    the outline's frame, not the window's (the first rect entity)."""
    ir = {
        "units": "mm", "view": "front",
        "entities": [
            {"id": "outline", "kind": "path", "start": [0, 0], "closed": True,
             "segments": [{"kind": "line", "to": [120, 0]}, {"kind": "line", "to": [120, 30]},
                          {"kind": "line", "to": [30, 30]}, {"kind": "line", "to": [30, 80]},
                          {"kind": "line", "to": [0, 80]}]},
            {"id": "window", "kind": "rect", "corner": [45, 8], "width": 40, "height": 14},
        ],
        "dimensions": [],
        "features": [{"kind": "feature", "id": "ha1", "feature_type": "hole_array", "center": None,
                      "params": {"rows": 1, "cols": 3, "pitch_x": 30, "hole_dia": 6.6,
                                 "offset_x": 15, "offset_y": 15}, "confidence": 0.7}],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 6, "op": "add"},
                {"kind": "extrude", "profile": "window", "height": 6, "op": "cut"}],
    }
    out, notes = expand_pattern_features(ir)
    holes = [f for f in out["features"] if f["kind"] == "hole"]
    assert [h["center"] for h in holes] == [[15.0, 15.0], [45.0, 15.0], [75.0, 15.0]], notes
    assert parse_sketch_ir(out).ir is not None


def test_a_grid_without_a_pitch_is_a_note_not_a_guess():
    ir = _disk([{"kind": "feature", "id": "g1", "feature_type": "hole_array", "center": None,
                 "params": {"rows": 2, "cols": 3, "hole_dia": 6}}])
    out, notes = expand_pattern_features(ir)
    assert out is ir
    assert any(n.startswith("g1:hole_pitch") or "unplaceable" in n for n in notes), notes


def test_missing_count_or_diameter_is_a_note():
    out, notes = expand_pattern_features(_disk([{"kind": "feature", "id": "p", "feature_type": "pattern",
                                                 "center": None, "params": {"count": 6}}]))
    assert notes == ["p:missing_count_or_diameter"]


def test_no_pattern_is_identity():
    ir = _disk([{"kind": "hole", "id": "h1", "center": [0, 0], "diameter": 20}])
    out, notes = expand_pattern_features(ir)
    assert out is ir and notes == []
