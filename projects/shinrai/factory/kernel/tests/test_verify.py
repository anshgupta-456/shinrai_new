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


def test_panel_with_hole_diameters_not_shaft():
    """Panel OCR often lists view/hole diameters — must not force shaft family."""
    text = "CR Arピュリファイアパネル 片研 t=2.0mm\nØ60 Ø40 Ø20 plate 370 x 101.6"
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 370, "height": 101.6}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 370, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 101.6, "target": "plate.h"},
        ],
        "features": [{"kind": "hole", "id": "h1", "center": [185, 50.8], "diameter": 9}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2}],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    assert infer_part_family(text, parsed.ir) == "plate"
    report = verify_sketch_ir(parsed.ir, ocr_text=text, vision_degraded=True)
    assert report.part_family == "plate"
    assert not any(i.code in {"topology_mismatch", "degraded_shaft"} for i in report.issues)


def test_operator_confirmed_does_not_bypass_underfit():
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 370, "height": 101.6}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 370, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 101.6, "target": "plate.h"},
        ],
        "features": [{"kind": "hole", "id": "h1", "center": [185, 50.8], "diameter": 9}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2}],
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    report = verify_sketch_ir(
        parsed.ir,
        ocr_text="パネル t=2.0mm 8-M4 14-M4",
        vision_degraded=True,
        operator_confirmed=True,
    )
    assert not report.ok
    assert any(i.code == "feature_count_underfit" and i.severity == "error" for i in report.issues)


def test_cv_circle_count_triggers_underfit_when_vlm_undercounts():
    """The 32%-recall fix: deterministic CV detected 6 circles but the VLM modeled
    one hole. Even with NO OCR callout, the CV signal must trip feature_count_underfit
    so the operator reviews the missed pattern rather than shipping a 1-hole part."""
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 200, "height": 200}],
        "dimensions": [{"type": "diameter", "id": "d", "value": 14, "target": "h1"}],
        "features": [{"kind": "hole", "id": "h1", "center": [100, 100], "diameter": 14}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 10}],
        "metadata": {"ocr_text": "200 200 Ø14", "cv_circle_count": 6},
    }
    parsed = parse_sketch_ir(ir_dict)
    report = verify_sketch_ir(parsed.ir, ocr_text="200 200 Ø14")
    assert not report.ok
    assert any(i.code == "feature_count_underfit" for i in report.issues)


def test_cv_circle_count_matching_model_does_not_false_alarm():
    """A disk (outer profile ring + one hole) reads 2 circles on CV and 2 features on
    the IR (1 circle entity + 1 hole) — the +1 slack keeps this quiet. No false alarm."""
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "circle", "id": "disk", "center": [50, 50], "diameter": 100}],
        "dimensions": [{"type": "diameter", "id": "d", "value": 20, "target": "h1"}],
        "features": [{"kind": "hole", "id": "h1", "center": [50, 50], "diameter": 20}],
        "ops": [{"kind": "extrude", "profile": "disk", "height": 5}],
        "metadata": {"ocr_text": "Ø100 Ø20 t=5", "cv_circle_count": 2},
    }
    parsed = parse_sketch_ir(ir_dict)
    report = verify_sketch_ir(parsed.ir, ocr_text="Ø100 Ø20 t=5")
    assert not any(i.code == "feature_count_underfit" for i in report.issues)


def test_operator_confirmed_does_not_bypass_multi_part():
    ir_dict = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 50}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 100, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 50, "target": "plate.h"},
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3}],
        "metadata": {"operator_confirmed": True},
    }
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    report = verify_sketch_ir(
        parsed.ir,
        ocr_text="① PLATE 100 x 50\n② BRACKET 80 x 30",
        operator_confirmed=True,
    )
    assert not report.ok
    assert any(i.code == "multi_part_drawing" and i.severity == "error" for i in report.issues)


def test_count_labeled_parts_pixelrag_circled():
    from factory_kernel.verify import _count_labeled_parts

    text = "### 3.1 Item ①: L-Bracket\n*Label: ① L型*\n### 3.2 Item ②: Box\n*Label: ② BOX*"
    assert _count_labeled_parts(text) >= 2


