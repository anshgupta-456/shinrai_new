"""§11.7 model.stl — cockpit mesh. No solid is (), never a zero-byte file."""
from __future__ import annotations

from drawing_pipeline.cad import call

IR = {
    "features": (
        {"id": "o1", "feature_type": "outline",
         "params": {"width_mm": 10.0, "height_mm": 20.0, "thickness_mm": 3.2}},
    ),
    "dimensions": (),
    "constraints": (),
}


def test_stl_is_empty_without_a_solid():
    assert call("cad.model_stl", cad={"solids": ()}) == ()


def test_stl_is_written_from_the_kept_shape():
    cad = call("cad.build", IR, package={"material": "SPHC", "thickness_mm": 3.2})
    out = call("cad.model_stl", cad=cad)
    raw = out["stl"]
    assert len(raw) > 80
    assert raw.lstrip()[:5] == b"solid" or len(raw) >= 84
