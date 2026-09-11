"""A dimension bound to a hole id belongs to THAT hole; when CV replaces the holes, it is void.

MEASURED 2026-09-11 on 4117-NGN. The merge had one hole and wrote `ocr_hole_d: Ø3.4 ->
h1` for it. The CV lane then placed all eight holes and re-issued their ids h1..h8; the
Φ8.4 at (95, 180) happened to become the new `h1`, and the resolver -- correctly applying
a `diameter` dimension to the hole it names -- made it Ø3.4. Nothing was wrong with any
single step. The binding simply outlived the hole it was about.
"""
from __future__ import annotations

from engineering_parser.cv_live import _stamp_cv_holes
from engineering_parser.geometry_cv import CVGeometry, HoleInPart, PartOutline

W_MM, H_MM = 150.0, 200.0


def _geom():
    outline = PartOutline(points=[], bbox=(0.2, 0.2, 0.8, 0.8), area_frac=0.3,
                          is_rectangular=True, corner_count=4,
                          px_bbox=(200.0, 200.0, 800.0, 1000.0))
    holes = [
        HoleInPart(u=95 / W_MM, v=1 - 180 / H_MM, radius_frac=4.2 / W_MM, diameter_mm=8.4,
                   corroborated_by="station"),
        HoleInPart(u=25 / W_MM, v=1 - 50 / H_MM, radius_frac=1.7 / W_MM, diameter_mm=3.4,
                   corroborated_by="station"),
    ]
    return CVGeometry(available=True, outline=outline, holes=holes)


def _ir():
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": W_MM, "height": H_MM}],
        "features": [{"kind": "hole", "id": "h1", "center": [75.0, 100.0], "diameter": 3.4,
                      "position_source": "midline_default"},
                     {"kind": "hole", "id": "bore1", "center": [75.0, 100.0], "diameter": 40.0}],
        "dimensions": [
            {"type": "diameter", "id": "ocr_hole_d", "value": 3.4, "target": "h1",
             "source": "ocr_callout"},
            {"type": "linear", "id": "x1", "value": 25.0, "target": "h1", "source": "vlm"},
            {"type": "linear", "id": "cx", "value": 75.0, "target": "h1.center.x", "source": "vlm"},
            {"type": "diameter", "id": "d_bore", "value": 40.0, "target": "bore1",
             "source": "ocr_callout"},
            {"type": "linear", "id": "w", "value": W_MM, "target": "plate.w", "source": "vlm"},
        ],
        "ops": [], "metadata": {},
    }


def _stamp():
    return _stamp_cv_holes(_ir(), _geom(), width_mm=W_MM, height_mm=H_MM, hole_d=None)


def test_no_dimension_still_names_a_replaced_hole() -> None:
    out = _stamp()
    new_ids = {f["id"] for f in out["features"] if f["kind"] == "hole"}
    for d in out["dimensions"]:
        hid = str(d.get("target") or "").split(".", 1)[0]
        assert hid not in {"h1"} or hid not in new_ids or d["id"] not in {"ocr_hole_d", "x1", "cx"}, d
    assert {d["id"] for d in out["dimensions"]} & {"ocr_hole_d", "x1", "cx"} == set()


def test_the_big_hole_keeps_its_measured_size() -> None:
    out = _stamp()
    big = next(f for f in out["features"] if f["kind"] == "hole" and abs(f["center"][0] - 95) < 0.5)
    assert big["diameter"] == 8.4


def test_the_drop_is_recorded_not_silent() -> None:
    out = _stamp()
    dropped = {d["id"] for d in out["metadata"]["cv_dropped_stale_hole_dims"]}
    assert dropped == {"ocr_hole_d", "x1", "cx"}


def test_a_bore_and_its_dimension_survive() -> None:
    """Bores are kept through the stamp, so what is bound to them is still true."""
    out = _stamp()
    assert any(f["id"] == "bore1" for f in out["features"])
    assert any(d["id"] == "d_bore" for d in out["dimensions"])


def test_plate_dimensions_are_untouched() -> None:
    out = _stamp()
    assert any(d["id"] == "w" and d["target"] == "plate.w" for d in out["dimensions"])
