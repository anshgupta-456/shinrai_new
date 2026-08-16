"""Live OpenCV bridge unit tests (no OpenCV required for pure merge logic)."""

from __future__ import annotations

from engineering_parser.cv_live import _needs_cv_holes, _profile_extent_mm, _stamp_cv_holes
from engineering_parser.geometry_cv import CVGeometry, HoleInPart, PartOutline


def test_profile_extent_disk():
    ir = {
        "entities": [
            {"kind": "circle", "id": "disk", "diameter": 100.0},
            {"kind": "circle", "id": "inner", "diameter": 62.0},
        ]
    }
    assert _profile_extent_mm(ir) == (100.0, 100.0)


def test_needs_cv_holes_when_unresolved():
    ir = {"features": [], "clarify": [{"code": "hole_pattern_unresolved"}]}
    assert _needs_cv_holes(ir, "6-φ9") is True


def test_needs_cv_holes_false_without_pattern():
    ir = {"features": [], "clarify": [], "metadata": {}}
    assert _needs_cv_holes(ir, "φ100 t=10") is False


def test_needs_cv_holes_when_origin_piled():
    ir = {
        "features": [
            {"kind": "hole", "id": "h1", "center": [0, 0], "diameter": 6},
            {"kind": "hole", "id": "h2", "center": [0, 0], "diameter": 6},
        ],
        "clarify": [{"code": "hole_position"}],
    }
    assert _needs_cv_holes(ir, "2×3-の6") is True


def test_repair_disk_bolts_from_ocr_pcd():
    from engineering_parser.cv_live import repair_disk_bolts_from_ocr

    ir = {
        "entities": [
            {"kind": "circle", "id": "outer", "diameter": 100.0, "center": [50, 50]},
            {"kind": "circle", "id": "inner", "diameter": 62.0, "center": [50, 50]},
        ],
        "features": [
            {"kind": "hole", "id": "h1", "center": [0, 0], "diameter": 2},
            {"kind": "hole", "id": "h2", "center": [0, 0], "diameter": 6},
        ],
        "clarify": [{"code": "hole_position"}],
        "metadata": {},
    }
    out, meta = repair_disk_bolts_from_ocr(
        ir, "フランジ φ100 φ62 2×3-の6 P.C.D 80 t=10", part_family="disk"
    )
    assert meta.get("ocr_bolt_repair") is True
    assert out is not None
    bolts = [f for f in out["features"] if f.get("kind") == "hole"]
    assert len(bolts) == 6
    assert all(f.get("diameter") == 6.0 for f in bolts)
    assert all(not (f["center"][0] == 0 and f["center"][1] == 0) for f in bolts)


def test_repair_disk_bolts_center_origin_frame():
    """VLM disk IRs center the outer at (0,0) — bolts must share that frame."""
    from engineering_parser.cv_live import repair_disk_bolts_from_ocr

    ir = {
        "entities": [
            {"kind": "circle", "id": "outer", "diameter": 100.0, "center": [0, 0]},
            {"kind": "circle", "id": "inner", "diameter": 62.0, "center": [0, 0]},
        ],
        "features": [
            {"kind": "hole", "id": "h1", "center": [0, 0], "diameter": 2},
            {"kind": "hole", "id": "h2", "center": [0, 0], "diameter": 2},
        ],
        "clarify": [{"code": "hole_position"}],
        "metadata": {},
    }
    out, meta = repair_disk_bolts_from_ocr(
        ir, "2×3-の6 P.C.D 80", part_family="disk"
    )
    assert meta.get("ocr_bolt_repair") is True
    assert meta.get("ocr_bolt_frame") == "center_origin"
    bolts = [f for f in out["features"] if f.get("kind") == "hole"]
    assert len(bolts) == 6
    # All bolt centers must lie near the PCD radius (≈40 from 0.8×OD) around origin.
    for f in bolts:
        x, y = float(f["center"][0]), float(f["center"][1])
        r = (x * x + y * y) ** 0.5
        assert 35.0 <= r <= 45.0, (x, y, r)
    assert meta.get("ocr_bolt_pcd_source") == "0.8od"


def test_stamp_cv_holes_injects_positions():
    outline = PartOutline(
        points=[(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)],
        bbox=(0.1, 0.1, 0.9, 0.9),
        area_frac=0.2,
        is_rectangular=True,
        corner_count=4,
        px_bbox=(100, 100, 900, 900),
    )
    geom = CVGeometry(
        available=True,
        outline=outline,
        holes=[
            HoleInPart(u=0.8, v=0.5, radius_frac=0.05),
            HoleInPart(u=0.2, v=0.5, radius_frac=0.05),
        ],
    )
    ir = {
        "entities": [{"kind": "circle", "id": "disk", "diameter": 100.0, "center": [50, 50]}],
        "features": [{"kind": "hole", "id": "bore", "center": [50, 50], "diameter": 59.0}],
        "dimensions": [],
        "clarify": [{"code": "hole_pattern_unresolved"}],
        "metadata": {},
    }
    out = _stamp_cv_holes(ir, geom, width_mm=100.0, height_mm=100.0, hole_d=9.0)
    bolts = [f for f in out["features"] if f["id"].startswith("h")]
    assert len(bolts) == 2
    assert all(f["diameter"] == 9.0 for f in bolts)
    assert all(f.get("source") == "cv" for f in bolts)
    assert any(f["id"] == "bore" for f in out["features"])
    assert not any(c.get("code") == "hole_pattern_unresolved" for c in out["clarify"])