def test_bend_repair_builds_l_profile():
    from factory_kernel.cad_j_repair import repair_ir_from_verify

    ocr = "① L型 ブラケット Overall Length 227 Overall Height 157 Thickness 10 R4.5\n② BOX 230 x 160"
    flat = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "box", "corner": [0, 0], "width": 230, "height": 227}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 230, "target": "box.w"},
            {"type": "linear", "id": "h", "value": 227, "target": "box.h"},
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "box", "height": 2}],
        "clarify": [],
        "metadata": {},
    }
    repaired = repair_ir_from_verify(flat, ocr)
    assert any(o.get("kind") == "sheet_bend" for o in (repaired.get("ops") or []))
    parsed = parse_sketch_ir(repaired)
    assert parsed.ir is not None
    report = verify_sketch_ir(parsed.ir, ocr_text=ocr)
    assert not any(i.code == "bend_geometry" and i.severity == "error" for i in report.issues)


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


# ── a dimension pointing at a feature that was never created ────────────────
#
# complex_drawing_1, 2026-09-05: the reader returned the plate EXACTLY (495 x 660 x 6, all
# three matching geometry) plus nine linear dimensions targeting h1..h9 — and no features at
# all. Nine holes dimensioned, none placed. The refusal was correct (a hole-less plate is
# 1,960,200 mm3 against the customer's 1,943,474) but it arrived as `dimension_mismatch`,
# "N dimension(s) do not match resolved geometry", which reads as *our numbers disagree*
# rather than *the reader skipped the holes*.


def _plate_with_dangling_hole_dims(n: int) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 495, "height": 660}],
        "dimensions": (
            [
                {"type": "linear", "id": "w", "value": 495, "target": "plate.w"},
                {"type": "linear", "id": "h", "value": 660, "target": "plate.h"},
                {"type": "linear", "id": "t", "value": 6, "target": "plate.t"},
            ]
            + [
                {"type": "linear", "id": f"d{i}", "value": 100 + i, "target": f"h{i}"}
                for i in range(1, n + 1)
            ]
        ),
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6, "op": "add"}],
    }


def test_dimensions_targeting_features_that_were_never_placed_underfit():
    parsed = parse_sketch_ir(_plate_with_dangling_hole_dims(9))
    assert parsed.ir is not None
    report = verify_sketch_ir(parsed.ir, ocr_text="")
    codes = {i.code for i in report.issues}
    assert "feature_count_underfit" in codes, codes
    msg = next(i.message_en for i in report.issues if i.code == "feature_count_underfit")
    assert "9" in msg, msg


def test_a_consistent_plate_does_not_underfit():
    """The mutation guard: same plate, same three dimensions, no dangling targets. Nothing
    may fire — otherwise the check would refuse every correct flat plate."""
    ir_dict = _plate_with_dangling_hole_dims(0)
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    report = verify_sketch_ir(parsed.ir, ocr_text="")
    assert "feature_count_underfit" not in {i.code for i in report.issues}


def test_a_dimension_on_a_feature_that_exists_is_not_dangling():
    """A hole that WAS placed and dimensioned is the normal case and must stay silent."""
    ir_dict = _plate_with_dangling_hole_dims(0)
    ir_dict["features"] = [
        {"kind": "hole", "id": "h1", "center": [100, 100], "diameter": 8},
        {"kind": "hole", "id": "h2", "center": [200, 100], "diameter": 8},
    ]
    ir_dict["dimensions"] += [
        {"type": "linear", "id": "d1", "value": 100, "target": "h1"},
        {"type": "linear", "id": "d2", "value": 200, "target": "h2"},
    ]
    parsed = parse_sketch_ir(ir_dict)
    assert parsed.ir is not None
    report = verify_sketch_ir(parsed.ir, ocr_text="")
    assert "feature_count_underfit" not in {i.code for i in report.issues}
