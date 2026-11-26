"""Four holes the model guessed as a grid take the two spacings it read and parked on the plate.

MEASURED 2026-11-26 on 013-260303-4586-HT: a 150 x 90 plate, `4-5φ` at 90 x 56 around a Ø25.4 bore. The model read 90
and 56, wrote them on `plate.d1` / `plate.d2`, placed the four holes 60 x 30 apart (its clarify: "estimated based on
symmetry"), and nothing downstream tied the two numbers to the holes.
"""
from __future__ import annotations

import copy

from factory_kernel.hole_normalize import reconcile_grid_pitches

#: The model's answer for HT part 1, as it came back (ids, values and positions unchanged).
HT = {
    "units": "mm", "view": "front",
    "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 150, "height": 90}],
    "features": [
        {"kind": "hole", "id": "h1", "center": [75, 45], "diameter": 25.4, "position_source": "vlm_proposed"},
        {"kind": "hole", "id": "h2_1", "center": [45, 45], "diameter": 5, "position_source": "vlm_proposed"},
        {"kind": "hole", "id": "h2_2", "center": [105, 45], "diameter": 5, "position_source": "vlm_proposed"},
        {"kind": "hole", "id": "h2_3", "center": [45, 15], "diameter": 5, "position_source": "vlm_proposed"},
        {"kind": "hole", "id": "h2_4", "center": [105, 15], "diameter": 5, "position_source": "vlm_proposed"},
    ],
    "ops": [{"kind": "extrude", "profile": "plate", "height": 6, "op": "add"}],
    "dimensions": [
        {"type": "linear", "id": "w", "value": 150, "target": "plate.w"},
        {"type": "linear", "id": "h", "value": 90, "target": "plate.h"},
        {"type": "linear", "id": "t", "value": 6, "target": "plate.t"},
        {"type": "linear", "id": "d1", "value": 90, "target": "plate.d1"},
        {"type": "linear", "id": "d2", "value": 56, "target": "plate.d2"},
        {"type": "diameter", "id": "h1", "value": 25.4, "target": "h1"},
        {"type": "diameter", "id": "h2", "value": 5, "target": "h2"},
    ],
    "metadata": {},
}


def _grid(ir) -> dict[str, list[float]]:
    return {f["id"]: f["center"] for f in ir["features"] if f["id"].startswith("h2_")}


def test_the_four_holes_sit_where_the_drawing_puts_them() -> None:
    out, notes = reconcile_grid_pitches(copy.deepcopy(HT))
    # 90 apart across the 150, 56 apart across the 90, centred on the plate (and on its bore).
    assert _grid(out) == {"h2_1": [30.0, 73.0], "h2_2": [120.0, 73.0], "h2_3": [30.0, 17.0],
                          "h2_4": [120.0, 17.0]}
    assert {f["position_source"] for f in out["features"] if f["id"].startswith("h2_")} == {"pitch_centred"}
    assert [n["code"] for n in notes] == ["hole_position"]


def test_each_hole_keeps_its_side_of_the_grid() -> None:
    out, _ = reconcile_grid_pitches(copy.deepcopy(HT))
    g = _grid(out)
    assert g["h2_1"][0] < g["h2_2"][0] and g["h2_3"][0] < g["h2_4"][0]
    assert g["h2_1"][1] > g["h2_3"][1] and g["h2_2"][1] > g["h2_4"][1]


def test_the_two_numbers_become_the_grid_s_pitches() -> None:
    out, _ = reconcile_grid_pitches(copy.deepcopy(HT))
    pitches = {d["id"]: d for d in out["dimensions"] if d["id"] in ("d1", "d2")}
    assert {d["dim_type"] for d in pitches.values()} == {"pitch"}
    assert all("," in d["target"] for d in pitches.values())
    assert out["metadata"]["hole_grid_reconciled"] == {"pitch_x": 90.0, "pitch_y": 56.0, "was": [60.0, 30.0]}


def test_the_bore_is_not_moved() -> None:
    out, _ = reconcile_grid_pitches(copy.deepcopy(HT))
    assert next(f for f in out["features"] if f["id"] == "h1")["center"] == [75, 45]


def test_the_input_is_not_changed() -> None:
    ir = copy.deepcopy(HT)
    reconcile_grid_pitches(ir)
    assert ir == HT


def test_holes_read_off_the_sheet_are_not_moved() -> None:
    ir = copy.deepcopy(HT)
    for f in ir["features"]:
        f["position_source"] = "read"
    assert reconcile_grid_pitches(ir)[1] == []


def test_a_grid_already_at_the_read_spacing_is_left_alone() -> None:
    ir = copy.deepcopy(HT)
    for f, c in zip(ir["features"][1:], ([30, 73], [120, 73], [30, 17], [120, 17])):
        f["center"] = c
    assert reconcile_grid_pitches(ir)[1] == []


def test_one_parked_number_is_not_enough() -> None:
    ir = copy.deepcopy(HT)
    ir["dimensions"] = [d for d in ir["dimensions"] if d["id"] != "d2"]
    assert reconcile_grid_pitches(ir)[1] == []


def test_numbers_on_the_plate_s_own_sides_are_not_spacings() -> None:
    ir = copy.deepcopy(HT)
    for d in ir["dimensions"]:
        if d["id"] == "d1":
            d["target"] = "plate.w"
    assert reconcile_grid_pitches(ir)[1] == []


def test_spacings_that_cannot_fit_on_either_axis_are_refused() -> None:
    ir = copy.deepcopy(HT)
    for d in ir["dimensions"]:
        if d["id"] == "d1":
            d["value"] = 148
        if d["id"] == "d2":
            d["value"] = 89
    assert reconcile_grid_pitches(ir)[1] == []


def test_a_square_guess_with_two_ways_to_fit_is_refused() -> None:
    """Both assignments fit a big plate and the model's grid was square: which number runs which way is unknown."""
    ir = copy.deepcopy(HT)
    ir["entities"][0].update(width=300, height=300)
    for f, c in zip(ir["features"][1:], ([100, 100], [200, 100], [100, 200], [200, 200])):
        f["center"] = c
    assert reconcile_grid_pitches(ir)[1] == []


def test_two_ways_to_fit_keep_the_model_s_wider_spacing_wider() -> None:
    ir = copy.deepcopy(HT)
    ir["entities"][0].update(width=300, height=300)
    for f, c in zip(ir["features"][1:], ([100, 150], [200, 150], [100, 120], [200, 120])):
        f["center"] = c                                   # 100 wide, 30 tall
    out, notes = reconcile_grid_pitches(ir)
    assert notes and out["metadata"]["hole_grid_reconciled"]["pitch_x"] == 90.0


def test_two_grids_are_left_alone() -> None:
    ir = copy.deepcopy(HT)
    ir["features"] = [f for f in ir["features"] if f["id"] != "h1"] + [
        {"kind": "hole", "id": f"g{i}", "center": c, "diameter": 8, "position_source": "vlm_proposed"}
        for i, c in enumerate(([60, 30], [90, 30], [60, 60], [90, 60]))]
    assert reconcile_grid_pitches(ir)[1] == []


def test_a_plate_of_two_parts_is_left_alone() -> None:
    ir = copy.deepcopy(HT)
    ir["entities"].append({"id": "tab", "kind": "rect", "corner": [200, 0], "width": 40, "height": 40})
    assert reconcile_grid_pitches(ir)[1] == []
