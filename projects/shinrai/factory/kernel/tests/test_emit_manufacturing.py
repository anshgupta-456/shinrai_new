"""CadQuery + DXF emitter tests."""
from __future__ import annotations

import ast

from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.emit_dxf import emit_dxf
from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.ir_from_constraints import ir_from_constraints
from factory_kernel.ir import parse_sketch_ir


def _plate_ir() -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 50}],
        "dimensions": [],
        "features": [{"kind": "hole", "id": "h1", "center": [50, 25], "diameter": 8}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3}],
    }


def test_emit_cadquery_parses():
    parsed = parse_sketch_ir(_plate_ir())
    assert parsed.ok
    src = emit_cadquery(parsed.ir)
    assert "import cadquery as cq" in src
    assert "def build()" in src
    ast.parse(src)


def test_emit_dxf_contains_entities():
    parsed = parse_sketch_ir(_plate_ir())
    dxf = emit_dxf(parsed.ir)
    assert "SECTION" in dxf
    assert "LWPOLYLINE" in dxf
    assert "CIRCLE" in dxf
    assert dxf.strip().endswith("EOF")


def test_hopper_emits_loft_step_scad_and_unfold():
    ocr = "HOPPER top 300 x 200 bottom 120 x 80 Height: 340 SPHC 3.2t"
    graph = build_constraint_graph(ocr, part_family="hopper")
    ir_dict, _ = ir_from_constraints(graph, ocr)
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ok and parsed.ir is not None
    assert any(op.kind == "loft" for op in parsed.ir.ops)
    cq = emit_cadquery(parsed.ir)
    scad = emit_openscad(parsed.ir)
    dxf = emit_dxf(parsed.ir)
    assert ".loft(combine=True)" in cq
    assert "hull()" in scad
    assert dxf.count("LWPOLYLINE") >= 5
    ast.parse(cq)


def test_tray_emits_formed_walls_and_cross_unfold():
    ocr = "TRAY bottom 300 x 200 wall height=50 SPHC 2.3t"
    graph = build_constraint_graph(ocr, part_family="tray")
    ir_dict, _ = ir_from_constraints(graph, ocr)
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ok and parsed.ir is not None
    cq = emit_cadquery(parsed.ir)
    dxf = emit_dxf(parsed.ir)
    assert "part = part.union(_slab(0, 0, width, thickness, wall))" in cq
    assert "BEND" in dxf
    ast.parse(cq)


def test_a_tray_keeps_the_holes_its_bottom_shows():
    """The five-box tray returned before any hole was cut; the bottom is the plan view."""
    ocr = "TRAY bottom 300 x 200 wall height=50 SPHC 2.3t"
    graph = build_constraint_graph(ocr, part_family="tray")
    ir_dict, _ = ir_from_constraints(graph, ocr)
    ir_dict["features"] = [{"kind": "hole", "id": "h1", "center": [150, 100], "diameter": 12}]
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ok and parsed.ir is not None
    cq = emit_cadquery(parsed.ir)
    body = cq[cq.index("def build"):cq.index("return part")]
    assert ".center(150, 100).circle(12 / 2)" in body
    scad = emit_openscad(parsed.ir)
    assert "difference()" in scad and "cylinder(h=t+2, d=12)" in scad
    ast.parse(cq)


def test_sheet_bend_extrudes_its_section_with_true_bend_arcs_and_a_bend_line():
    ocr = "L型ブラケット 100 x 60 width 40 SPHC 2.0t"
    graph = build_constraint_graph(
        ocr,
        part_family="l_profile",
        bend={"leg_a": 100, "leg_b": 60, "thickness": 2, "radius": 2, "angle_deg": 90, "width": 40},
    )
    ir_dict, _ = ir_from_constraints(graph, ocr)
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ok and parsed.ir is not None
    cq = emit_cadquery(parsed.ir)
    # The section itself, with its bend as a cylindrical face -- not two boxes glued at a corner.
    assert "horizontal.union(vertical)" not in cq
    assert ".threePointArc(" in cq and ".extrude(extrude_h_l_profile)" in cq
    ast.parse(cq)
    assert "BEND" in emit_dxf(parsed.ir)
