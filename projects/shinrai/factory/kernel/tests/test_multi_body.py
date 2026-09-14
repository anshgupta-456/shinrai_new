"""Splitting a sheet that carries two parts into the one part this job models."""
from __future__ import annotations

from factory_kernel.multi_body import split_disjoint_bodies


def _ir(entities: list[dict], ops: list[dict]) -> dict:
    return {"units": "mm", "entities": entities, "ops": ops, "features": [], "dimensions": []}


def test_two_parts_side_by_side_keep_the_larger() -> None:
    """normaldrawing_2 sheet 1: a 110 x 110 plate and a second part beside it were
    unioned into a 120 x 110 solid that is neither."""
    ir, notes = split_disjoint_bodies(_ir(
        [{"kind": "rect", "id": "plate1", "corner": [0, 0], "width": 110, "height": 110},
         {"kind": "rect", "id": "plate2", "corner": [200, 0], "width": 120, "height": 90}],
        [{"kind": "extrude", "profile": "plate1", "height": 1.6, "op": "add"},
         {"kind": "extrude", "profile": "plate2", "height": 1.6, "op": "add"}],
    ))
    assert [o["profile"] for o in ir["ops"]] == ["plate1"]
    assert [c.code for c in notes] == ["multi_body_split"]
    assert "plate2" in notes[0].message_en and "120x90" in notes[0].message_en
    assert ir["metadata"]["multi_body_split"]["set_aside"] == ["plate2"]


def test_overlapping_bodies_are_one_part_and_stay_together() -> None:
    """A boss on a plate is two adds and ONE part. Splitting there would remove geometry
    the drawing put on the part."""
    ir, notes = split_disjoint_bodies(_ir(
        [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 200, "height": 100},
         {"kind": "circle", "id": "boss", "center": [100, 50], "diameter": 40}],
        [{"kind": "extrude", "profile": "plate", "height": 5, "op": "add"},
         {"kind": "extrude", "profile": "boss", "height": 12, "op": "add"}],
    ))
    assert len(ir["ops"]) == 2 and notes == []


def test_a_cut_is_never_treated_as_a_second_body() -> None:
    ir, notes = split_disjoint_bodies(_ir(
        [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 200, "height": 100},
         {"kind": "rect", "id": "win", "corner": [500, 500], "width": 20, "height": 20}],
        [{"kind": "extrude", "profile": "plate", "height": 5, "op": "add"},
         {"kind": "extrude", "profile": "win", "height": 5, "op": "cut"}],
    ))
    assert len(ir["ops"]) == 2 and notes == []


def test_a_single_body_is_returned_untouched() -> None:
    src = _ir(
        [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 80, "height": 80}],
        [{"kind": "extrude", "profile": "plate", "height": 8, "op": "add"}],
    )
    ir, notes = split_disjoint_bodies(src)
    assert ir is src and notes == []


def test_two_parts_stacked_on_the_origin_are_still_two_parts() -> None:
    """A reader that recognises two parts but has no layout puts both at (0,0).
    normaldrawing_2 sheet 1: 110 x 110 and 120 x 90, both at the origin, unioned into a
    120 x 110 solid that is neither part."""
    ir, notes = split_disjoint_bodies(_ir(
        [{"kind": "rect", "id": "plate1", "corner": [0, 0], "width": 110, "height": 110},
         {"kind": "rect", "id": "plate2", "corner": [0, 0], "width": 120, "height": 90}],
        [{"kind": "extrude", "profile": "plate1", "height": 1.6, "op": "add"},
         {"kind": "extrude", "profile": "plate2", "height": 1.6, "op": "add"}],
    ))
    assert [o["profile"] for o in ir["ops"]] == ["plate1"], "110x110 is the larger area"
    assert [c.code for c in notes] == ["multi_body_split"]


def test_keep_all_bodies_does_not_drop_the_smaller_pages() -> None:
    """Three pages combined on purpose must not be reduced back to the largest."""
    ir, notes = split_disjoint_bodies({
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "p1_plate", "corner": [0, 0], "width": 80, "height": 80},
            {"kind": "rect", "id": "p2_plate", "corner": [100, 0], "width": 50, "height": 50},
        ],
        "ops": [
            {"kind": "extrude", "profile": "p1_plate", "height": 3.2, "op": "add"},
            {"kind": "extrude", "profile": "p2_plate", "height": 2.3, "op": "add"},
        ],
        "features": [],
        "metadata": {"keep_all_bodies": True},
    })
    assert [o["profile"] for o in ir["ops"]] == ["p1_plate", "p2_plate"]
    assert notes == []


def test_a_boss_on_the_same_corner_is_contained_and_stays() -> None:
    ir, notes = split_disjoint_bodies(_ir(
        [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 200, "height": 100},
         {"kind": "rect", "id": "pad", "corner": [0, 0], "width": 40, "height": 40}],
        [{"kind": "extrude", "profile": "plate", "height": 5, "op": "add"},
         {"kind": "extrude", "profile": "pad", "height": 12, "op": "add"}],
    ))
    assert len(ir["ops"]) == 2 and notes == []
