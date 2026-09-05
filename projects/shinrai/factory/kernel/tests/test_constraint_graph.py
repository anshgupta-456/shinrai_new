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


def test_disk_flange_concentric_ir():
    """SUS304-style flange: OD/PCD/bore circles + 6 bolt holes — not a flat 80×50 plate."""
    ocr = (
        "フランジ SUS304 "
        "φ100 φ80 φ62 φ59 "
        "6-φ9 P.C.D 80 60° "
        "t=10"
    )
    graph = build_constraint_graph(ocr, part_family="disk")
    ir_dict, conf = ir_from_constraints(graph, ocr)
    assert ir_dict is not None
    assert conf >= 0.5
    ents = ir_dict["entities"]
    assert ents[0]["kind"] == "circle"
    assert ents[0]["id"] == "disk"
    assert float(ents[0]["diameter"]) == 100.0
    assert not any(e.get("kind") == "rect" for e in ents)
    circles = [e for e in ents if e["kind"] == "circle"]
    assert {float(c["diameter"]) for c in circles} >= {100.0, 80.0, 62.0} or {100.0, 80.0, 59.0}
    feats = ir_dict["features"]
    bolts = [f for f in feats if f["id"].startswith("h")]
    assert len(bolts) == 6
    assert all(abs(float(f["diameter"]) - 9.0) < 0.01 for f in bolts)
    bore = next((f for f in feats if f["id"] == "bore"), None)
    assert bore is not None
    assert float(bore["diameter"]) in (59.0, 62.0)
    extrude = next(op for op in ir_dict["ops"] if op["kind"] == "extrude")
    assert float(extrude["height"]) == 10.0
    assert extrude["profile"] == "disk"
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    assert parsed.ir.entities[0].kind == "circle"


# ── the W x H outline callout, and the three things that are not one ────────
#
# Scored on the five customer STL pairs (2026-09-05): three of the five bound their plate
# extent at rank `ocr_callout` — the highest a printed number can have — and were 79 %,
# 95 % and 97 % wrong. Not missing evidence: the WRONG printed number, taken because
# `_wxh_callout` returned the first `W x H` in a flat OCR blob.

from factory_kernel.ir_from_constraints import _wxh_callout  # noqa: E402


def test_a_stock_section_is_not_the_outline():
    """`57 x 50 x 180` is a length of bar. Measured on normaldrawing_1: this returned
    57 x 50 for an 1150 x 600 part — a 95 % error — while the sheet's own 1150 sat in the
    same text."""
    assert _wxh_callout("5 100 475 100 1150 - 57x 50xl80") is None


def test_an_ocr_garbled_third_term_is_still_a_third_term():
    """Japanese OCR reads the second `x` of `16x20x2` as the katakana `メ`. Measured on
    normaldrawing_2, where that slipped a digits-only guard and gave 6 x 20 for a
    762 x 220 part — 97 %."""
    assert _wxh_callout("20 20 70 1 20 I6x 20\u30e12 \u3067 - 20") is None


def test_a_counted_box_section_is_not_the_outline():
    """`2-口101.6x370` is two lengths of box section. Measured on complex_drawing_2:
    101.6 x 370 for a 600 x 480 part — 79 %."""
    assert _wxh_callout("500 51 20 2-\u53e3101.6\u00d7370 31.65 531.6") is None


def test_a_hole_grid_is_not_the_outline():
    """The guard that was already here, kept under test."""
    assert _wxh_callout("plate 2x3-\u03c66 SUS") is None


def test_a_real_outline_callout_still_binds():
    """The mutation guard. These rejections must not swallow the case the matcher exists
    for — otherwise every plate that DOES print its size loses its rank-5 evidence."""
    assert _wxh_callout("\u6750\u8cea SUS304 t6  495 x 660  \u6570\u91cf 1") == (495.0, 660.0)
    assert _wxh_callout("PLATE 186 x 80 mm t8") == (186.0, 80.0)
    # and the FIRST valid outline wins, even when stock callouts follow it
    assert _wxh_callout("300 x 200 then 50 x 40 x 10") == (300.0, 200.0)
