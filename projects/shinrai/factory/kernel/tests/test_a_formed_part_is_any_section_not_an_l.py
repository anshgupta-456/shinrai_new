"""A formed part is a chain of legs joined by bends -- any count, any angle -- not an L.

Every formed part used to be an L: a fixed six-point polygon in the constraint graph, one 90°
flange in the bend look, and in BOTH emitters two boxes (``leg_a`` x t and t x ``leg_b``) that
ignored the section, the angle, the radius and every cut through a leg. A sheet that said
``Z曲げ`` was built as an L and a note apologised for it. `sheet_form` builds any section; these
tests hold the geometry to the numbers a sheet-metal drawing prints (outside extents), and the
emitters to building what the IR says.
"""
from __future__ import annotations

import ast
import math

import pytest

from factory_kernel import sheet_form as S
from factory_kernel.bend_build import form_flat_plate
from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.emit_dxf import emit_dxf
from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.ir import parse_sketch_ir


def _bbox(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _area(points):
    return 0.5 * sum(points[i][0] * points[(i + 1) % len(points)][1]
                     - points[(i + 1) % len(points)][0] * points[i][1] for i in range(len(points)))


# ---- the section is the drawing's numbers ---------------------------------------------------------

@pytest.mark.parametrize("radius", [0.0, 2.0, 5.0])
def test_an_l_is_as_big_as_its_two_outside_legs_whatever_its_radius(radius) -> None:
    sec = S.make_section([60.0, 100.0], [90.0], 2.0, radius, -90.0)
    assert _bbox(S.outline(sec)) == (0.0, 0.0, 100.0, 60.0)


@pytest.mark.parametrize("radius", [0.0, 3.2])
def test_a_channel_is_its_web_wide_and_its_flanges_tall(radius) -> None:
    sec = S.make_section([40.0, 120.0, 40.0], [90.0, 90.0], 3.2, radius, -90.0)
    pts = S.outline(sec)
    assert _bbox(pts) == (0.0, 0.0, 120.0, 40.0)
    assert _area(pts) > 0                                          # counter-clockwise, one loop


def test_a_z_puts_its_flanges_on_opposite_sides_of_the_web() -> None:
    sec = S.make_section([30.0, 125.0, 30.0], [-90.0, 90.0], 2.0, 0.0, 90.0)
    pts = S.outline(sec)
    assert _bbox(pts) == (0.0, 0.0, 125.0, 58.0)                   # 30 + 30 - one web thickness
    assert sorted(map(tuple, pts)) == sorted([
        (2.0, 0.0), (2.0, 28.0), (125.0, 28.0), (125.0, 58.0), (123.0, 58.0), (123.0, 30.0),
        (0.0, 30.0), (0.0, 0.0)])


def test_a_hat_is_five_legs_and_four_bends() -> None:
    sec = S.make_section([20.0, 40.0, 80.0, 40.0, 20.0], [90.0, -90.0, -90.0, 90.0], 2.0, 2.0, 0.0)
    assert sec is not None
    x0, y0, x1, y1 = _bbox(S.outline(sec))
    assert (x1 - x0, y1 - y0) == (pytest.approx(116.0), pytest.approx(40.0))   # 20 + 80 + 20 - 2 x 2


def test_a_bend_that_is_not_square_is_built_at_its_angle() -> None:
    sec = S.make_section([50.0, 80.0], [45.0], 3.0, 3.0, 0.0)
    flange = S.leg_frames(sec)[1]
    assert flange.direction == pytest.approx((math.sqrt(0.5), math.sqrt(0.5)))


@pytest.mark.parametrize("legs,turns,t,r", [
    ([0.0, 50.0], [90.0], 2.0, 2.0),          # no leg
    ([50.0, 50.0], [0.0], 2.0, 2.0),          # no bend
    ([50.0, 50.0], [170.0], 2.0, 2.0),        # a hem, not a bend this builder forms
    ([50.0, 50.0], [90.0], 0.0, 2.0),         # no sheet
    ([3.0, 50.0], [90.0], 2.0, 4.0),          # a leg too short for its bend radius
    ([50.0, 50.0, 50.0], [90.0], 2.0, 2.0),   # a turn missing
])
def test_numbers_that_cannot_be_one_folded_strip_are_refused(legs, turns, t, r) -> None:
    assert S.make_section(legs, turns, t, r, 0.0) is None


# ---- the flat pattern is developed from the same section -------------------------------------------

def test_a_square_l_develops_by_the_standard_bend_deduction() -> None:
    t, r, k = 3.0, 3.0, 0.33
    sec = S.make_section([25.0, 200.0], [90.0], t, r, -90.0)
    dev = S.developed(sec, k)
    ba = math.pi / 2 * (r + k * t)
    assert dev["width"] == pytest.approx(25 + 200 - 2 * (r + t) + ba, abs=1e-5)
    assert len(dev["bend_lines"]) == 1


def test_every_bend_of_a_channel_gets_a_line_on_the_blank() -> None:
    sec = S.make_section([40.0, 120.0, 40.0], [90.0, 90.0], 2.0, 2.0, -90.0)
    lines = S.developed(sec)["bend_lines"]
    assert len(lines) == 2 and lines[0]["at"] < lines[1]["at"]


# ---- cuts go through the leg they are on ------------------------------------------------------------

def test_a_cut_on_each_leg_of_a_z_is_found_on_that_leg_again() -> None:
    sec = S.make_section([30.0, 125.0, 30.0], [-90.0, 90.0], 2.0, 2.0, 90.0)
    frames = S.leg_frames(sec)
    for f in frames:
        a = (f.flat_start + f.flat_end) / 2.0
        cut = S.leg_cut(f, sec.thickness, a=a, z=50.0, diameter=6.0)
        assert S.locate_cut(frames, sec.thickness, cut) == (f.index, pytest.approx(a), 50.0)


def test_a_cut_through_an_inclined_leg_carries_its_own_axis() -> None:
    sec = S.make_section([50.0, 80.0], [45.0], 3.0, 3.0, 0.0)
    frames = S.leg_frames(sec)
    cut = S.leg_cut(frames[1], 3.0, a=40.0, z=20.0, diameter=6.0)
    assert cut["plane"] == "leg"
    ir = parse_sketch_ir(S.formed_ir(sec, 100.0, side_cuts=[cut]))
    assert ir.ok, ir.errors
    from factory_kernel.emit_support import side_cut_solids
    from factory_kernel.resolve import resolve

    (solid,) = side_cut_solids(resolve(ir.ir))
    assert solid["cyl"]["dir"] == pytest.approx((-math.sqrt(0.5), math.sqrt(0.5), 0.0))
    scad = emit_openscad(ir.ir)
    assert "rotate([0, 90, 135]) " in scad
    py = emit_cadquery(ir.ir)
    assert "cq.Solid.makeCylinder(3, " in py
    ast.parse(py)


# ---- the emitters build what the IR says ------------------------------------------------------------

def _z_part() -> dict:
    sec = S.make_section([30.0, 125.0, 30.0], [-90.0, 90.0], 2.0, 2.0, 90.0)
    web = S.leg_frames(sec)[1]
    cut = S.leg_cut(web, 2.0, a=60.0, z=100.0, diameter=8.0, cut_id="h1")
    return S.formed_ir(sec, 400.0, side_cuts=[cut])


def test_a_z_is_emitted_as_its_section_with_its_hole_not_as_two_boxes() -> None:
    parsed = parse_sketch_ir(_z_part())
    assert parsed.ok, parsed.errors
    py = emit_cadquery(parsed.ir)
    body = py[py.index("def build"):py.index("result = build()")]
    assert "horizontal" not in body and "box(" not in body
    assert body.count(".threePointArc(") == 4                     # two bends, inner + outer face
    assert "part = part.cut(cq.Solid.makeCylinder(4, " in body
    ast.parse(py)
    scad = emit_openscad(parsed.ir)
    assert "linear_extrude(height=extrude_h_l_profile)" in scad and "cylinder(h=2.1, r=4" in scad
    assert "cube([length" not in scad


def test_the_blank_of_a_z_carries_its_hole_where_the_web_will_be() -> None:
    parsed = parse_sketch_ir(_z_part())
    dxf = emit_dxf(parsed.ir)
    assert dxf.count("LWPOLYLINE\n8\nBEND\n") == 2 and "CIRCLE\n8\nHOLES\n" in dxf
    sec = S.section_from_op(next(o for o in parsed.ir.ops if o.kind == "sheet_bend"))
    x = S.flat_position(sec, 1, 60.0)
    assert 0 < x < S.developed(sec)["width"]


def test_two_formed_parts_in_one_ir_are_both_built() -> None:
    a = _z_part()
    b = S.formed_ir(S.make_section([40.0, 60.0], [90.0], 2.0, 2.0, -90.0), 200.0, section_id="b_profile")
    for e in b["entities"]:
        e["points"] = [[x + 200.0, y] for x, y in e["points"]]
    a["entities"] += b["entities"]
    a["ops"] += b["ops"]
    parsed = parse_sketch_ir(a)
    assert parsed.ok, parsed.errors
    py = emit_cadquery(parsed.ir)
    assert "part = part.union(" in py and py.count(".threePointArc(") == 6
    scad = emit_openscad(parsed.ir)
    assert "op_" in scad and "union()" in scad


def test_an_older_bend_record_on_the_flat_rectangle_is_still_formed() -> None:
    ir = {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 300.0, "height": 200.0}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0, "op": "add"},
                {"kind": "sheet_bend", "profile": "plate", "angle_deg": 90.0, "radius": 3.0,
                 "thickness": 3.0, "length": 100.0, "leg_a": 50.0, "leg_b": 20.0}],
    }
    parsed = parse_sketch_ir(ir)
    normal = S.normalize_formed(parsed.ir)
    poly = next(e for e in normal.entities if e.kind == "polygon")
    assert _bbox(poly.points) == (0.0, 0.0, 50.0, 20.0)
    ext = next(o for o in normal.ops if o.kind == "extrude")
    assert (ext.profile, ext.height) == (poly.id, 100.0)
    assert "linear_extrude(height=extrude_h_plate_section)" in emit_openscad(parsed.ir)


