"""Tests for constraint graph + IR synthesis (Pipeline A)."""

from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.ir_from_constraints import ir_from_constraints
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import verify_sketch_ir


def test_plate_hole_count_without_layout_fails_closed():
    ocr = "120mm x 80mm t=10 4-φ7 板厚10mm"
    graph = build_constraint_graph(ocr, part_family="plate")
    ir_dict, conf = ir_from_constraints(graph, ocr)
    assert ir_dict is not None
    assert conf >= 0.7
    parsed = parse_sketch_ir(ir_dict)
    assert not parsed.ok and parsed.ir is not None
    assert parsed.ir.entities[0].kind == "rect"
    assert len(parsed.ir.features) == 0
    assert any(c.code == "hole_pattern_unresolved" for c in parsed.ir.clarify)
    report = verify_sketch_ir(parsed.ir, ocr_text=ocr)
    assert report.part_family in ("plate", "unknown")


def test_plate_grid_holes_use_pitch_offsets():
    ocr = (
        "plate 120 x 80 SPHC 3.2t "
        "2x2-φ7 X pitch=60 Y pitch=40 X offset=30 Y offset=20"
    )
    graph = build_constraint_graph(ocr, part_family="plate")
    ir_dict, _ = ir_from_constraints(graph, ocr)
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ok and parsed.ir is not None
    assert [list(h.center) for h in parsed.ir.features] == [
        [30.0, 20.0],
        [90.0, 20.0],
        [30.0, 60.0],
        [90.0, 60.0],
    ]


def test_l_profile_bend_ir():
    ocr = "L型ブラケット 曲げ 90° 100mm 60mm t=2 R=2 板金"
    graph = build_constraint_graph(
        ocr,
        part_family="l_profile",
        bend={"leg_a": 100, "leg_b": 60, "thickness": 2, "radius": 2, "angle_deg": 90, "width": 40},
    )
    ir_dict, conf = ir_from_constraints(graph, ocr)
    assert ir_dict is not None
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ok and parsed.ir is not None
    assert any(e.kind == "polygon" for e in parsed.ir.entities)
    assert any(op.kind == "sheet_bend" for op in parsed.ir.ops)
    # Extrude must be bracket WIDTH (>> sheet thickness), not t=2.
    extrude = next(op for op in parsed.ir.ops if op.kind == "extrude")
    assert float(extrude.height) >= 20.0
    report = verify_sketch_ir(parsed.ir, ocr_text=ocr)
    assert not any(i.code == "bend_geometry" for i in report.issues)


def test_thin_l_profile_extrude_normalized_at_resolve():
    """Legacy IRs that extruded by sheet thickness must still render as a solid."""
    from factory_kernel.resolve import resolve

    ir_dict = {
        "units": "mm",
        "entities": [
            {
                "kind": "polygon",
                "id": "l_profile",
                "points": [[0, 0], [247.6, 0], [247.6, 1.6], [1.6, 1.6], [1.6, 77], [0, 77]],
            }
        ],
        "dimensions": [
            {"type": "linear", "id": "leg_a", "value": 247.6, "target": "l_profile"},
            {"type": "linear", "id": "leg_b", "value": 77.0, "target": "l_profile"},
        ],
        "features": [],
        "ops": [
            {"kind": "extrude", "profile": "l_profile", "height": 1.6},
            {"kind": "sheet_bend", "profile": "l_profile", "angle_deg": 90, "radius": 1, "axis": "edge_0"},
        ],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    model = resolve(parsed.ir)
    assert model.extrude_height is not None and model.extrude_height >= 25.0


def test_plate_wxh_pattern():
    ocr = "plate 120 x 80 t=10 φ7"
    graph = build_constraint_graph(ocr, part_family="plate")
    ir_dict, conf = ir_from_constraints(graph, ocr)
    assert ir_dict is not None
    assert ir_dict["entities"][0]["width"] == 120
    assert ir_dict["entities"][0]["height"] == 80


def test_shaft_graph_confidence():
    ocr = "Hohlwelle φ50 φ30 L=120mm shaft stepped"
    graph = build_constraint_graph(ocr, part_family="shaft")
    assert graph.confidence >= 0.8
    ir_dict, _ = ir_from_constraints(graph, ocr)
    assert ir_dict is not None
    assert any(op.get("kind") == "revolve" for op in ir_dict.get("ops") or [])
