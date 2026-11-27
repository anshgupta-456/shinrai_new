"""The same centre given to two holes is where neither of them is: it is the spacing the drawing prints.

MEASURED 2026-11-27 on 013-260303-4586-HT, the same model on the .206 box (RTX 2060 SUPER + 3060): part 1 (a 150 x 90
web, `4-5φ` at 90 x 56 around a Ø25.4 bore) came back with NO features and these dimensions -- 90 and 56 as the
centre of `h1`, the same 90 and 56 as the centre of `h2`, Ø25.4 on `h1`, Ø5 on `h3`. On the .53 box the same model had
parked 90 and 56 on the plate and the grid step placed the four holes; here nothing could, the re-ask skipped every id
(each was described only by attributes) and the named-hole fallback made three Ø5 stand-ins on a midline -- the bore
became a Ø5.
"""
from __future__ import annotations

import copy

import pytest

pytest.importorskip("factory_kernel")

from extract_sketch import _normalize_vision_ir  # noqa: E402
from factory_kernel.hole_normalize import reconcile_grid_pitches  # noqa: E402
from ir_self_consistency import park_shared_centres, repair_self_consistency  # noqa: E402
from undeclared_features import accept, apply_located, askable_ids  # noqa: E402

#: The model's answer for HT part 1 on .206, as it came back (job 492b9520..., 2026-11-27).
HT206 = {
    "units": "mm", "view": "front",
    "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 150, "height": 90}],
    "features": None,
    "dimensions": [
        {"type": "linear", "id": "w", "value": 150, "target": "plate.w"},
        {"type": "linear", "id": "h", "value": 90, "target": "plate.h"},
        {"type": "linear", "id": "t", "value": 44, "target": "plate.t"},
        {"type": "linear", "id": "d1", "value": 90, "target": "h1.center.x"},
        {"type": "linear", "id": "d2", "value": 56, "target": "h1.center.y"},
        {"type": "diameter", "id": "d3", "value": 25.4, "target": "h1.diameter"},
        {"type": "linear", "id": "d4", "value": 90, "target": "h2.center.x"},
        {"type": "linear", "id": "d5", "value": 56, "target": "h2.center.y"},
        {"type": "diameter", "id": "d6", "value": 5, "target": "h3.diameter"},
    ],
    "ops": [{"kind": "extrude", "profile": "plate", "height": 44, "op": "add"}],
    "clarify": [{"code": "hole_position", "message_en": "Hole positions estimated — review.",
                 "message_ja": "穴位置は推定です。確認してください。"}],
}


def _targets(doc) -> dict[str, str]:
    return {d["id"]: d["target"] for d in doc["dimensions"]}


def test_the_shared_pair_is_parked_on_the_plate_once() -> None:
    doc, rewrites = park_shared_centres(copy.deepcopy(HT206))
    t = _targets(doc)
    assert t["d1"] == "plate.d1" and t["d2"] == "plate.d2"
    # the second copy of the same reading names nothing any more
    assert t["d4_superseded"] == "" and t["d5_superseded"] == ""
    assert t["d3"] == "h1.diameter" and t["d6"] == "h3.diameter"
    assert rewrites and "h1" in rewrites[0] and "h2" in rewrites[0]


def test_the_input_is_not_changed() -> None:
    doc = copy.deepcopy(HT206)
    park_shared_centres(doc)
    assert doc == HT206


def test_after_parking_the_bore_and_the_callout_are_what_is_asked_about() -> None:
    doc, notes = repair_self_consistency(copy.deepcopy(HT206))
    assert notes["centre_pair_read_as_spacing"]
    assert askable_ids(doc) == ["h1", "h3"]


def test_two_sized_holes_sharing_a_centre_are_a_stepped_bore_not_a_spacing() -> None:
    doc = copy.deepcopy(HT206)
    doc["dimensions"].append({"type": "diameter", "id": "d7", "value": 12, "target": "h2.diameter"})
    out, rewrites = park_shared_centres(doc)
    assert rewrites == [] and _targets(out)["d1"] == "h1.center.x"


def test_a_centre_given_once_is_a_centre() -> None:
    doc = copy.deepcopy(HT206)
    doc["dimensions"] = [d for d in doc["dimensions"] if d["id"] not in ("d4", "d5")]
    assert park_shared_centres(doc)[1] == []


def test_two_pairs_that_differ_are_two_centres() -> None:
    doc = copy.deepcopy(HT206)
    for d in doc["dimensions"]:
        if d["id"] == "d5":
            d["value"] = 30
    assert park_shared_centres(doc)[1] == []


def test_two_shared_pairs_are_two_spacings_nobody_can_tell_apart() -> None:
    doc = copy.deepcopy(HT206)
    doc["dimensions"] += [
        {"type": "linear", "id": "e1", "value": 30, "target": "h4.center.x"},
        {"type": "linear", "id": "e2", "value": 20, "target": "h4.center.y"},
        {"type": "linear", "id": "e3", "value": 30, "target": "h5.center.x"},
        {"type": "linear", "id": "e4", "value": 20, "target": "h5.center.y"},
    ]
    assert park_shared_centres(doc)[1] == []


def test_with_two_outlines_there_is_no_one_plate_to_park_on() -> None:
    doc = copy.deepcopy(HT206)
    doc["entities"].append({"id": "tab", "kind": "rect", "corner": [200, 0], "width": 40, "height": 40})
    assert park_shared_centres(doc)[1] == []


def test_the_part_comes_out_as_drawn() -> None:
    """The whole chain on the .206 answer: park, ask (a canned answer in the model's style), normalise, grid."""
    doc, _ = repair_self_consistency(copy.deepcopy(HT206))
    ids = askable_ids(doc)
    answer = {"features": [
        {"id": "h1", "center_x": 75, "center_y": 45, "diameter": 25.4, "count": 1},
        # the model's own guess at the four, 60 x 30 apart -- what it did on .53
        {"id": "h3", "center_x": 45, "center_y": 60, "diameter": 5, "count": 4},
        {"id": "h3", "center_x": 105, "center_y": 60, "diameter": 5, "count": 4},
        {"id": "h3", "center_x": 45, "center_y": 30, "diameter": 5, "count": 4},
        {"id": "h3", "center_x": 105, "center_y": 30, "diameter": 5, "count": 4},
    ]}
    doc = apply_located(doc, accept(doc, ids, answer))
    ir, notes = reconcile_grid_pitches(_normalize_vision_ir(doc))
    holes = {f["id"]: ([float(v) for v in f["center"]], float(f["diameter"]))
             for f in ir["features"] if f.get("kind") == "hole"}
    assert sorted(holes) == ["h1", "h3_1", "h3_2", "h3_3", "h3_4"], holes
    assert sorted(tuple(c) for c, d in holes.values() if d == 5.0) == [
        (30.0, 17.0), (30.0, 73.0), (120.0, 17.0), (120.0, 73.0)]
    assert holes["h1"] == ([75.0, 45.0], 25.4)
    assert [n["code"] for n in notes] == ["hole_position"]