# ---- a flat plate becomes whatever its flanges make it -----------------------------------------------

def _plate(features=()) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 300.0, "height": 120.0}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2.0, "op": "add"}],
        "features": list(features), "dimensions": [], "clarify": [], "metadata": {},
    }


def test_two_flanges_bent_the_same_way_make_a_channel() -> None:
    out = form_flat_plate(_plate(), [{"edge": "bottom", "height": 30.0, "side": "up"},
                                     {"edge": "top", "height": 30.0, "side": "up"}])
    bend = next(o for o in out["ops"] if o["kind"] == "sheet_bend")
    assert bend["legs"] == [30.0, 120.0, 30.0] and bend["turns_deg"] == [90.0, 90.0]
    assert _bbox(out["entities"][0]["points"]) == (0.0, 0.0, 120.0, 30.0)
    assert bend["length"] == 300.0
    assert parse_sketch_ir(out).ok


def test_two_flanges_bent_opposite_ways_make_a_z() -> None:
    out = form_flat_plate(_plate(), [{"edge": "bottom", "height": 30.0, "side": "down"},
                                     {"edge": "top", "height": 30.0, "side": "up"}])
    bend = next(o for o in out["ops"] if o["kind"] == "sheet_bend")
    assert bend["turns_deg"] == [-90.0, 90.0]
    assert _bbox(out["entities"][0]["points"]) == (0.0, 0.0, 120.0, 58.0)


