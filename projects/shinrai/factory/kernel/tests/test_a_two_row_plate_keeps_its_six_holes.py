"""A plate with two rows of three holes keeps six holes, where the drawing puts them.

MEASURED 2026-10-21 on a customer sheet: a a plate, three M12 holes and three
Ø12 slots in two rows. The vision model read all six at the right x (10, 153, 296). Then:

* `_end_margin_pitch_row` was handed every linear bound to a hole -- x AND y numbers
  together (`10, 143, 10, 16, 24`) -- took the listed first and last margin (10 and 24), found
  272 / 143 not a whole number and gave up, although 10 + 2 x 143 + 10 is the span;
* the chain reader then found the coincidental run `10 | 16 | 24` = 50 and put the rows at
  10 and 26 instead of 16 and 40;
* and `layout_placeholder_holes_from_pitch_dims` DELETED every hole past its grid's length,
  so six holes became two.
"""
from __future__ import annotations

from factory_kernel.hole_normalize import (
    _end_margin_pitch_row,
    _tagged_chain_stations,
    layout_placeholder_holes_from_pitch_dims,
)


def _plate_ir(dims: list[dict], n_holes: int = 6, dia: float = 12.0) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 306.0, "height": 50.0}],
        "features": [
            {"kind": "hole", "id": f"h{i}", "center": [10 + 20 * i, 34], "diameter": dia}
            for i in range(1, n_holes + 1)
        ],
        "dimensions": dims,
        "ops": [{"kind": "extrude", "profile": "plate", "height": 5.0}],
        "metadata": {},
    }


def _dim(i: str, v: float, target: str) -> dict:
    return {"type": "linear", "id": i, "value": v, "target": target}


# What the vision model actually answered for this sheet.
_NAM = [
    _dim("d1", 10, "h1.x"), _dim("d2", 143, "h2.x"), _dim("d3", 10, "h3.x"),
    _dim("y1", 16, "h1.y"), _dim("y2", 24, "h2.y"),
]


def test_the_margin_row_survives_y_numbers_in_the_pool() -> None:
    assert _end_margin_pitch_row([10, 143, 10, 16, 24], 306.0) == [10.0, 153.0, 296.0]


def test_a_single_axis_chain_reads_as_it_always_did() -> None:
    assert _end_margin_pitch_row([31, 420, 31], 2582.0) is not None
    assert len(_end_margin_pitch_row([31, 420, 31], 2582.0)) == 7


def test_margins_that_balance_only_by_coincidence_are_not_used() -> None:
    # 10 and 20 are different margins, nothing is stated twice: no row.
    assert _end_margin_pitch_row([10, 143, 20], 306.0) is None


def test_tagged_terms_complete_to_a_printed_number() -> None:
    assert _tagged_chain_stations([16, 24], 50.0, [10, 143, 10, 16, 24]) == [16.0, 40.0]


def test_a_missing_term_the_sheet_never_printed_is_not_invented() -> None:
    assert _tagged_chain_stations([16, 24], 50.0, [143, 16, 24]) == []      # no 10 anywhere
    assert _tagged_chain_stations([16], 50.0, [10, 16]) == []               # one term is no chain
    assert _tagged_chain_stations([20, 30], 50.0, [20, 30]) == []           # already sums: plain reader's case


def test_six_holes_are_laid_on_the_sheets_own_grid() -> None:
    out, notes = layout_placeholder_holes_from_pitch_dims(_plate_ir(list(_NAM)))
    holes = [f for f in out["features"] if f["kind"] == "hole"]
    assert len(holes) == 6
    assert sorted({round(h["center"][0]) for h in holes}) == [10, 153, 296]
    assert sorted({round(h["center"][1]) for h in holes}) == [16, 40]
    assert {h["position_source"] for h in holes} == {"chain_grid"}
    assert notes and notes[0]["code"] == "hole_position"


def test_a_grid_smaller_than_the_holes_never_deletes_any() -> None:
    # Only the y numbers are stated: the grid has two cells, the model read six holes.
    ir = _plate_ir([_dim("y1", 16, "h1.y"), _dim("y2", 24, "h2.y")])
    out, notes = layout_placeholder_holes_from_pitch_dims(ir)
    holes = [f for f in out["features"] if f["kind"] == "hole"]
    assert len(holes) == 6, "holes the model read must not be deleted by a smaller grid"
    assert not notes


def test_the_pipelines_own_placeholders_are_still_replaced_by_a_smaller_grid() -> None:
    # `midline_default` is a stand-in the pipeline made: its count is not a reading, so a
    # chain that explains fewer cells may replace it (tests/test_hole_normalize.py, Metalman).
    ir = _plate_ir([_dim("y1", 16, "h1.y"), _dim("y2", 24, "h2.y")])
    for f in ir["features"]:
        f["position_source"] = "midline_default"
    out, _ = layout_placeholder_holes_from_pitch_dims(ir)
    assert len([f for f in out["features"] if f["kind"] == "hole"]) == 2


