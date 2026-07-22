"""Tests for sketch copilot instruct planner."""
from factory_kernel.instruct import plan_instruction, source_corpus, value_in_source


def _plate_ir() -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 80, "height": 50}],
        "dimensions": [
            {"type": "linear", "id": "d_w", "value": 80, "target": "plate.w"},
            {"type": "linear", "id": "d_h", "value": 50, "target": "plate.h"},
        ],
        "features": [{"kind": "hole", "id": "h1", "center": [40, 25], "diameter": 10}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 10}],
        "metadata": {"ocr_text": "80 mm 50 mm φ10 t=10"},
    }


def test_source_correction_when_value_in_ocr():
    ir = _plate_ir()
    r = plan_instruction("Set hole diameter to 10 mm", ir, confirm=False)
    assert r["status"] == "apply"
    assert r["ir"]["features"][0]["diameter"] == 10


def test_confirm_required_when_addition_not_in_source():
    ir = _plate_ir()
    r = plan_instruction("Change hole to 12 mm", ir, confirm=False)
    assert r["status"] == "confirm_required"
    assert r["pending"][0]["kind"] == "operator_addition"


def test_operator_addition_applies_with_confirm():
    ir = _plate_ir()
    r = plan_instruction("Change hole to 12 mm", ir, confirm=True)
    assert r["status"] == "apply"
    prov = r["ir"]["metadata"]["provenance"]
    assert prov[-1]["kind"] == "operator_addition"
    assert prov[-1]["confirmed"] is True


def test_value_in_source_phi():
    assert value_in_source(10, "120 mm φ10 t=15")


def test_source_corpus_merges_metadata():
    ir = {"metadata": {"ocr_text": "foo"}, "dimensions": [{"id": "d1", "value": 5}]}
    assert "foo" in source_corpus(ir)
    assert "d1=5" in source_corpus(ir)