def test_flanges_on_adjacent_edges_are_not_one_section() -> None:
    assert form_flat_plate(_plate(), [{"edge": "bottom", "height": 30.0},
                                      {"edge": "left", "height": 30.0}]) is None


def test_the_plans_holes_land_on_the_web_where_the_plan_shows_them() -> None:
    holes = [{"kind": "hole", "id": "h1", "center": [50.0, 60.0], "diameter": 10.0},
             {"kind": "hole", "id": "h2", "center": [250.0, 60.0], "diameter": 10.0},
             {"kind": "rect_cutout", "id": "w1", "corner": [140.0, 50.0], "width": 20.0, "height": 20.0}]
    out = form_flat_plate(_plate(holes), [{"edge": "bottom", "height": 30.0, "side": "up"},
                                          {"edge": "top", "height": 30.0, "side": "up"}])
    cuts = {c["id"]: c for c in out["side_cuts"]}
    assert cuts["h1"]["plane"] == "xz" and cuts["h1"]["center"] == [60.0, 50.0]   # (plan y, plan x)
    assert cuts["h2"]["center"] == [60.0, 250.0]
    assert cuts["w1"]["kind"] == "rect" and cuts["w1"]["center"] == [60.0, 150.0]
    parsed = parse_sketch_ir(out)
    assert parsed.ok, parsed.errors
    scad = emit_openscad(parsed.ir)
    assert scad.count("cylinder(") == 2 and "multmatrix(" in scad


