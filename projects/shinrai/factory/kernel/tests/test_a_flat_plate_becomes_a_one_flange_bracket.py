"""A flat plate plus two facts about its bend becomes the bracket the emitters understand.

MEASURED 2026-10-21 on a sheet whose bent part (plate with a flange along one edge) came back
FLAT, with `bend_geometry` raised: the flange is a number in another view and no lane that works
from the plate rectangle saw it. This module owns the arithmetic only -- the facts come from the
caller and are validated against the plate they describe.
"""
from __future__ import annotations

import pytest

from factory_kernel.bend_build import build_flange_bend_ir, is_flat_plate
from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.ir import parse_sketch_ir


def _flat(w: float = 300.0, h: float = 200.0, t: float = 3.0) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": w, "height": h}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": t, "op": "add"}],
        "features": [{"kind": "hole", "id": "h1", "center": [10, 10], "diameter": 6.0}],
        "dimensions": [], "clarify": [], "metadata": {"keep": "me"},
    }


def test_a_flange_along_the_x_edge_makes_the_web_the_height_and_the_length_the_width() -> None:
    out = build_flange_bend_ir(_flat(), flange_height=25.0, runs_along="horizontal_edge")
    assert out is not None
    bend = next(o for o in out["ops"] if o["kind"] == "sheet_bend")
    assert (bend["leg_a"], bend["leg_b"], bend["length"], bend["thickness"]) == (200.0, 25.0, 300.0, 3.0)
    poly = out["entities"][0]
    assert poly["kind"] == "polygon" and [200.0, 3.0] in poly["points"] and [0.0, 25.0] in poly["points"]


def test_the_other_edge_swaps_web_and_length() -> None:
    out = build_flange_bend_ir(_flat(), flange_height=25.0, runs_along="vertical_edge")
    bend = next(o for o in out["ops"] if o["kind"] == "sheet_bend")
    assert (bend["leg_a"], bend["length"]) == (300.0, 200.0)


def test_the_result_is_a_valid_ir_the_emitter_can_build() -> None:
    out = build_flange_bend_ir(_flat(), flange_height=25.0, runs_along="horizontal_edge")
    parsed = parse_sketch_ir(out)
    assert parsed.ok and parsed.ir is not None, parsed
    assert "linear_extrude" in emit_openscad(parsed.ir) or "cube" in emit_openscad(parsed.ir)


def test_metadata_is_kept_and_the_provenance_and_the_carried_hole_are_recorded() -> None:
    out = build_flange_bend_ir(_flat(), flange_height=25.0, runs_along="horizontal_edge")
    meta = out["metadata"]
    assert meta["keep"] == "me" and meta["formed_solid"] is True
    rec = meta["bend_read_by_model"]
    assert (rec["flange"], rec["runs_along"], rec["angle_deg"]) == (25.0, "horizontal_edge", 90.0)
    assert rec["flanges"] == [{"edge": "bottom", "height": 25.0, "angle_deg": 90.0, "side": "up"}]
    # The plate's hole at (10, 10) is ON THE WEB -- the plan view is the web seen face-on -- so it
    # goes through the web where the plan shows it, instead of being thrown away.
    assert out["features"] == [] and "bend_repair_dropped_features" not in meta
    (hole,) = out["side_cuts"]
    assert (hole["kind"], hole["plane"], hole["center"], hole["diameter"]) == ("hole", "xz", [10.0, 10.0], 6.0)
    assert rec["holes_carried"] == 1


def test_a_hole_that_would_cut_the_bend_is_counted_not_moved() -> None:
    flat = _flat()
    flat["features"] = [{"kind": "hole", "id": "h1", "center": [150, 4], "diameter": 6.0}]
    out = build_flange_bend_ir(flat, flange_height=25.0, runs_along="horizontal_edge")
    assert out["side_cuts"] == []
    assert out["metadata"]["bend_repair_dropped_features"] == 1
    assert out["metadata"]["bend_read_by_model"]["features_in_bend_zone"] == 1


@pytest.mark.parametrize("flange", [0, -5, 4.0, 170.0, 1e9])
def test_a_flange_this_plate_cannot_have_is_refused(flange) -> None:
    # < 2 x the 3 mm gauge (cannot be formed); > 80 % of the 200 mm web (it is the web).
    assert build_flange_bend_ir(_flat(), flange_height=flange, runs_along="horizontal_edge") is None


def test_an_unknown_edge_or_angle_is_refused() -> None:
    assert build_flange_bend_ir(_flat(), flange_height=25.0, runs_along="diagonal") is None
    assert build_flange_bend_ir(_flat(), flange_height=25.0, runs_along="horizontal_edge", angle_deg=0) is None


def test_only_a_single_flat_plate_is_turned_into_a_bracket() -> None:
    two = _flat()
    two["entities"].append({"kind": "rect", "id": "b", "corner": [400, 0], "width": 10.0, "height": 10.0})
    assert not is_flat_plate(two) and build_flange_bend_ir(two, flange_height=25.0, runs_along="horizontal_edge") is None
    already = build_flange_bend_ir(_flat(), flange_height=25.0, runs_along="horizontal_edge")
    assert not is_flat_plate(already)
    assert build_flange_bend_ir(already, flange_height=25.0, runs_along="horizontal_edge") is None


