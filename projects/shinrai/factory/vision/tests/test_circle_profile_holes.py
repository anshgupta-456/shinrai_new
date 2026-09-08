"""A bolt circle on a disk is solved, not left at the corner (3d_4 flange, 2026-09-07).

``_normalize_vision_ir`` placed unlabelled holes only when the profile was a RECT. On a
circle profile — a flange with ``4-φ10 on P.C.D. 90`` — every bolt hole kept the model's
filler ``[0, 0]`` and the deterministic solver that already knows how to lay out a pitch
circle (``factory_kernel.hole_pattern.solve_hole_centers``) was never asked.
"""
from __future__ import annotations

import math

from extract_sketch import _normalize_vision_ir


def _flange(*, with_pcd: bool = True):
    data = {
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "circle", "id": "disk", "center": [0, 0], "diameter": 128}],
        "dimensions": [
            {"type": "diameter", "id": "d1", "value": 128, "target": "disk"},
            {"type": "diameter", "id": "d2", "value": 32, "target": "bore"},
        ],
        "features": [
            {"kind": "hole", "id": "h1", "diameter": 10},
            {"kind": "hole", "id": "h2", "diameter": 10},
            {"kind": "hole", "id": "h3", "diameter": 10, "center": [0, 0]},
            {"kind": "hole", "id": "h4", "diameter": 10, "center": [0, 0]},
            {"kind": "hole", "id": "bore", "diameter": 32, "center": [0, 0]},
        ],
        "ops": [{"kind": "extrude", "profile": "disk", "height": 6}],
    }
    if with_pcd:
        data["dimensions"].append({"type": "pcd", "id": "d3", "value": 90, "target": "h1"})
    return data


def _holes(norm):
    return {f["id"]: f for f in norm["features"] if f.get("kind") == "hole"}


def test_bolt_circle_is_solved_on_the_pcd_around_the_disk_centre():
    holes = _holes(_normalize_vision_ir(_flange()))
    bolts = [holes[k] for k in ("h1", "h2", "h3", "h4")]
    radii = [math.hypot(*h["center"]) for h in bolts]
    assert all(abs(r - 45.0) < 1e-6 for r in radii), radii
    assert len({tuple(round(c, 6) for c in h["center"]) for h in bolts}) == 4
    # the centre bore is the one hole allowed to sit at the disk centre
    assert holes["bore"]["center"] == [0.0, 0.0]


def test_bolt_circle_without_pcd_is_inferred_and_flagged():
    norm = _normalize_vision_ir(_flange(with_pcd=False))
    holes = _holes(norm)
    radii = [math.hypot(*holes[k]["center"]) for k in ("h1", "h2", "h3", "h4")]
    assert all(r > 0 for r in radii)
    assert all(abs(r - radii[0]) < 1e-6 for r in radii)
    codes = {c.get("code") for c in norm.get("clarify") or []}
    assert "pcd_inferred" in codes


def test_no_solver_on_a_pcd_that_does_not_fit_the_disk():
    data = _flange()
    data["dimensions"][-1]["value"] = 200  # PCD outside a φ128 disk
    norm = _normalize_vision_ir(data)
    codes = {c.get("code") for c in norm.get("clarify") or []}
    assert "hole_position" in codes


def test_rect_profile_path_is_unchanged():
    data = {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 120, "height": 80}],
        "dimensions": [], "features": [{"kind": "hole", "id": "h1", "diameter": 6}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3}],
    }
    holes = _holes(_normalize_vision_ir(data))
    assert holes["h1"]["center"] == [60.0, 40.0]
