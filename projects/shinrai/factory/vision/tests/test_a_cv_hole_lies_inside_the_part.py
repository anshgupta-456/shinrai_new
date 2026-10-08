"""A circle the CV lane fitted that runs off the plate is not a hole of that plate.

MEASURED 2026-09-24 on 143-260302-5738-NGN page 1 (a 408 x 260 panel whose sheet states
only `8-4.5キリ` and `φ22.3`): the relaxed Hough accumulator returned two circles, Ø18.92
at (145.7, 208.0) -- near the φ22.3 -- and Ø117.94 at (260.4, 204.8). The second's rim
passes the panel's top edge by 4 mm; its centre is inside, so the centre test admitted it,
and it shipped as a hole raising `holes_off_plate`.
"""
from __future__ import annotations

from engineering_parser.cv_live import _stamp_cv_holes
from engineering_parser.geometry_cv import CVGeometry, HoleInPart, PartOutline

W_MM, H_MM = 408.0, 260.0


def _geom() -> CVGeometry:
    outline = PartOutline(
        points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
        bbox=(0.0, 0.0, 1.0, 1.0), area_frac=0.5, is_rectangular=True,
        corner_count=4, px_bbox=(0, 0, 3400, 2170),
    )
    return CVGeometry(
        available=True,
        outline=outline,
        holes=[
            # v runs DOWN the page: centre y = (1 - v) * H.
            HoleInPart(u=145.671 / W_MM, v=1 - 207.97 / H_MM, radius_frac=0.02, diameter_mm=18.92),
            HoleInPart(u=260.374 / W_MM, v=1 - 204.839 / H_MM, radius_frac=0.15, diameter_mm=117.94),
        ],
    )


def _panel() -> dict:
    return {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": W_MM, "height": H_MM}],
        "features": [], "dimensions": [], "clarify": [], "metadata": {},
    }


def test_a_circle_that_runs_off_the_plate_is_not_stamped() -> None:
    out = _stamp_cv_holes(_panel(), _geom(), width_mm=W_MM, height_mm=H_MM, hole_d=None)
    assert [f["diameter"] for f in out["features"]] == [18.92]


def test_the_rejected_circle_is_on_the_record() -> None:
    out = _stamp_cv_holes(_panel(), _geom(), width_mm=W_MM, height_mm=H_MM, hole_d=None)
    assert out["metadata"]["cv_holes_off_part"] == [{"center": [260.37, 204.84], "diameter": 117.94}]


def test_a_hole_near_the_edge_that_fits_is_kept() -> None:
    geom = _geom()
    geom.holes = [HoleInPart(u=10.0 / W_MM, v=1 - 10.0 / H_MM, radius_frac=0.01, diameter_mm=4.5)]
    out = _stamp_cv_holes(_panel(), geom, width_mm=W_MM, height_mm=H_MM, hole_d=None)
    assert [f["diameter"] for f in out["features"]] == [4.5]
    assert "cv_holes_off_part" not in out["metadata"]


def test_a_measured_hole_is_not_given_the_texts_size() -> None:
    """With the phantom refused, the lone Ø18.92 is "every placed hole"; the text's 4.5
    must not be bound to it as `d_hole` (resolve would apply it)."""
    out = _stamp_cv_holes(_panel(), _geom(), width_mm=W_MM, height_mm=H_MM, hole_d=4.5)
    assert not any(d.get("id") == "d_hole" for d in out["dimensions"])


def test_holes_of_the_stated_size_still_carry_it() -> None:
    geom = _geom()
    geom.holes = [HoleInPart(u=10.0 / W_MM, v=1 - 10.0 / H_MM, radius_frac=0.01),
                  HoleInPart(u=204.0 / W_MM, v=1 - 10.0 / H_MM, radius_frac=0.01)]
    out = _stamp_cv_holes(_panel(), geom, width_mm=W_MM, height_mm=H_MM, hole_d=4.5)
    assert [d["value"] for d in out["dimensions"] if d.get("id") == "d_hole"] == [4.5]


def test_a_measured_size_the_sheet_does_not_state_is_recorded() -> None:
    """The merge's size check runs before CV stamps its rings; the ring measured at
    Ø18.92 on a sheet stating only 4.5 must still reach `hole_diameter_unread`."""
    from engineering_parser.cv_live import _record_unstated_sizes
    from factory_kernel.standing_notes import standing_notes

    out = _stamp_cv_holes(_panel(), _geom(), width_mm=W_MM, height_mm=H_MM, hole_d=None)
    out = _record_unstated_sizes(out, [4.5])
    assert out["metadata"]["hole_diameter_unread"] == 1
    assert "hole_diameter_unread" in [n["code"] for n in standing_notes(out)]
    same = _record_unstated_sizes(out, [18.92])
    assert same["metadata"]["hole_diameter_unread"] == 1          # never lowered by a later pass


def test_a_bore_the_rings_did_not_measure_is_kept() -> None:
    """250-260625-969-BIN: a 120 x 70 plate with 2-phi6 and a central phi34.5. CV found the
    two phi6 and two rings on the bore's rim; the bore must survive and the rim rings go."""
    ir = {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 120.0, "height": 70.0}],
        "features": [{"kind": "hole", "id": "c1", "center": [60.0, 35.0], "diameter": 34.5,
                      "position_source": "read"}],
        "dimensions": [{"type": "diameter", "id": "d1", "value": 34.5, "target": "c1"}],
        "clarify": [], "metadata": {},
    }
    geom = CVGeometry(available=True, outline=_geom().outline, holes=[
        HoleInPart(u=109.4 / 120, v=1 - 61.2 / 70, radius_frac=0.02, diameter_mm=6.0),
        HoleInPart(u=10.7 / 120, v=1 - 8.9 / 70, radius_frac=0.02, diameter_mm=6.0),
        HoleInPart(u=53.4 / 120, v=1 - 28.4 / 70, radius_frac=0.02, diameter_mm=6.0),
        HoleInPart(u=65.7 / 120, v=1 - 29.5 / 70, radius_frac=0.02, diameter_mm=6.0),
    ])
    out = _stamp_cv_holes(ir, geom, width_mm=120.0, height_mm=70.0, hole_d=6.0)
    sizes = sorted(f["diameter"] for f in out["features"])
    assert sizes == [6.0, 6.0, 34.5], sizes
    assert [d["target"] for d in out["dimensions"] if d["id"] == "d1"] == ["c1"]
    assert len(out["metadata"]["cv_rings_inside_bore_dropped"]) == 2


def test_holes_of_the_measured_size_are_still_replaced() -> None:
    ir = {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 120.0, "height": 70.0}],
        "features": [{"kind": "hole", "id": "h9", "center": [60.0, 35.0], "diameter": 8.0,
                      "position_source": "vlm_proposed"}],
        "dimensions": [], "clarify": [], "metadata": {},
    }
    geom = CVGeometry(available=True, outline=_geom().outline, holes=[
        HoleInPart(u=10.0 / 120, v=1 - 10.0 / 70, radius_frac=0.02, diameter_mm=6.0)])
    out = _stamp_cv_holes(ir, geom, width_mm=120.0, height_mm=70.0, hole_d=6.0)
    assert [f["diameter"] for f in out["features"]] == [6.0]
