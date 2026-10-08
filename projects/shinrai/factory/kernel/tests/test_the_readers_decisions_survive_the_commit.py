"""What the pipeline decided instead of reading is re-derived from its record.

Audit 2026-09-24, finding A1. The API commit point rebuilds every job's clarify list from
`standing_notes` plus verify errors, and before this every note below existed only as a
clarify item -- so each one was erased before readiness was computed, and a job carrying
laid-out holes, an inferred P.C.D., a capped hole runaway or a gauge nobody read shipped
`quote_ready` with an empty worklist. Each note now comes from a record on the IR, goes
away when the record no longer says it, and -- being a "confirm this value" note -- is
answered by an operator who confirms the model. A part nobody chose is not answered by a
confirmation.
"""
from __future__ import annotations

from factory_kernel.clarify_policy import is_blocking
from factory_kernel.standing_notes import standing_notes


def _ir(**meta):
    return {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100.0, "height": 60.0}],
        "dimensions": [],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": dict(meta),
    }


def _codes(ir) -> list[str]:
    return [n["code"] for n in standing_notes(ir)]


def test_laid_out_holes_are_reported_and_located_ones_are_not() -> None:
    ir = _ir()
    ir["features"] = [
        {"kind": "hole", "id": "h1", "center": [20, 30], "diameter": 9, "position_source": "midline_default"},
        {"kind": "hole", "id": "h2", "center": [50, 30], "diameter": 9, "position_source": "chain_grid"},
        {"kind": "hole", "id": "h3", "center": [80, 30], "diameter": 9, "position_source": "read"},
    ]
    notes = standing_notes(ir)
    assert [n["code"] for n in notes] == ["hole_position"]
    assert notes[0]["message_en"].startswith("2 hole")
    assert notes[0]["message_ja"]


def test_an_inferred_pcd_is_reported_from_any_of_its_three_records() -> None:
    assert _codes(_ir(pcd_inferred={"how": "0.8od", "pcd": 80})) == ["pcd_inferred"]
    assert _codes(_ir(ocr_bolt_pcd_source="0.8od")) == ["pcd_inferred"]
    assert _codes(_ir(ocr_bolt_pcd_source="concentric_ring")) == ["pcd_inferred"]
    assert _codes(_ir(hole_pattern_evidence=["4-φ9", "inferred_pcd:0.8od"])) == ["pcd_inferred"]
    assert _codes(_ir(ocr_bolt_pcd_source="read")) == []


def test_a_capped_runaway_is_reported_even_after_a_second_clean_pass() -> None:
    assert _codes(_ir(feature_cap_overrun=147)) == ["hole_count_overrun"]
    # The first pass's record, before the cumulative key existed.
    assert _codes(_ir(feature_cap={"dropped_overrun": 3, "dropped_features_overrun": 0})) == ["hole_count_overrun"]
    assert _codes(_ir(feature_cap={"dropped_overrun": 0, "dropped_duplicates": 2})) == []


def test_an_unread_gauge_is_reported_until_a_human_types_one() -> None:
    ir = _ir(gauge_unread={"proposed": 3.0, "used": 3.2})
    assert _codes(ir) == ["gauge_unread"]
    ir["dimensions"] = [{"type": "linear", "id": "t", "value": 3.2, "target": "plate.t", "source": "vlm"}]
    assert _codes(ir) == ["gauge_unread"], "the model's own thickness does not answer it"
    ir["dimensions"] = [{"type": "linear", "id": "t", "value": 2.3, "target": "plate.t", "source": "operator"}]
    assert _codes(ir) == []


def test_thickness_chosen_over_a_disagreeing_source_is_reported() -> None:
    assert _codes(_ir(thickness_conflict=[3.2, 12.0])) == ["material_thickness_conflict"]
    assert _codes(_ir(size_note_reread={"thickness_mm": 9.0, "was": 3.0})) == ["thickness_from_size_note"]


def test_a_chain_that_does_not_add_up_is_reported_and_a_confirmed_one_is_not() -> None:
    rows = [{"axis": "width", "status": "corrected", "total": 110.0},
            {"axis": "height", "status": "confirmed", "total": 60.0}]
    assert _codes(_ir(dimension_chains=rows)) == ["chain_sum_mismatch"]
    assert _codes(_ir(dimension_chains=[rows[1]])) == []


def test_arc_relief_multi_body_and_joined_parts_are_reported() -> None:
    assert _codes(_ir(arc_relief={"radius": 576, "edge": "top"})) == ["arc_relief_applied"]
    assert _codes(_ir(multi_body_split={"kept": ["a"], "set_aside": ["b"]})) == ["multi_body_split"]
    assert _codes(_ir(multi_body_split={"kept": ["a"], "set_aside": []})) == []
    assert _codes(_ir(keep_all_bodies=True, pages_modelled=[1, 2])) == ["pages_modelled"]
    assert _codes(_ir(keep_all_bodies=True, pages_modelled=[1])) == []


def test_a_confirmed_model_answers_every_confirm_this_value_note() -> None:
    ir = _ir(
        pcd_inferred={"how": "0.8od"}, feature_cap_overrun=4, gauge_unread={"used": 3.2},
        arc_relief={"radius": 5, "edge": "top"}, keep_all_bodies=True, pages_modelled=[1, 2],
        operator_confirmed=True,
    )
    ir["features"] = [{"kind": "hole", "id": "h1", "center": [1, 1], "diameter": 5,
                       "position_source": "midline_default"}]
    assert _codes(ir) == []


def test_a_part_nobody_chose_is_not_answered_by_a_confirmation() -> None:
    assert _codes(_ir(multi_part_autoselected=True)) == ["multi_part_autoselected"]
    assert _codes(_ir(multi_part_autoselected=True, operator_confirmed=True)) == ["multi_part_autoselected"]
    assert _codes(_ir(multi_part_autoselected=False)) == []


def test_the_hard_ones_block_and_the_soft_one_still_blocks_quoting() -> None:
    """Under always-emit, hard vs soft only decides which list is kept; ANY entry in the
    job's clarify keeps it off `quote_ready`. Pin the classification anyway, so a stem
    change cannot quietly soften a code the producers call hard."""
    for code in ("gauge_unread", "chain_sum_mismatch", "arc_relief_applied",
                 "multi_body_split", "pages_modelled", "multi_part_autoselected",
                 "hole_count_overrun"):
        assert is_blocking([code]), code
    assert not is_blocking(["hole_position"])