def test_a_flange_on_a_vertical_edge_is_a_rotation_of_the_plan_not_its_mirror() -> None:
    # Two holes that tell left from right and top from bottom: a mirror image would swap them.
    holes = [{"kind": "hole", "id": "near", "center": [60.0, 100.0], "diameter": 6.0},
             {"kind": "hole", "id": "far", "center": [240.0, 30.0], "diameter": 6.0}]
    out = form_flat_plate(_plate(holes), [{"edge": "left", "height": 30.0, "side": "up"}])
    cuts = {c["id"]: c for c in out["side_cuts"]}
    # web along x (plan x), length along z running DOWN the plan from its top edge (y = 120)
    assert cuts["near"]["center"] == [60.0, 20.0] and cuts["far"]["center"] == [240.0, 90.0]
    plan = [(60.0, 100.0, 0.0), (240.0, 30.0, 0.0)]
    model = [(60.0, 0.0, 20.0), (240.0, 0.0, 90.0)]
    # the map plan (x, y, up) -> section (x, up, 120 - y) has determinant +1: a rotation
    m = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
    det = (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
           + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
    assert det == 1
    for (px, py, pu), (sx, sy, sz) in zip(plan, model):
        assert (sx, sy, sz) == (px, pu, 120.0 - py)


# ---- the rest of the kernel knows the new cuts ---------------------------------------------------------

def test_a_cut_through_an_inclined_leg_moves_with_its_part_in_a_join() -> None:
    from factory_kernel.page_catalog import combine_page_irs

    sec = S.make_section([50.0, 80.0], [45.0], 3.0, 3.0, 0.0)
    cut = S.leg_cut(S.leg_frames(sec)[1], 3.0, a=40.0, z=20.0, diameter=6.0)
    part = S.formed_ir(sec, 100.0, side_cuts=[cut])
    plate = {"units": "mm", "view": "front",
             "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100.0, "height": 40.0}],
             "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0, "op": "add"}],
             "features": [], "dimensions": [], "clarify": [], "metadata": {}}
    joined = combine_page_irs([(1, plate), (2, part)])
    dx = min(p[0] for e in joined["entities"] if e["kind"] == "polygon" for p in e["points"])
    (moved,) = joined["side_cuts"]
    assert moved["origin"][0] == pytest.approx(cut["origin"][0] + dx) and moved["center"] == cut["center"]


def test_a_window_carried_onto_the_web_is_a_window_the_sheet_called_out() -> None:
    from factory_kernel.verify import verify_sketch_ir

    flat = _plate([{"kind": "rect_cutout", "id": "w1", "corner": [140.0, 50.0], "width": 20.0, "height": 20.0}])
    out = form_flat_plate(flat, [{"edge": "bottom", "height": 30.0, "side": "up"}])
    report = verify_sketch_ir(parse_sketch_ir(out).ir, ocr_text="曲げ 開口 20x20")
    assert "complex_drawing" not in {i.code for i in report.issues}


def test_the_planner_lists_every_bend_of_the_section() -> None:
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "vision"))
    try:
        from cad_j_planner import _features_from_ir as feats  # noqa: F401
    except ImportError:
        pytest.skip("the planner's helper is not importable from here")
    out = form_flat_plate(_plate(), [{"edge": "bottom", "height": 30.0, "side": "down"},
                                     {"edge": "top", "height": 30.0, "side": "up"}])
    bends = [f for f in feats(out) if f["type"] == "bend"]
    assert [b["angle"] for b in bends] == [90.0, 90.0]
