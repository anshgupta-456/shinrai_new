"""A rounded free corner and a hole in a bracket's flange are cuts ACROSS its extruded section.

MEASURED 2026-10-21 on a sheet whose bracket drew R10 corners on the web, R20 corners on the flange
and a hole in the flange: the L section extruded along its length has no place to say any of it,
because `features` cut along Z only. `SideCut` cuts through one face (xz = the web, yz = the flange).
"""
from __future__ import annotations

import pytest

from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.emit_support import side_cut_solids
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.page_catalog import combine_page_irs
from factory_kernel.resolve import resolve
from factory_kernel.verify import _ir_feature_count

T, WEB, FLANGE, LENGTH = 2.3, 500.0, 25.0, 420.0


def _bracket(cuts: list[dict], x0: float = 0.0) -> dict:
    pts = [[x0, 0.0], [x0 + WEB, 0.0], [x0 + WEB, T], [x0 + T, T], [x0 + T, FLANGE], [x0, FLANGE]]
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "polygon", "id": "l_profile", "points": pts}],
        "ops": [{"kind": "extrude", "profile": "l_profile", "height": LENGTH, "op": "add"}],
        "features": [], "dimensions": [], "clarify": [], "metadata": {},
        "side_cuts": cuts,
    }


WEB_CORNER = {"kind": "corner_round", "plane": "xz", "offset": 0.0, "depth": T,
              "center": [WEB, 0.0], "radius": 10.0, "inward": [-1, 1]}
FLANGE_CORNER = {"kind": "corner_round", "plane": "yz", "offset": 0.0, "depth": T,
                 "center": [FLANGE, LENGTH], "radius": 20.0, "inward": [-1, -1]}
FLANGE_HOLE = {"kind": "hole", "plane": "yz", "offset": 0.0, "depth": T,
               "center": [15.0, 210.0], "diameter": 6.0}


def _parsed(cuts, x0=0.0):
    out = parse_sketch_ir(_bracket(cuts, x0))
    assert out.ok and out.ir is not None, out
    return out.ir


def test_a_cut_is_a_valid_part_of_the_ir() -> None:
    ir = _parsed([WEB_CORNER, FLANGE_CORNER, FLANGE_HOLE])
    assert [c.kind for c in ir.side_cuts] == ["corner_round", "corner_round", "hole"]


@pytest.mark.parametrize("bad", [
    {**WEB_CORNER, "radius": None},
    {**WEB_CORNER, "inward": None},
    {**WEB_CORNER, "inward": [-1, 0.5]},
    {**FLANGE_HOLE, "diameter": None},
    {**FLANGE_HOLE, "plane": "xy"},
    {**WEB_CORNER, "depth": 0},
])
def test_an_incomplete_cut_is_refused_not_guessed(bad) -> None:
    assert not parse_sketch_ir(_bracket([bad])).ok


def test_a_document_without_cuts_is_unchanged() -> None:
    ir = _parsed([])
    assert ir.side_cuts == []
    assert "side cut" not in emit_openscad(ir).lower()


def test_the_corner_tool_covers_exactly_the_corner_square_and_the_arc_stays() -> None:
    (solid,) = side_cut_solids(resolve(_parsed([WEB_CORNER])))
    x0, y0, z0, x1, y1, z1 = solid["box"]
    assert (round(x0, 3), round(x1, 3)) == (WEB - 10.0, WEB)          # the corner square, 10 mm each way
    assert (round(z0, 3), round(z1, 3)) == (0.0, 10.0)
    assert y0 < 0.0 and y1 > T                                         # through the whole thickness
    cyl = solid["cyl"]
    assert cyl["dir"] == (0.0, 1.0, 0.0) and cyl["r"] == 10.0          # the arc that STAYS: centred inward
    assert (round(cyl["p"][0], 3), round(cyl["p"][2], 3)) == (WEB - 10.0, 10.0)


def test_the_flange_is_cut_through_its_own_face() -> None:
    corner, hole = side_cut_solids(resolve(_parsed([FLANGE_CORNER, FLANGE_HOLE])))
    assert corner["cyl"]["dir"] == (1.0, 0.0, 0.0) == hole["cyl"]["dir"]
    x0, _, _, x1, _, _ = corner["box"]
    assert x0 < 0.0 and x1 > T                                         # along x, through the flange's thickness
    assert hole["box"] is None and hole["cyl"]["r"] == 3.0
    assert (hole["cyl"]["p"][1], hole["cyl"]["p"][2]) == (15.0, 210.0)


def test_both_emitters_draw_every_cut() -> None:
    ir = _parsed([WEB_CORNER, FLANGE_CORNER, FLANGE_HOLE])
    scad, py = emit_openscad(ir), emit_cadquery(ir)
    assert scad.count("cylinder(") == 3 and scad.count("cube([") == 2
    assert py.count("cq.Solid.makeCylinder(") == 3 and py.count("cq.Solid.makeBox(") == 2
    assert py.count("part = part.cut(") == 3


def test_a_cut_moves_with_the_part_when_pages_are_joined() -> None:
    plate = {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100.0, "height": 40.0}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0, "op": "add"}],
        "features": [], "dimensions": [], "clarify": [], "metadata": {},
    }
    joined = combine_page_irs([(1, plate), (2, _bracket([WEB_CORNER, FLANGE_CORNER, FLANGE_HOLE]))])
    dx = next(e for e in joined["entities"] if e["id"].endswith("l_profile"))["points"][0][0]
    assert dx > 100.0                                                  # sat beside the plate
    web, flange_corner, hole = joined["side_cuts"]
    assert web["center"][0] == pytest.approx(WEB + dx) and web["offset"] == 0.0     # web: x is u
    assert flange_corner["offset"] == pytest.approx(dx) and hole["offset"] == pytest.approx(dx)  # flange: x is the offset
    assert flange_corner["center"] == [FLANGE, LENGTH] and hole["center"] == [15.0, 210.0]
    assert parse_sketch_ir(joined).ok


def test_a_hole_through_a_leg_is_still_a_hole_the_sheet_called_out() -> None:
    assert _ir_feature_count(_parsed([FLANGE_HOLE])) == 1
    assert _ir_feature_count(_parsed([WEB_CORNER])) == 0


def test_a_part_that_is_a_rounded_path_still_takes_up_its_width_in_the_join() -> None:
    from factory_kernel.paths import rounded_rect_path

    def plate(shape):
        return {"units": "mm", "view": "front", "entities": [shape],
                "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0, "op": "add"}],
                "features": [], "dimensions": [], "clarify": [], "metadata": {}}

    rect = {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 30.0, "height": 100.0}
    path = rounded_rect_path(30.0, 100.0, {"bottom_right": 5.0}, eid="plate")
    for first in (rect, path):
        joined = combine_page_irs([(1, plate(first)), (2, plate(dict(rect)))])
        second = next(e for e in joined["entities"] if e["id"] == "p2_plate")
        assert second["corner"][0] >= 30.0, "the next part must start beyond the first one's width"
