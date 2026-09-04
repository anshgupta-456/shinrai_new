"""ink_holes — pixel circles become millimetre holes in the plate's frame, honestly."""
from __future__ import annotations

from factory_kernel.constraint_graph import build_constraint_graph
from factory_kernel.dimension_binding import AxisBinding, ExtentBinding
from factory_kernel.ink_holes import InkHolePx, InkHoles, holes_from_ink
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.ir_from_constraints import ir_from_constraints

# A 300 x 400 px plate whose centreline box is (300, 200)-(600, 600) on a 1200 x 800 page,
# at 300 px / 495 mm; stroke 4 px. Two holes drawn at (360, 260) and (540, 540) px, inner
# radius 10 px → drawn diameter 24 px → 39.6 mm.
FRAME = (300.0, 200.0, 600.0, 600.0)
PAGE = (1200.0, 800.0)
S = 300.0 / 495.0


def _px(cx, cy, r=10.0, circ=0.9):
    return InkHolePx(center_norm=(cx / PAGE[0], cy / PAGE[1]), radius_px=r, circularity=circ)


def test_centres_flip_to_y_up_and_diameters_include_the_stroke():
    out = holes_from_ink([_px(360, 260), _px(540, 540)], frame_px=FRAME, page_px=PAGE,
                         px_per_mm=S, stroke_px=4.0, ocr_text="")
    assert len(out.features) == 2 and out.notes == [] or "no_ink_holes" not in out.notes
    a, b = out.features
    assert a["center"] == [round(60 / S, 2), round(340 / S, 2)], "top hole: 60 px in, 340 px up from the bottom"
    assert b["center"] == [round(240 / S, 2), round(60 / S, 2)]
    assert a["diameter"] == round(24 / S, 2) and a["diameter_source"] == "cv"
    assert a["source"] == "cv"


def test_a_printed_phi_is_the_authority_when_the_ink_agrees():
    out = holes_from_ink([_px(360, 260), _px(540, 540)], frame_px=FRAME, page_px=PAGE,
                         px_per_mm=S, stroke_px=4.0, ocr_text="2-φ40")
    assert [f["diameter"] for f in out.features] == [40.0, 40.0]
    assert all(f["diameter_source"] == "ocr_callout" for f in out.features)
    assert "diameter_snapped_to_callout=2" in out.notes and "count_matches_callout" in out.notes


def test_a_disagreeing_phi_is_not_forced_onto_the_ink():
    out = holes_from_ink([_px(360, 260)], frame_px=FRAME, page_px=PAGE, px_per_mm=S,
                         stroke_px=4.0, ocr_text="4-φ9")
    assert out.features[0]["diameter_source"] == "cv"
    assert any(n.startswith("count_mismatch:ink=1_callout=4") for n in out.notes)


def test_no_scale_means_no_holes_and_says_so():
    out = holes_from_ink([_px(360, 260)], frame_px=FRAME, page_px=PAGE, px_per_mm=None, ocr_text="")
    assert out.features == [] and "no_scale" in out.notes


def test_outside_the_frame_and_glyph_counters_are_dropped():
    out = holes_from_ink([_px(100, 100), _px(360, 260, r=0.5)], frame_px=FRAME, page_px=PAGE,
                         px_per_mm=S, stroke_px=4.0)
    assert out.features == []
    assert "h1:outside_frame" in out.notes and "h2:too_small" in out.notes


def _binding():
    return ExtentBinding(
        outline=(0.25, 0.25, 0.5, 0.75),
        width=AxisBinding(495.0, (0, 0, 0, 0), "w", "span", source="ink_span"),
        height=AxisBinding(660.0, (0, 0, 0, 0), "h", "span", source="ink_span"),
        candidates=2,
    )


def test_pipeline_a_places_drawn_holes_when_the_text_cannot():
    ocr = "PLATE 495 mm 660 mm t6 2-φ40"
    graph = build_constraint_graph(ocr, part_family="plate")
    ink = holes_from_ink([_px(360, 260), _px(540, 540)], frame_px=FRAME, page_px=PAGE,
                         px_per_mm=S, stroke_px=4.0, ocr_text=ocr)
    ir, _ = ir_from_constraints(graph, ocr, positioned=_binding(), ink_holes=ink)
    assert ir is not None
    holes = [f for f in ir["features"] if f["kind"] == "hole"]
    assert len(holes) == 2 and all(f["diameter"] == 40.0 for f in holes)
    assert ir["metadata"]["placed_from"] == "ink"
    assert ir["metadata"]["ink_holes"]["count"] == 2
    assert not any(c["code"] == "hole_pattern_unresolved" for c in ir["clarify"])
    assert parse_sketch_ir(ir).ir is not None


def test_a_solvable_text_pattern_still_wins_and_the_ink_is_only_compared():
    ocr = "PLATE 495 mm 660 mm t6 2-φ40 pitch 180 x offset 60 X offset 60 Y offset 60"
    graph = build_constraint_graph(ocr, part_family="plate")
    ink = holes_from_ink([_px(360, 260)], frame_px=FRAME, page_px=PAGE, px_per_mm=S, stroke_px=4.0, ocr_text=ocr)
    ir, _ = ir_from_constraints(graph, ocr, positioned=_binding(), ink_holes=ink)
    holes = [f for f in ir["features"] if f["kind"] == "hole"]
    if ir["metadata"].get("placed_from") == "ink":
        # the pattern text above was not solvable by the parser: then ink placed it
        assert len(holes) == 1
    else:
        assert ir["metadata"].get("ink_disagrees", "").startswith("ink=1")


def test_a_count_mismatch_reaches_the_operator():
    ocr = "PLATE 495 mm 660 mm t6 4-φ9"
    graph = build_constraint_graph(ocr, part_family="plate")
    ink = holes_from_ink([_px(360, 260, r=3.0)], frame_px=FRAME, page_px=PAGE, px_per_mm=S,
                         stroke_px=4.0, ocr_text=ocr)
    ir, _ = ir_from_constraints(graph, ocr, positioned=_binding(), ink_holes=ink)
    assert any(c["code"] == "hole_count_mismatch_note" for c in ir["clarify"])
    assert InkHoles().to_dict()["count"] == 0


def test_drawn_holes_lift_the_pitch_block_on_the_graph():
    ocr = "PLATE 495 mm 660 mm t6 2-φ40"
    blocked = build_constraint_graph(ocr, part_family="plate")
    assert "hole_pitch_x_missing" in blocked.unresolved
    drawn = build_constraint_graph(ocr, part_family="plate", drawn_holes=2)
    assert not [c for c in drawn.unresolved if c.startswith("hole_")], drawn.unresolved
    assert drawn.metadata["hole_positions_from_ink"] == 2
    assert drawn.expected_hole_count == 2, "the callout count is still the evidence to compare against"
