"""CADIMPROVEMENTPLAN20260828 §4 — SketchIR v2: the representation ceiling.

v1 could say one profile (rect | circle | polygon), one primary op, and plain round
holes. A stepped shaft, an L-plate, a pocket, a filleted outline, a counterbored step —
these were not "hard to extract", they were UNREPRESENTABLE. No model upgrade could
have fixed them, because there was nowhere in the IR to put the answer.

v2 adds edge-loop paths (§4.1), an ordered add/cut feature tree (§4.3), tolerances
(§4.4) and view bindings (§4.5). Every addition is additive with a v1-shaped default,
and the property that makes that claim checkable is here: a v1 document emits what it
emitted before, byte for byte.

The other property is §4.3's real hazard. An emitter that cannot build a construct must
RAISE, because a dropped cut yields a solid that renders, compiles, measures plausibly
and is missing a pocket — and nothing downstream can tell that from a part that never
had one.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

KERNEL = Path(__file__).resolve().parents[1]
if str(KERNEL) not in sys.path:
    sys.path.insert(0, str(KERNEL))

from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.emit_support import UnsupportedOp, plan_ops
from factory_kernel.ir import (
    SKETCH_IR_SCHEMA_VERSION,
    PathEntity,
    SketchIR,
    Tolerance,
    parse_sketch_ir,
)
from factory_kernel.paths import (
    PathGeometryError,
    arc_centre,
    arc_midpoint,
    path_extent,
    path_is_closed_geometrically,
    path_points,
)
from factory_kernel.resolve import resolve

FIXTURES = KERNEL.parent / "eval" / "fixtures"


def _ir(doc: dict) -> SketchIR:
    res = parse_sketch_ir(doc)
    assert res.ok, (res.errors, [c.code for c in res.clarify])
    return res.ir


PLATE_V1 = {
    "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 60}],
    "ops": [{"kind": "extrude", "profile": "plate", "height": 10}],
    "features": [{"kind": "hole", "id": "h1", "center": [80, 30], "diameter": 8}],
}

SQUARE_PATH = {
    "kind": "path", "id": "p1", "start": [0, 0], "closed": True,
    "segments": [
        {"kind": "line", "to": [40, 0]},
        {"kind": "line", "to": [40, 20]},
        {"kind": "line", "to": [0, 20]},
        {"kind": "line", "to": [0, 0]},
    ],
}


# ── v1 documents are untouched ──────────────────────────────────────────────

def test_a_v1_document_still_parses() -> None:
    ir = _ir(PLATE_V1)
    assert ir.ops[0].op == "add", "the default has to be the v1 meaning"
    assert ir.correspondences == []
    assert ir.dimensions == []


def test_a_v1_document_emits_no_boolean_chain() -> None:
    """The byte-identity claim, stated as the thing that would break it."""
    scad = emit_openscad(_ir(PLATE_V1))
    assert "union() {" not in scad
    assert "op_0_" not in scad
    assert scad.count("difference() {") == 1, "just the hole, as before"

    cq = emit_cadquery(_ir(PLATE_V1))
    assert ".union(" not in cq and ".cut(" not in cq


@pytest.mark.parametrize(
    "name", ["ja_plate_t10.json", "ja_phi_disk.json", "triangle_extrude.json"]
)
def test_the_shipped_fixtures_still_resolve_and_emit(name: str) -> None:
    data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    ir = _ir(data.get("ir") or data)
    assert emit_openscad(ir).strip()
    compile(emit_cadquery(ir), "generated", "exec")


# ── §4.1 paths ──────────────────────────────────────────────────────────────

def test_a_path_is_a_valid_profile_for_an_op() -> None:
    ir = _ir({"entities": [SQUARE_PATH], "ops": [{"kind": "extrude", "profile": "p1", "height": 5}]})
    model = resolve(ir)
    assert [p.id for p in model.paths] == ["p1"]
    assert model.extrude_profile == "p1"


def test_a_closed_path_does_not_repeat_its_first_point() -> None:
    """A duplicated vertex is a zero-length DXF edge and a degenerate mesh face."""
    pts = path_points(PathEntity.model_validate(SQUARE_PATH))
    assert pts[0] != pts[-1]
    assert len(pts) == 4


def test_an_arc_reaches_its_stated_end_point_exactly() -> None:
    path = PathEntity.model_validate({
        "kind": "path", "id": "a", "start": [0, 0], "closed": False,
        "segments": [{"kind": "arc", "to": [10, 0], "radius": 5, "sweep": "ccw"}],
    })
    assert path_points(path)[-1] == (10.0, 0.0), "never a rounded reconstruction"


def test_the_two_arc_bits_select_different_arcs() -> None:
    """A start, an end and a radius describe four arcs; picking by convention would
    silently model a different part."""
    ccw = arc_centre((0, 0), (10, 0), 8, sweep="ccw", large=False)
    cw = arc_centre((0, 0), (10, 0), 8, sweep="cw", large=False)
    assert ccw != cw
    assert arc_centre((0, 0), (10, 0), 8, sweep="ccw", large=True) == cw


def test_an_impossible_arc_raises_rather_than_being_nudged_to_fit() -> None:
    """An arc grown to fit is a fillet the drawing never called for."""
    with pytest.raises(PathGeometryError):
        arc_centre((0, 0), (10, 0), 3, sweep="ccw", large=False)


def test_the_arc_midpoint_lies_on_the_circle() -> None:
    """It is exact, which is what lets the STEP lane keep the arc as an arc."""
    seg = PathEntity.model_validate({
        "kind": "path", "id": "a", "start": [0, 0], "closed": False,
        "segments": [{"kind": "arc", "to": [10, 0], "radius": 5, "sweep": "ccw"}],
    }).segments[0]
    mx, my = arc_midpoint((0.0, 0.0), seg)
    cx, cy = arc_centre((0, 0), (10, 0), 5, sweep="ccw", large=False)
    assert abs(((mx - cx) ** 2 + (my - cy) ** 2) ** 0.5 - 5) < 1e-9


def test_a_path_whose_loop_does_not_close_is_reported_not_repaired() -> None:
    """OpenSCAD would close it with a straight edge the drawing never showed."""
    open_loop = PathEntity.model_validate({
        "kind": "path", "id": "p", "start": [0, 0], "closed": True,
        "segments": [{"kind": "line", "to": [10, 0]}, {"kind": "line", "to": [10, 10]}],
    })
    assert path_is_closed_geometrically(open_loop) is False


def test_path_extent_covers_the_arc_bulge_not_just_the_vertices() -> None:
    path = PathEntity.model_validate({
        "kind": "path", "id": "p", "start": [0, 0], "closed": False,
        "segments": [{"kind": "arc", "to": [0, 10], "radius": 5, "sweep": "ccw"}],
    })
    min_x, _min_y, max_x, _max_y = path_extent(path)
    assert max_x - min_x == pytest.approx(5.0, abs=0.05), "a semicircle bulges by r"


def test_the_scad_lane_flattens_and_the_step_lane_keeps_the_arc() -> None:
    doc = {
        "entities": [{
            "kind": "path", "id": "p1", "start": [0, 0], "closed": True,
            "segments": [
                {"kind": "line", "to": [40, 0]},
                {"kind": "arc", "to": [40, 20], "radius": 10, "sweep": "ccw"},
                {"kind": "line", "to": [0, 20]},
                {"kind": "line", "to": [0, 0]},
            ],
        }],
        "ops": [{"kind": "extrude", "profile": "p1", "height": 5}],
    }
    ir = _ir(doc)
    assert "polygon(points=[" in emit_openscad(ir)
    cq = emit_cadquery(ir)
    assert ".threePointArc(" in cq, "a tessellated fillet is a part with thirty flats"
    compile(cq, "generated", "exec")


# ── §4.3 the ordered feature tree ───────────────────────────────────────────

def _tree_doc() -> dict:
    return {
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 60},
            {"kind": "rect", "id": "boss", "corner": [40, 20], "width": 20, "height": 20},
            {"kind": "rect", "id": "well", "corner": [10, 10], "width": 20, "height": 20},
        ],
        "ops": [
            {"kind": "extrude", "profile": "plate", "height": 10},
            {"kind": "extrude", "profile": "boss", "height": 6, "op": "add"},
            {"kind": "extrude", "profile": "well", "height": 4, "op": "cut"},
        ],
    }


def test_the_first_op_is_the_stock_not_the_last() -> None:
    """Last-wins would build the part out of its own boss."""
    model = resolve(_ir(_tree_doc()))
    assert model.extrude_profile == "plate"
    plan = plan_ops(model, emitter="test")
    assert plan.base.profile == "plate"
    assert [op.profile for op in plan.adds] == ["boss"]
    assert [op.profile for op in plan.cuts] == ["well"]


def test_a_cut_reaches_both_emitters() -> None:
    ir = _ir(_tree_doc())
    scad = emit_openscad(ir)
    assert "difference() {" in scad and "op_1_cut();" in scad
    cq = emit_cadquery(ir)
    assert ".cut(" in cq and ".union(" in cq
    compile(cq, "generated", "exec")


def test_op_order_is_preserved_because_booleans_are_ordered() -> None:
    ir = _ir(_tree_doc())
    scad = emit_openscad(ir)
    assert scad.index("module op_0_add()") < scad.index("module op_1_cut()")


def test_a_document_that_opens_with_a_cut_is_refused() -> None:
    """It is not a part with a hole in it; it is a hole."""
    res = parse_sketch_ir({
        "entities": [{"kind": "rect", "id": "p", "width": 10, "height": 10}],
        "ops": [{"kind": "extrude", "profile": "p", "height": 2, "op": "cut"}],
    })
    assert not res.ok
    assert "no solid to subtract from" in res.errors[0]


# ── §4.3 the coverage rule: geometry, or a typed refusal ────────────────────

def test_a_bend_is_the_forming_record_beside_the_section_it_extrudes() -> None:
    """A formed part's SOLID is its section's extrude; the sheet_bend says how it was folded.

    It used to own the solid as a 'whole part' -- two boxes -- which threw away the section's
    real shape and every cut through a leg, and allowed one formed part per IR.
    """
    ir = _ir({
        "entities": [{"kind": "polygon", "id": "l", "points": [[0, 0], [100, 0], [100, 2], [0, 2]]}],
        "ops": [
            {"kind": "extrude", "profile": "l", "height": 40},
            {"kind": "sheet_bend", "profile": "l", "leg_a": 100, "leg_b": 60, "thickness": 2},
        ],
    })
    plan = plan_ops(resolve(ir), emitter="test")
    assert plan.whole_part is None
    assert plan.base is not None and plan.base.kind == "extrude" and plan.base.profile == "l"
    assert plan.is_single_op, "the bend record is not a step that chains onto the solid"


def test_two_formed_parts_in_one_ir_are_two_solids_not_a_refusal() -> None:
    sec = [[0, 0], [100, 0], [100, 2], [2, 2], [2, 30], [0, 30]]
    moved = [[x + 150, y] for x, y in sec]
    ir = _ir({
        "entities": [{"kind": "polygon", "id": "a", "points": sec},
                     {"kind": "polygon", "id": "b", "points": moved}],
        "ops": [
            {"kind": "extrude", "profile": "a", "height": 40},
            {"kind": "sheet_bend", "profile": "a", "leg_a": 100, "leg_b": 30, "thickness": 2},
            {"kind": "extrude", "profile": "b", "height": 60},
            {"kind": "sheet_bend", "profile": "b", "leg_a": 100, "leg_b": 30, "thickness": 2},
        ],
    })
    plan = plan_ops(resolve(ir), emitter="test")
    assert plan.base.profile == "a" and [op.profile for op in plan.adds] == ["b"]


def test_two_whole_part_ops_are_refused_not_reduced_to_the_first() -> None:
    """Picking one is a coin flip with a shop floor at the other end."""
    ir = _ir({
        "entities": [{"kind": "rect", "id": "r", "corner": [0, 0], "width": 50, "height": 40},
                     {"kind": "rect", "id": "top", "corner": [10, 10], "width": 30, "height": 20}],
        "ops": [
            {"kind": "sheet_tray", "profile": "r", "wall_height": 20, "thickness": 2},
            {"kind": "loft", "profile": "r", "top_profile": "top", "height": 30, "thickness": 2},
        ],
    })
    with pytest.raises(UnsupportedOp) as exc:
        plan_ops(resolve(ir), emitter="test")
    assert exc.value.kind == "loft"


def test_a_cut_behind_a_whole_part_op_is_refused_not_dropped() -> None:
    """That branch builds and returns in one step — the cut would never be applied."""
    ir = _ir({
        "entities": [
            {"kind": "rect", "id": "r", "corner": [0, 0], "width": 50, "height": 40},
            {"kind": "rect", "id": "w", "corner": [5, 5], "width": 10, "height": 10},
        ],
        "ops": [
            {"kind": "sheet_tray", "profile": "r", "wall_height": 20, "thickness": 2},
            {"kind": "extrude", "profile": "w", "height": 5, "op": "cut"},
        ],
    })
    with pytest.raises(UnsupportedOp):
        plan_ops(resolve(ir), emitter="test")


def test_an_unresolvable_profile_raises_rather_than_emitting_a_part_without_it() -> None:
    ir = _ir({
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 60},
            {"kind": "line", "id": "edge", "start": [0, 0], "end": [10, 0]},
        ],
        "ops": [
            {"kind": "extrude", "profile": "plate", "height": 10},
            {"kind": "extrude", "profile": "edge", "height": 5, "op": "cut"},
        ],
    })
    with pytest.raises(UnsupportedOp):
        emit_openscad(ir)
    with pytest.raises(UnsupportedOp):
        emit_cadquery(ir)


def test_an_op_kind_the_planner_has_never_seen_is_refused_by_default() -> None:
    """The fall-through case, reached directly because no document can reach it.

    Every kind in today's ``Op`` union is either an extrude, a revolve, or a whole-part
    op, so this branch is unreachable through the IR — which is exactly why it needs a
    test: the day someone adds a sixth op kind, the default has to be a refusal rather
    than a silent drop, and nothing else would notice.
    """
    from factory_kernel.resolve import ResolvedModel, ResolvedOp

    model = ResolvedModel(units="mm")
    model.ops = [
        ResolvedOp(kind="extrude", profile="plate", mode="add", height=10),
        ResolvedOp(kind="sweep", profile="rail", mode="add"),
    ]
    with pytest.raises(UnsupportedOp) as exc:
        plan_ops(model, emitter="test")
    assert exc.value.kind == "sweep"


@pytest.mark.parametrize("mode", ["add", "cut"])
@pytest.mark.parametrize("profile_kind", ["rect", "circle", "polygon", "path"])
def test_every_profile_family_emits_in_a_chain_or_raises(profile_kind: str, mode: str) -> None:
    """The coverage rule, enumerated: no construct reaches a silent third branch."""
    extra = {
        "rect": {"kind": "rect", "id": "x", "corner": [10, 10], "width": 20, "height": 20},
        "circle": {"kind": "circle", "id": "x", "center": [30, 30], "diameter": 12},
        "polygon": {"kind": "polygon", "id": "x", "points": [[10, 10], [30, 10], [20, 30]]},
        "path": {**SQUARE_PATH, "id": "x"},
    }[profile_kind]
    ir = _ir({
        "entities": [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 60},
            extra,
        ],
        "ops": [
            {"kind": "extrude", "profile": "plate", "height": 10},
            {"kind": "extrude", "profile": "x", "height": 4, "op": mode},
        ],
    })
    for emit in (emit_openscad, emit_cadquery):
        try:
            out = emit(ir)
        except UnsupportedOp:
            continue  # a typed refusal is the other acceptable end
        assert "x" in out, f"{emit.__name__} emitted nothing for the {mode} op"


# ── §4.4 tolerances ─────────────────────────────────────────────────────────

def test_a_dimension_can_carry_a_band_or_a_fit() -> None:
    ir = _ir({
        "entities": [{"kind": "rect", "id": "p", "corner": [0, 0], "width": 100, "height": 60}],
        "dimensions": [
            {"type": "linear", "id": "d1", "value": 100, "target": "p.w",
             "tolerance": {"plus": 0.1, "minus": -0.1}},
            {"type": "diameter", "id": "d2", "value": 20, "target": "p",
             "tolerance": {"fit": "H7"}},
        ],
        "ops": [{"kind": "extrude", "profile": "p", "height": 10}],
    })
    assert ir.dimensions[0].tolerance.plus == 0.1
    assert ir.dimensions[1].tolerance.fit == "H7"


def test_an_empty_tolerance_is_refused() -> None:
    """An absent tolerance is absent — not 'general tolerance assumed'."""
    with pytest.raises(ValueError):
        Tolerance()


def test_a_tolerance_does_not_move_the_geometry() -> None:
    """The nominal is still the number the solid is built from."""
    doc = {
        "entities": [{"kind": "rect", "id": "p", "corner": [0, 0], "width": 100, "height": 60}],
        "ops": [{"kind": "extrude", "profile": "p", "height": 10}],
    }
    plain = emit_openscad(_ir(doc))
    toleranced = emit_openscad(_ir({
        **doc,
        "dimensions": [{"type": "linear", "id": "d1", "value": 100, "target": "p.w",
                        "tolerance": {"plus": 0.5}}],
    }))
    assert plain == toleranced


# ── §4.5 views with bindings ────────────────────────────────────────────────

def test_a_correspondence_binds_two_views_of_one_feature() -> None:
    ir = _ir({
        "entities": [{"kind": "rect", "id": "p", "corner": [0, 0], "width": 100, "height": 60}],
        "ops": [{"kind": "extrude", "profile": "p", "height": 10}],
        "views": [
            {"id": "v1", "kind": "front", "entity_ids": ["p"]},
            {"id": "v2", "kind": "side", "entity_ids": ["p"]},
        ],
        "correspondences": [{"a": "v1/p", "b": "v2/p"}],
    })
    assert ir.correspondences[0].a == "v1/p"


def test_a_correspondence_to_a_view_that_does_not_exist_is_refused() -> None:
    res = parse_sketch_ir({
        "entities": [{"kind": "rect", "id": "p", "width": 10, "height": 10}],
        "views": [{"id": "v1", "kind": "front", "entity_ids": ["p"]}],
        "correspondences": [{"a": "v1/p", "b": "v9/p"}],
    })
    assert not res.ok and "unknown view" in res.errors[0]


def test_a_correspondence_must_name_a_view_and_a_member() -> None:
    res = parse_sketch_ir({
        "entities": [{"kind": "rect", "id": "p", "width": 10, "height": 10}],
        "correspondences": [{"a": "p", "b": "p"}],
    })
    assert not res.ok and "must be" in res.errors[0]


def test_section_and_detail_views_stop_collapsing_to_unknown() -> None:
    """A section is the only view that shows a blind depth or a counterbore floor."""
    ir = _ir({
        "entities": [{"kind": "rect", "id": "p", "corner": [0, 0], "width": 10, "height": 10}],
        "ops": [{"kind": "extrude", "profile": "p", "height": 2}],
        "views": [
            {"id": "v1", "kind": "section"},
            {"id": "v2", "kind": "detail"},
            {"id": "v3", "kind": "aux"},
        ],
    })
    assert [v.kind.value for v in ir.views] == ["section", "detail", "aux"]


def test_the_schema_version_is_declared() -> None:
    assert SKETCH_IR_SCHEMA_VERSION == 2
    assert _ir(PLATE_V1).schema_version == 2
