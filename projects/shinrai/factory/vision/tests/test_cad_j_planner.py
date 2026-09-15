"""CAD-J planner unit tests."""
from __future__ import annotations

import sys
from pathlib import Path

VISION = Path(__file__).resolve().parents[1]
KERNEL = VISION.parent / "kernel"
for p in (KERNEL, VISION):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from cad_j_planner import (  # noqa: E402
    build_cad_j_output,
    build_cad_j_reflection,
    reflection_training_record,
)
from factory_kernel.constraint_graph import build_constraint_graph  # noqa: E402


def test_reflection_never_fabricate_on_unresolved():
    ocr = "plate t=2"
    graph = build_constraint_graph(ocr, part_family="plate")
    refl = build_cad_j_reflection(ocr_text=ocr, graph=graph, part_family="plate")
    target = refl["target_reflection"]
    assert target["next_action"] in ("need_review", "ask_operator")
    assert refl["policy"] == "never_fabricate_missing_dimensions"
    assert any(u["policy"] == "ask_or_flag_do_not_guess" for u in target["unknowns"])


def test_reflection_emit_on_confident_plate():
    ocr = "120 x 80 t=10 6-φ7 P=20 X offset=10 Y offset=40"
    graph = build_constraint_graph(ocr, part_family="plate")
    refl = build_cad_j_reflection(
        ocr_text=ocr,
        graph=graph,
        verify_ok=True,
    )
    target = refl["target_reflection"]
    assert target["part_type"] == "sheet_metal_plate"
    assert target["next_action"] == "emit_cad_ir_then_validate"
    assert target["next_action"] != "skip_vlm_deterministic"
    assert any(f["type"] == "base_plate" for f in target["features"])


def test_output_qa_bundle():
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "r1", "width": 120, "height": 80}],
        "ops": [{"kind": "extrude", "profile": "r1", "height": 10}],
        "clarify": [],
    }
    out = build_cad_j_output(
        ir,
        verify_report={"ok": True, "score": 0.85, "part_family": "plate"},
        scad_bytes=200,
        step_available=True,
        cadquery_available=True,
    )
    assert out["qa_checks"]["dimension_match"] is True
    assert out["qa_checks"]["step_export"] is True


def test_training_record_shape():
    refl = build_cad_j_reflection(ocr_text="120 x 80", part_family="plate", confidence=0.5)
    rec = reflection_training_record(
        sample_id="t1",
        source_path="test.pdf",
        ocr_text="120 x 80",
        reflection=refl,
        status="needs_clarify",
    )
    assert rec["target_reflection"]["part_type"]
    assert rec["policy"] == "never_fabricate_missing_dimensions"
