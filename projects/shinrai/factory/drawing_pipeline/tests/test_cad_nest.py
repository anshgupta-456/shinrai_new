"""§11.7 document.step — every part in a nest layout, not an assembly."""
from __future__ import annotations

from drawing_pipeline.cad import call


def _part(part_id, width):
    ir = {
        "features": (
            {"id": f"o_{part_id}", "feature_type": "outline", "part_id": part_id,
             "params": {"width_mm": width, "height_mm": 20.0, "thickness_mm": 3.2}},
        ),
        "dimensions": (),
        "constraints": (),
    }
    return {"part_id": part_id, "ir": ir, "cad": call("cad.build", ir, package={"thickness_mm": 3.2}),
            "width_mm": width}


def test_nest_is_empty_without_solids():
    assert call("cad.nest_step", items=()) == ()


def test_two_parts_are_placed_side_by_side():
    items = (_part("part_A", 10.0), _part("part_B", 30.0))
    out = call("cad.nest_step", items=items)
    assert out["ok"] is True
    assert out["schema"] == "AP242"
    assert (out.get("step") or "").startswith("ISO-10303-21;")
    assert out["placed"] == ("part_A", "part_B")
    assert out["span_mm"][0] >= 50.0
