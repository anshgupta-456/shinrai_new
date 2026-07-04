"""Hybrid OCR + vision merge tests."""
from factory_kernel.merge import merge_sketch_ir, parse_ocr_dimensions


def test_parse_ocr_phi_and_mm() -> None:
    text = "plate 120mm x 80mm  φ10  t=15"
    dims = parse_ocr_dimensions(text)
    kinds = {d.kind for d in dims}
    assert "diameter" in kinds
    assert "thickness" in kinds
    assert "linear" in kinds


def test_parse_ocr_phi_misread_as_o_space() -> None:
    dims = parse_ocr_dimensions("O 10 80mm\n120mm\nt=15")
    assert any(d.kind == "diameter" and d.value == 10 for d in dims)
    assert any(d.kind == "linear" and d.value == 120 for d in dims)
    assert any(d.kind == "thickness" and d.value == 15 for d in dims)


def test_business_form_bare_numbers_are_not_dimensions() -> None:
    text = "見積回答 2026年 3月3日 No.1332-0011 TEL 048-222-9830 FAX 048-225-9846"
    assert parse_ocr_dimensions(text) == []


def test_merge_applies_ocr_dims_to_vision_ir() -> None:
    vision = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 1, "height": 1}],
        "features": [{"kind": "hole", "id": "h1", "center": [60, 40], "diameter": 1}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 1}],
    }
    ingest = {"chunks": [{"content": "120mm x 80mm φ10 t=15"}]}
    merged = merge_sketch_ir(vision, ingest)
    assert merged["entities"][0]["width"] == 120
    assert merged["entities"][0]["height"] == 80
    assert merged["features"][0]["diameter"] == 10
    assert merged["ops"][0]["height"] == 15


def test_merge_injects_hole_when_ocr_has_phi_but_vision_missed() -> None:
    vision = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 60, "height": 40}],
        "features": [],
        "ops": [],
    }
    ingest = {"chunks": [{"content": "60mm x 40mm φ8"}]}
    merged = merge_sketch_ir(vision, ingest)
    assert len(merged["features"]) == 1
    assert merged["features"][0]["diameter"] == 8
    assert merged["features"][0]["center"] == [30.0, 20.0]
