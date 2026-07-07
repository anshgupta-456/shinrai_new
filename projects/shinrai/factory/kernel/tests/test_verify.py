"""Verify gates for SketchIR extraction quality."""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import (
    _expected_feature_count,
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


def test_degraded_single_flat_plate_fails_verify():
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 2507, "height": 2026}],
        "dimensions": [
            {"type": "linear", "id": "ocr_w", "value": 2507, "target": "plate.w"},
            {"type": "linear", "id": "ocr_h", "value": 2026, "target": "plate.h"},
        ],
        "features": [],
        "ops": [],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    report = verify_sketch_ir(
        parsed.ir,
        ocr_text="見積回答 2026年 3月3日 No.1332-0011 TEL 048-222-9830",
        vision_degraded=True,
    )
    assert not report.ok
    assert any(i.code == "degraded_flat_plate" for i in report.issues)


def test_degraded_single_disk_fails_verify():
    """A lone disk from the OCR fallback (the ø11-counterbore-as-part bug) must fail."""
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "circle", "id": "disk", "center": [0, 0], "diameter": 11.0}],
        "dimensions": [{"type": "diameter", "id": "ocr_d", "value": 11.0, "target": "disk"}],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "disk", "height": 3.0}],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    report = verify_sketch_ir(
        parsed.ir,
        ocr_text="2-ø7 キリ通し ø11 ザグリ深さ2 4-ø7 キリ通し ø11 272 200",
        vision_degraded=True,
    )
    assert not report.ok
    assert any(i.code == "degraded_disk" for i in report.issues)


def test_feature_count_underfit_fails_even_when_not_degraded():
    """Drawing calls out 2-ø7 + 4-ø7 = 6 holes; a 1-hole model must be blocked."""
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 272, "height": 200}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 272, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 200, "target": "plate.h"},
        ],
        "features": [{"kind": "hole", "id": "h1", "center": [136, 100], "diameter": 7.0}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 9}],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    report = verify_sketch_ir(
        parsed.ir,
        ocr_text="2-ø7 キリ通し 4-ø7 キリ通し ø11 ザグリ",
    )
    assert not report.ok
    assert any(i.code == "feature_count_underfit" for i in report.issues)


def test_bend_keywords_block_flat_plate():
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 230, "height": 230}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 230, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 230, "target": "plate.h"},
        ],
        "features": [{"kind": "hole", "id": "h1", "center": [115, 115], "diameter": 10}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 20}],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    report = verify_sketch_ir(
        parsed.ir,
        ocr_text="1. 77 ブラケット 曲げ 板金\n2. BOX 230 x 160",
    )
    assert not report.ok
    assert any(i.code == "bend_geometry" for i in report.issues)
    assert any(i.code == "multi_part_drawing" for i in report.issues)


def test_simple_plate_without_bend_keywords_passes():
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
    report = verify_sketch_ir(parsed.ir, ocr_text="flat plate 100 x 50 t=10")
    assert report.ok


def test_dimension_pairs_not_counted_as_hole_pattern():
    """Plate size lines like 154 x 70 must not inflate expected hole count."""
    text = "plate 154 x 70 mm\n227 x 10\nside view 154"
    assert _expected_feature_count(text) == 0


def test_plate_with_full_hole_pattern_passes():
    """Same drawing but all 6 holes modeled — must not trip the underfit gate."""
    holes = [
        {"kind": "hole", "id": f"h{i}", "center": [40 + i * 30, 100], "diameter": 7.0}
        for i in range(6)
    ]
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 272, "height": 200}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 272, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 200, "target": "plate.h"},
        ],
        "features": holes,
        "ops": [{"kind": "extrude", "profile": "plate", "height": 9}],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    report = verify_sketch_ir(parsed.ir, ocr_text="2-ø7 4-ø7")
    assert not any(i.code == "feature_count_underfit" for i in report.issues)
