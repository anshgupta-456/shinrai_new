"""Verify gates for SketchIR extraction quality."""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import (
    build_shaft_ir_from_ocr,
    infer_part_family,
    verify_sketch_ir,
)


def test_infer_shaft_from_hohlwelle_ocr():
    text = "Hohlwelle 120 mm L=170 Ø80 Ø40"
    assert infer_part_family(text) == "shaft"


def test_topology_mismatch_plate_on_shaft():
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 50}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 100, "target": "plate"},
            {"type": "linear", "id": "h", "value": 50, "target": "plate"},
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 170}],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    report = verify_sketch_ir(parsed.ir, ocr_text="Hohlwelle 120 Ø80 Ø40 L=170")
    assert not report.ok
    assert any(i.code == "topology_mismatch" for i in report.issues)


def test_shaft_ir_from_ocr_builds_revolve():
    text = "Hohlwelle L=170 mm Ø80 Ø40"
    shaft = build_shaft_ir_from_ocr(text)
    assert shaft is not None
    assert shaft["ops"][0]["kind"] == "revolve"
    parsed = parse_sketch_ir(shaft)
    assert parsed.ok
    assert parsed.ir is not None
    report = verify_sketch_ir(parsed.ir, ocr_text=text)
    assert report.part_family == "shaft"
    assert not any(i.code == "topology_mismatch" for i in report.issues)


def test_plate_passes_verify():
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 50}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 100, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 50, "target": "plate.h"},
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 10}],
    }
    parsed = parse_sketch_ir(ir_dict)
    report = verify_sketch_ir(parsed.ir, ocr_text="plate 100 x 50 t=10")
    assert report.ok
    assert report.part_family in {"plate", "unknown"}
