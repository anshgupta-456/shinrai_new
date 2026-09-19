"""§11.7 derived drawing — views + stated dimensions, from the model / IR."""
from __future__ import annotations

from drawing_pipeline.cad import call

IR = {
    "features": (
        {"id": "o1", "feature_type": "outline", "params": {"width_mm": 306.0, "height_mm": 50.0}},
        {"id": "h1", "feature_type": "hole_pattern",
         "params": {"count": 3, "pitch_mm": 143.0, "offset_x_mm": 10.0,
                    "offset_y_mm": 25.0, "diameter_mm": 10.3}},
    ),
    "dimensions": (
        {"original_text": "306", "value_mm": 306.0, "geometry_refs": ("o1",)},
        {"original_text": "3-M12", "geometry_refs": ("h1",)},
    ),
}


def test_drawing_is_a_named_function():
    out = call("cad.drawing", IR)
    assert "<svg" in out["svg"]
    assert "306" in out["svg"]
    assert "50" in out["svg"]
    assert out["pdf"].startswith(b"%PDF")


def test_preview_is_a_named_function():
    out = call("cad.preview", IR)
    assert out["png"].startswith(b"\x89PNG")
