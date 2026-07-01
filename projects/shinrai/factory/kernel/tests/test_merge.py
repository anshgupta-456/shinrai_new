"""Hybrid OCR + vision merge tests."""
from factory_kernel.merge import merge_sketch_ir, parse_ocr_dimensions


def test_parse_ocr_phi_and_mm() -> None:
    text = "plate 120mm x 80mm  φ10  t=15"
    dims = parse_ocr_dimensions(text)
    kinds = {d.kind for d in dims}
    assert "diameter" in kinds
    assert "thickness" in kinds
    assert "linear" in kinds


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