def test_the_callers_ir_is_not_mutated() -> None:
    flat = _flat()
    build_flange_bend_ir(flat, flange_height=25.0, runs_along="horizontal_edge")
    assert flat["entities"][0]["kind"] == "rect" and len(flat["features"]) == 1


# ---- the join says how it kept a folded part -------------------------------------------------

def _joined(bracket: bool) -> dict:
    from factory_kernel.page_catalog import combine_page_irs

    flat = _flat()
    part = build_flange_bend_ir(flat, flange_height=25.0, runs_along="horizontal_edge") if bracket else {
        **_flat(),
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0, "op": "add"},
                {"kind": "sheet_bend", "profile": "plate", "angle_deg": 90.0, "radius": 3.0,
                 "thickness": 3.0, "length": 100.0, "leg_a": 50.0, "leg_b": 20.0}],
    }
    return combine_page_irs([(1, _flat()), (2, part)])


def test_a_folded_part_kept_as_its_section_is_described_as_that() -> None:
    from factory_kernel.verify import bend_dropped_note

    rec = _joined(bracket=True)["metadata"]["bends_dropped_on_join"]
    assert rec[0]["kept_as"] == "formed_section"
    note = bend_dropped_note(rec)
    assert "cross-section" in note["message_en"] and "flat blanks" not in note["message_en"]


def test_a_folded_part_kept_as_a_rectangle_is_still_called_flat() -> None:
    from factory_kernel.verify import bend_dropped_note

    rec = _joined(bracket=False)["metadata"]["bends_dropped_on_join"]
    assert rec[0]["kept_as"] == "flat_blank"
    assert "flat blanks" in bend_dropped_note(rec)["message_en"]


def test_an_older_record_without_the_field_reads_as_before() -> None:
    from factory_kernel.verify import bend_dropped_note

    note = bend_dropped_note([{"page": 2, "ops": ["sheet_bend"]}])
    assert "flat blanks" in note["message_en"] and "p2" in note["message_en"]


# ---- what the bracket does not carry ----------------------------------------------------------

def test_dimensions_that_are_not_the_plates_own_extents_are_counted_as_not_carried() -> None:
    flat = _flat()
    flat["dimensions"] = [
        {"type": "linear", "id": "w", "value": 300.0, "target": "plate.w"},
        {"type": "linear", "id": "h", "value": 200.0, "target": "plate.h"},
        {"type": "linear", "id": "t", "value": 3.0, "target": "plate.t"},
        {"type": "linear", "id": "d1", "value": 6.0, "target": "h1"},
        {"type": "linear", "id": "x1", "value": 150.0, "target": "h1.x"},
        {"type": "linear", "id": "r1", "value": 10.0, "target": "plate"},
        {"type": "linear", "id": "o1", "value": 12.0, "target": "h9.x"},
    ]
    out = build_flange_bend_ir(flat, flange_height=25.0, runs_along="horizontal_edge")
    # h1 went onto the web with its size and place, so its dimensions are carried by its cut;
    # the corner radius and the dimension of a feature that is not there have nowhere to land.
    assert out["metadata"]["bend_read_by_model"]["dimensions_not_carried"] == 2


def test_a_plate_with_only_its_own_extents_carries_everything() -> None:
    flat = _flat()
    flat["dimensions"] = [{"type": "linear", "id": "w", "value": 300.0, "target": "plate.w"}]
    out = build_flange_bend_ir(flat, flange_height=25.0, runs_along="horizontal_edge")
    assert "dimensions_not_carried" not in out["metadata"]["bend_read_by_model"]


def test_the_operator_note_says_how_much_was_left_out() -> None:
    from factory_kernel.standing_notes import standing_notes

    flat = _flat()
    flat["dimensions"] = [{"type": "linear", "id": "r1", "value": 10.0, "target": "plate"}]
    out = build_flange_bend_ir(flat, flange_height=25.0, runs_along="horizontal_edge")
    msg = {n["code"]: n for n in standing_notes(out)}["bend_read_by_model_note"]["message_en"]
    assert "1 other dimension(s)" in msg
    assert "25 mm flange" in msg and "1 hole(s) from the plan view" in msg
    clean = build_flange_bend_ir(_flat(), flange_height=25.0, runs_along="horizontal_edge")
    assert "other dimension" not in {n["code"]: n for n in standing_notes(clean)}["bend_read_by_model_note"]["message_en"]


def test_a_joined_document_with_two_gauges_is_not_a_thickness_conflict() -> None:
    from factory_kernel.standing_notes import standing_notes

    ir = {
        "entities": [{"kind": "path", "id": "b", "start": [0, 0], "closed": True, "segments": []}],
        "features": [], "clarify": [], "metadata": {},
        "ops": [{"kind": "extrude", "profile": "a", "height": 4.5, "op": "add"},
                {"kind": "extrude", "profile": "b", "height": 2.3, "op": "add"}],
        "dimensions": [
            {"type": "linear", "id": "p1_thickness", "value": 4.5, "target": "p1_plate.t", "source": "ocr_callout"},
            {"type": "linear", "id": "p1b_thickness", "value": 2.3, "target": "p1b_plate.t", "source": "ocr_callout"},
        ],
    }
    assert "thickness_conflict" not in {n["code"] for n in standing_notes(ir)}
    ir["dimensions"][1]["value"] = 9.0
    assert "thickness_conflict" in {n["code"] for n in standing_notes(ir)}
