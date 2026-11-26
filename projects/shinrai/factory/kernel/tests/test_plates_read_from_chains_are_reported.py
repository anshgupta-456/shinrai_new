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
