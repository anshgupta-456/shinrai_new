"""A position the vision model chose is labelled as the model's, and reaches the operator.

Audit 2026-09-24, group B plus K1. `HoleFeature.position_source` defaults to `read`, the
strongest label, so every path that built a feature and forgot to label it produced a
"measured" hole:

* K1 -- `vlm_proposed` was a valid label that nothing reported: it is not a laid-out
  source (that set also drives the repair lane), so no note ever named it.
* B1 -- a circle the model drew inside the part became a hole labelled `read`.
* B3 -- a window had no provenance field at all, and a slot or window the model placed
  raised nothing.
"""
from __future__ import annotations

from factory_kernel.hole_normalize import promote_inner_circles_to_holes
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.standing_notes import standing_notes


def _plate(features=(), entities=()):
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100.0, "height": 60.0},
                     *entities],
        "dimensions": [],
        "features": list(features),
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": {},
    }


def _codes(ir) -> list[str]:
    return [n["code"] for n in standing_notes(ir)]


def test_a_hole_the_model_placed_is_reported() -> None:
    ir = _plate(features=[{"kind": "hole", "id": "h1", "center": [20, 20], "diameter": 8,
                           "position_source": "vlm_proposed"}])
    notes = standing_notes(ir)
    assert [n["code"] for n in notes] == ["hole_position"]
    assert "vision model" in notes[0]["message_en"]


def test_an_off_centre_circle_the_model_drew_is_the_models_hole() -> None:
    ir = _plate(entities=[{"kind": "circle", "id": "c1", "center": [20.0, 20.0], "diameter": 8.0}])
    out, promoted = promote_inner_circles_to_holes(ir, position_source="vlm_proposed")
    assert promoted == ["c1"]
    assert out["features"][0]["position_source"] == "vlm_proposed"


def test_a_centre_bore_is_located_by_the_outline_itself() -> None:
    """The 80 x 80 flange's Ø12 centre bore: concentric with the outline, so `read`."""
    ir = _plate(entities=[{"kind": "circle", "id": "bore", "center": [50.0, 30.0], "diameter": 12.0}])
    out, _ = promote_inner_circles_to_holes(ir, position_source="vlm_proposed")
    assert out["features"][0]["position_source"] == "read"


def test_a_circle_merge_built_from_ocr_stays_read() -> None:
    ir = _plate(entities=[{"kind": "circle", "id": "ocr_inner", "center": [20.0, 20.0], "diameter": 8.0}])
    out, _ = promote_inner_circles_to_holes(ir, position_source="vlm_proposed")
    assert out["features"][0]["position_source"] == "read"


def test_the_default_caller_is_unchanged() -> None:
    ir = _plate(entities=[{"kind": "circle", "id": "c1", "center": [20.0, 20.0], "diameter": 8.0}])
    out, _ = promote_inner_circles_to_holes(ir)
    assert out["features"][0]["position_source"] == "read"


def test_a_window_carries_provenance_and_a_model_window_is_reported() -> None:
    cut = {"kind": "rect_cutout", "id": "w1", "corner": [10, 10], "width": 20, "height": 10,
           "position_source": "vlm_proposed"}
    parsed = parse_sketch_ir(_plate(features=[cut]))
    assert parsed.ir is not None
    assert parsed.ir.features[0].position_source == "vlm_proposed"
    notes = standing_notes(_plate(features=[cut]))
    assert [n["code"] for n in notes] == ["slot_position"]
    assert "vision model" in notes[0]["message_en"]


def test_a_located_window_is_not_reported() -> None:
    cut = {"kind": "rect_cutout", "id": "w1", "corner": [10, 10], "width": 20, "height": 10}
    assert _codes(_plate(features=[cut])) == []


def test_a_slot_the_model_placed_is_reported() -> None:
    slot = {"kind": "feature", "id": "s1", "feature_type": "slot", "center": [50, 30],
            "params": {"length": 30, "width": 10}, "position_source": "vlm_proposed"}
    assert _codes(_plate(features=[slot])) == ["slot_position"]
