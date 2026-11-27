"""The re-ask asks about a bore sized as `h1.diameter`, and can bring back a `4-5φ` group as four holes.

MEASURED 2026-11-27 on 013-260303-4586-HT (.206 box): the model sized its bore as `h1.diameter = 25.4` and its
`4-5φ` group as `h3.diameter = 5`, declared neither, and the re-ask asked about NEITHER -- it took an id described
only by attributes for a shape like a slot's `.w`/`.h`. A diameter is a bore's size, whatever way it is written.
And one id stood for four holes: the question could only ever bring one back.
"""
from __future__ import annotations

import copy

import pytest

pytest.importorskip("factory_kernel")

import undeclared_features as U  # noqa: E402
from undeclared_features import accept, askable_ids, build_prompt  # noqa: E402

DOC = {
    "units": "mm", "view": "front",
    "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 150, "height": 90}],
    "features": [],
    "dimensions": [
        {"type": "linear", "id": "w", "value": 150, "target": "plate.w"},
        {"type": "diameter", "id": "d3", "value": 25.4, "target": "h1.diameter"},
        {"type": "diameter", "id": "d6", "value": 5, "target": "h3.diameter"},
        {"type": "linear", "id": "s1", "value": 40, "target": "slot.w"},
        {"type": "linear", "id": "s2", "value": 12, "target": "slot.h"},
    ],
}


def _e(fid, x, y, d, count=None):
    out = {"id": fid, "center_x": x, "center_y": y, "diameter": d}
    if count is not None:
        out["count"] = count
    return out


FOUR = [_e("h3", 30, 73, 5, 4), _e("h3", 120, 73, 5, 4), _e("h3", 30, 17, 5, 4), _e("h3", 120, 17, 5, 4)]


def test_a_size_written_as_an_attribute_is_a_bore() -> None:
    assert askable_ids(DOC) == ["h1", "h3"]


def test_a_slot_described_by_its_extents_is_still_not_asked_about() -> None:
    assert "slot" not in askable_ids(DOC)


def test_a_radius_attribute_is_a_bore_too() -> None:
    doc = copy.deepcopy(DOC)
    doc["dimensions"].append({"type": "linear", "id": "r9", "value": 4, "target": "h7.radius"})
    assert "h7" in askable_ids(doc)
    out = accept(doc, ["h7"], {"features": [_e("h7", 50, 50, 99)]})
    assert out and out[0]["diameter"] == 8.0


def test_the_question_asks_for_the_printed_count() -> None:
    prompt = build_prompt(DOC, ["h1", "h3"])
    assert "4-5φ" in prompt and "count" in prompt
    assert "count" in U._SCHEMA["properties"]["features"]["items"]["required"]


def test_a_group_comes_back_as_its_holes() -> None:
    out = accept(DOC, ["h3"], {"features": FOUR})
    assert [f["id"] for f in out] == ["h3_1", "h3_2", "h3_3", "h3_4"]
    assert {f["diameter"] for f in out} == {5.0}
    assert [f["center"] for f in out] == [[30.0, 73.0], [120.0, 73.0], [30.0, 17.0], [120.0, 17.0]]


def test_the_printed_count_is_the_guard() -> None:
    assert accept(DOC, ["h3"], {"features": FOUR[:3]}) == []                     # four printed, three given
    assert accept(DOC, ["h3"], {"features": FOUR + [_e("h3", 75, 45, 5, 4)]}) == []   # four printed, five given


def test_counts_that_disagree_are_refused() -> None:
    mixed = FOUR[:3] + [_e("h3", 120, 17, 5, 3)]
    assert accept(DOC, ["h3"], {"features": mixed}) == []


def test_two_holes_of_a_group_in_one_place_are_refused() -> None:
    same = FOUR[:3] + [_e("h3", 30.5, 17, 5, 4)]
    assert accept(DOC, ["h3"], {"features": same}) == []


def test_one_hole_of_a_group_off_the_part_refuses_the_group() -> None:
    off = FOUR[:3] + [_e("h3", 200, 17, 5, 4)]
    assert accept(DOC, ["h3"], {"features": off}) == []


def test_a_group_name_already_taken_is_refused() -> None:
    doc = copy.deepcopy(DOC)
    doc["features"] = [{"kind": "hole", "id": "h3_2", "center": [10, 10], "diameter": 3}]
    assert accept(doc, ["h3"], {"features": FOUR}) == []


def test_a_group_and_a_single_hole_in_one_answer() -> None:
    out = accept(DOC, ["h1", "h3"], {"features": [_e("h1", 75, 45, 25.4, 1)] + FOUR})
    assert [f["id"] for f in out] == ["h1", "h3_1", "h3_2", "h3_3", "h3_4"]
    assert out[0]["diameter"] == 25.4


def test_without_a_count_an_id_is_one_hole() -> None:
    out = accept(DOC, ["h3"], {"features": [_e("h3", 30, 73, 5), _e("h3", 120, 73, 5)]})
    assert [f["id"] for f in out] == ["h3"] and out[0]["center"] == [30.0, 73.0]
