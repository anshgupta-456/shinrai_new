"""A plate sized from its printed chains, and holed from its drawn marks, tells the operator so -- also after the join.

The join builds fresh metadata, so a record a part wrote reaches the document only if it is carried. KS-452 page 1 is
two plates read this way (308 x 170 with 7 holes, 308 x 308 with 12): the note must name both.
"""
from __future__ import annotations

from factory_kernel.page_catalog import combine_page_irs
from factory_kernel.standing_notes import standing_notes


def _plate(w: float, h: float, record: dict | None) -> dict:
    return {
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0], "width": w, "height": h}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
        "features": [], "dimensions": [],
        "metadata": {"plate_from_chains": record} if record else {},
    }


A = {"from": [290.0, 145.0], "to": [308.0, 170.0], "holes": 7, "marks": 7, "diameter": 13.0, "diameter_from": "sheet"}
B = {"from": [308.0, 308.0], "to": [308.0, 308.0], "holes": 12, "marks": 12, "diameter": 13.0,
     "diameter_from": "sheet"}


def _note(ir: dict) -> dict | None:
    return next((n for n in standing_notes(ir) if n.get("code") == "plate_from_chains_note"), None)


def test_the_join_carries_every_plate_read_this_way() -> None:
    joined = combine_page_irs([(1, _plate(290, 145, A)), (1, _plate(308, 308, B)), (2, _plate(50, 50, None))])
    rec = joined["metadata"]["plate_from_chains"]
    assert rec["plates"] == 2 and rec["holes"] == 19 and rec["diameters"] == [13.0]
    assert rec["sizes"] == [[308.0, 170.0], [308.0, 308.0]] and rec["diameter_from"] == "sheet"


def test_the_note_names_both_plates_and_their_holes() -> None:
    note = _note(combine_page_irs([(1, _plate(290, 145, A)), (1, _plate(308, 308, B))]))
    assert note is not None
    assert "2 plate(s)" in note["message_en"] and "308 × 170" in note["message_en"] and "19 hole(s)" in note["message_en"]
    assert "Ø13" in note["message_en"] and "穴 19 個" in note["message_ja"]


def test_one_plate_s_own_record_gives_the_note_too() -> None:
    note = _note(_plate(308, 170, A))
    assert note is not None and "1 plate(s)" in note["message_en"] and "7 hole(s)" in note["message_en"]


def test_a_plate_sized_without_holes_does_not_claim_any() -> None:
    note = _note(_plate(308, 170, {"from": [290, 145], "to": [308, 170], "holes": 0,
                                   "why_no_holes": "no hole size is printed"}))
    assert note is not None and "hole" not in note["message_en"].split("before quoting")[0].split("mm).")[1]


def test_no_record_no_note() -> None:
    assert _note(_plate(308, 170, None)) is None


#: normaldrawing_2 ③ (2026-11-26): a chamfered plate, Ø7.9 × 3 and Ø4.2 × 1 placed on its ticks, two Ø4.2 drawn mid-span.
C = {"from": [110.0, 110.0], "to": [110.0, 110.0], "outline": "polygon", "corners": 5, "holes": 4,
     "diameters": [4.2, 7.9], "diameter": 7.9, "diameter_from": "plate", "unplaced": 2, "printed_holes": 6}


def test_a_cut_corner_plate_says_so_and_names_what_it_left_out() -> None:
    note = _note(_plate(110, 110, C))
    assert note is not None
    assert "cut corner" in note["message_en"] and "Ø4.2/Ø7.9" in note["message_en"]
    assert "2 more hole(s)" in note["message_en"] and "穴 2 個" in note["message_ja"]


def test_the_join_carries_every_size_and_what_was_left_out() -> None:
    rec = combine_page_irs([(1, _plate(110, 110, C)), (1, _plate(308, 308, B))])["metadata"]["plate_from_chains"]
    assert rec["diameters"] == [4.2, 7.9, 13.0] and rec["cut_corner_plates"] == 1 and rec["unplaced"] == 2


#: normaldrawing_2 ② (2026-11-27): a stepped triangle read on the second look; the model drew its two R3 as arcs.
D = {"from": [90.0, 90.0], "to": [90.0, 91.6], "outline": "polygon", "corners": 13, "holes": 0,
     "rounded_corners_square": 2}


def test_rounded_corners_built_square_are_said_and_carried() -> None:
    note = _note(_plate(90, 91.6, D))
    assert note is not None and "2 rounded corner(s)" in note["message_en"] and "R をご確認" in note["message_ja"]
    rec = combine_page_irs([(1, _plate(90, 91.6, D)), (1, _plate(110, 110, C))])["metadata"]["plate_from_chains"]
    assert rec["rounded_corners_square"] == 2 and rec["cut_corner_plates"] == 2
    assert "rounded corner" not in _note(_plate(110, 110, C))["message_en"]


#: normaldrawing_2 ① (2026-11-27): its two diagonal cut-outs placed by the chain printed along them.
E = {"from": [110.0, 121.0], "to": [110.0, 110.0], "outline": "polygon", "corners": 7, "holes": 3,
     "diameters": [8.2], "diameter": 8.2, "diameter_from": "plate", "slots": 2, "slot_size": [1.6, 20.0]}


def test_slots_placed_by_their_chain_are_said_and_carried() -> None:
    note = _note(_plate(110, 110, E))
    assert note is not None and "2 slot(s) 1.6 × 20" in note["message_en"] and "round ends" in note["message_en"]
    assert "長穴・切抜 2 か所（1.6 × 20）" in note["message_ja"]
    rec = combine_page_irs([(1, _plate(110, 110, E)), (1, _plate(90, 91.6, D))])["metadata"]["plate_from_chains"]
    assert rec["slots"] == 2 and rec["slot_size"] == [1.6, 20.0]
    assert "slot" not in _note(_plate(110, 110, C))["message_en"]
