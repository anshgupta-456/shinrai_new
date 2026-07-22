"""Rect cutout emit + invalid geometry scrub."""
from __future__ import annotations

from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.verify import verify_sketch_ir


def test_rect_cutout_emits_difference():
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 50}],
        "dimensions": [],
        "features": [
            {
                "kind": "rect_cutout",
                "id": "slot1",
                "corner": [10, 10],
                "width": 20,
                "height": 15,
            }
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3}],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ok, parsed.errors
    scad = emit_openscad(parsed.ir)
    assert "difference()" in scad
    assert "cut_w_slot1" in scad or "cut_w" in scad


def test_scrub_zero_hole_diameter_needs_clarify():
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 50}],
        "dimensions": [],
        "features": [{"kind": "hole", "id": "h1", "center": [50, 25], "diameter": 0.0}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2}],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert not parsed.ok
    assert parsed.ir is not None
    assert not any(getattr(f, "kind", None) == "hole" for f in parsed.ir.features)


def test_slot_keywords_without_cutouts_fail_verify():
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 50}],
        "dimensions": [],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2}],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ok
    report = verify_sketch_ir(parsed.ir, ocr_text="plate 100x50 with slot cutout opening")
    assert not report.ok
    assert any(i.code == "complex_drawing" for i in report.issues)


def test_tolerance_marks_degraded_not_ok():
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 50}],
        "dimensions": [{"type": "linear", "id": "w", "value": 100, "target": "plate.w"}],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2}],
        "metadata": {"vision_degraded": True},
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ok
    rows = build_tolerance_report(parsed.ir)
    assert rows
    assert all(not r["ok"] for r in rows)


def test_scrub_zero_extrude_height_needs_clarify_not_failed():
    # K-027: a VLM-stamped height:0 must not fail-close the whole IR
    res = parse_sketch_ir({
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 50}],
        "dimensions": [],
        "features": [{"kind": "hole", "id": "h1", "center": [50, 25], "diameter": 10}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 0}],
    })
    assert res.ir is not None, res.errors
    assert res.ir.entities and res.ir.features
    assert res.ir.ops == []
    assert any(c.code == "material_thickness" for c in res.clarify)
