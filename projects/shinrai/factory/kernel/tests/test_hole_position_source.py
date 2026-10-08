"""A hole's centre says whether it was READ or merely PLACED.

MEASURED 2026-09-07 on the customer corpus: no lane can locate a hole on
complex_drawing_1. Dash-dot centreline intersections score no better than random lines
of the same count (7/10 columns against a 7.3/10 null); template matching lands 2 of 17;
the vision model, which reads that sheet's 495 x 660 x 6 exactly, lands 1 of 17 with a
median miss of 27 % of the short side. So the positions this pipeline supplies on such a
sheet are placeholders for a human -- and before this they were indistinguishable in the
IR from centres read off the drawing.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import _repair_hole_count
from factory_kernel.hole_normalize import normalize_holes_in_plate, redistribute_linear_holes
from factory_kernel.ir import parse_sketch_ir


def _plate(holes: list[dict]) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 200, "height": 100}],
        "features": holes,
        "ops": [{"kind": "extrude", "profile": "plate", "height": 5}],
    }


def test_a_read_centre_defaults_to_read() -> None:
    res = parse_sketch_ir(_plate([
        {"kind": "hole", "id": "h1", "center": [50, 50], "diameter": 10},
    ]))
    assert res.ok, res.errors
    assert res.ir.features[0].position_source == "read"


def test_midline_respacing_stamps_the_placeholder() -> None:
    out = redistribute_linear_holes(
        [{"kind": "hole", "id": "h1", "center": [9999, 9999], "diameter": 10},
         {"kind": "hole", "id": "h2", "center": [9999, 9999], "diameter": 10}],
        {"corner": [0, 0], "width": 200, "height": 100},
    )
    assert [h["position_source"] for h in out] == ["midline_default"] * 2


def test_snapping_an_off_plate_hole_stamps_it() -> None:
    ir, notes = normalize_holes_in_plate(_plate([
        {"kind": "hole", "id": "h1", "center": [900, 900], "diameter": 10},
    ]))
    holes = [f for f in ir["features"] if f.get("kind") == "hole"]
    assert holes and holes[0]["position_source"] == "midline_default", notes
    parsed = parse_sketch_ir(ir)
    assert parsed.ir is not None
    assert parsed.ir.features[0].position_source == "midline_default", (
        "the stamp must survive into the parsed IR, not stop at the dict"
    )


def test_the_count_repair_row_is_a_placeholder_too() -> None:
    out = _repair_hole_count(
        _plate([{"kind": "hole", "id": "h1", "center": [50, 50], "diameter": 10}]),
        "4-φ10 穴",
    )
    assert out is not None
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    assert len(holes) == 4
    assert {h["position_source"] for h in holes} == {"midline_default"}


def test_a_model_supplied_centre_is_proposed_not_read() -> None:
    """`read` must mean derived from the drawing. Measured 2026-09-07: the vision model
    places 1 hole of 17 within 2 % on complex_drawing_1, and on normaldrawing_1 it
    returned a single hole at (575, 275) -- that plate's exact centre -- which reached
    the IR labelled `read`, indistinguishable from a bolt circle expanded from a printed
    P.C.D."""
    import sys
    from pathlib import Path

    vision = Path(__file__).resolve().parents[2] / "vision"
    if str(vision) not in sys.path:
        sys.path.insert(0, str(vision))
    from extract_sketch import _normalize_vision_ir

    out = _normalize_vision_ir({
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 1150, "height": 550}],
        "features": [{"kind": "hole", "id": "h1", "center": [575, 275], "diameter": 13}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
    })
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    assert [h["position_source"] for h in holes] == ["vlm_proposed"]

    parsed = parse_sketch_ir(out)
    assert parsed.ir is not None
    assert parsed.ir.features[0].position_source == "vlm_proposed"


def _bolt_circle_plate() -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 80, "height": 80}],
        "dimensions": [{"type": "linear", "id": "d2", "value": 60.1, "target": "p2"}],
        "features": [{"kind": "feature", "id": "bc1", "feature_type": "bolt_circle",
                      "params": {"pcd": 85, "count": 4, "hole_dia": 8, "start_angle": 0}}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 8}],
    }


def test_a_bolt_circle_the_sheet_does_not_print_is_the_models() -> None:
    """Count and P.C.D. came from the model's feature params; nothing printed them, so
    the holes are the model's proposal (audit 2026-09-24, B2)."""
    from factory_kernel.hole_pattern import expand_pattern_features

    out, notes = expand_pattern_features(_bolt_circle_plate(), ocr_text="")
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    assert len(holes) == 4, notes
    assert {h["position_source"] for h in holes} == {"vlm_proposed"}
    out, _ = expand_pattern_features(_bolt_circle_plate(), ocr_text="4-φ8 P.C.D 100")
    assert {h["position_source"] for h in out["features"] if h.get("kind") == "hole"} == {"vlm_proposed"},         "a printed P.C.D. that disagrees does not make the model's ring a reading"


def test_an_expanded_bolt_circle_stays_read() -> None:
    """Those centres ARE derived from the sheet: its printed P.C.D, count and span."""
    from factory_kernel.hole_pattern import expand_pattern_features

    out, notes = expand_pattern_features(_bolt_circle_plate(), ocr_text="4-φ8 P.C.D85")
    parsed = parse_sketch_ir(out)
    assert parsed.ir is not None, notes
    holes = [f for f in parsed.ir.features if getattr(f, "kind", "") == "hole"]
    assert len(holes) == 4
    assert {h.position_source for h in holes} == {"read"}