def test_the_numbers_the_grid_was_built_from_stop_claiming_to_be_centres() -> None:
    from factory_kernel.ir import parse_sketch_ir
    from factory_kernel.verify import verify_sketch_ir

    out, _ = layout_placeholder_holes_from_pitch_dims(_plate_ir(list(_NAM)))
    coord = [d for d in out["dimensions"]
             if d.get("type") == "linear" and d.get("target", "").split(".")[-1] in ("x", "y")]
    assert coord == [], "chain terms must not stay bound as hole coordinates"
    carried = [d for d in out["dimensions"] if d.get("dim_type") == "chain"]
    assert sorted(d["value"] for d in carried) == [10, 10, 16, 24, 143]     # kept, not dropped
    report = verify_sketch_ir(parse_sketch_ir(out).ir, ocr_text="")
    assert "dimension_mismatch" not in [i.code for i in report.issues]


def test_the_callers_dimensions_are_not_mutated() -> None:
    ir = _plate_ir(list(_NAM))
    layout_placeholder_holes_from_pitch_dims(ir)
    assert all(d["type"] == "linear" for d in ir["dimensions"])


# ---- a long column: margins and pitch that fill the length exactly --------------------------

def _strip_ir(length: float = 500.0, width: float = 18.0) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": width, "height": length}],
        "features": [
            {"kind": "hole", "id": "h1", "center": [width / 2, 10], "diameter": 10.0},
            {"kind": "hole", "id": "h2", "center": [width / 2, length], "diameter": 7.0},   # on the edge itself
        ],
        "dimensions": [
            {"type": "linear", "id": "d1", "value": 10, "target": "h1"},
            {"type": "linear", "id": "d2", "value": 7, "target": "h2"},
            {"type": "linear", "id": "p1", "value": 80, "target": "h1"},
            {"type": "linear", "id": "p2", "value": 10, "target": "h2"},
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 4.5}],
        "metadata": {},
    }


def test_a_column_that_fills_the_length_is_laid_on_every_station() -> None:
    out, _ = layout_placeholder_holes_from_pitch_dims(_strip_ir())
    holes = [f for f in out["features"] if f["kind"] == "hole"]
    assert sorted(round(h["center"][1]) for h in holes) == [10, 90, 170, 250, 330, 410, 490]
    assert {round(h["center"][0], 1) for h in holes} == {9.0}


def test_the_stray_hole_on_the_edge_is_not_left_behind() -> None:
    out, _ = layout_placeholder_holes_from_pitch_dims(_strip_ir())
    assert not [f for f in out["features"] if f["kind"] == "hole" and f["center"][1] >= 500 - 1e-6]


def test_holes_the_layout_added_are_recorded_as_having_a_copied_diameter() -> None:
    out, _ = layout_placeholder_holes_from_pitch_dims(_strip_ir())
    rec = out["metadata"]["hole_diameters_copied"]
    assert rec["count"] == 5 and rec["diameters"]


def test_a_column_that_does_not_fill_the_length_is_not_invented() -> None:
    # 10 + 80 + 10 does not make a whole number of steps along 487: no column is laid.
    ir = _strip_ir(length=487.0)
    out, _ = layout_placeholder_holes_from_pitch_dims(ir)
    assert len([f for f in out["features"] if f["kind"] == "hole"]) <= 2


def test_the_copied_diameter_is_put_to_the_operator() -> None:
    from factory_kernel.standing_notes import standing_notes

    out, _ = layout_placeholder_holes_from_pitch_dims(_strip_ir())
    assert "hole_diameter_copied_note" in [n["code"] for n in standing_notes(out)]
    from factory_kernel.clarify_policy import is_hard

    assert not is_hard("hole_diameter_copied_note")


def test_the_join_carries_the_copied_diameter_and_slot_records() -> None:
    from factory_kernel.page_catalog import combine_page_irs

    def part(meta):
        return {
            "units": "mm",
            "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 10.0, "height": 10.0}],
            "ops": [{"kind": "extrude", "profile": "plate", "height": 2.0, "op": "add"}],
            "features": [], "dimensions": [], "metadata": meta,
        }

    joined = combine_page_irs([
        (1, part({"hole_diameters_copied": {"count": 5, "diameters": [7.0]}})),
        (2, part({"hole_diameters_copied": {"count": 2, "diameters": [7.0, 10.0]},
                  "slots_from_ink": {"count": 3, "slots": [{"width": 12.0, "length": 17.0}]}})),
    ])
    meta = joined["metadata"]
    assert meta["hole_diameters_copied"] == {"count": 7, "diameters": [7.0, 10.0]}
    assert meta["slots_from_ink"]["count"] == 3
