"""The description and the bore live in different parts, and must be brought together.

MEASURED 2026-09-14 on 452-260702-100-KS-452. Each child page runs its own doc lane over
its own crop, so the 308 plate's child holds the perimeter -- twelve holes, three a side,
`74 | 80 | 80 | 74`, `25 | 258 | 25` -- and never states their size, while
`**Hole:** 13 φ` is written in the child two pages later. Traced through four rebuilds:

    [PERI] w=308.0 h=308.0 bore=None          -> decline: no bore
    [PERI] w=25.0 h=125.0 bore=(13.0, ...)    -> pattern=None

Neither part exists while the other is being read, so no amount of threading text INTO
the child loop can put them together. The join is too late in the other direction: it
caps the document's text and truncates page 1's chain mid-number (`25 | 258 | 2`), so
the numbers that locate the holes do not survive to the other side.

Between the two -- every part read, nothing yet joined, each part's text still whole --
both are in hand.
"""
from __future__ import annotations

import pytest

pytest.importorskip("factory_kernel")

import factory_pipeline as FP  # noqa: E402

PERIMETER = """
- **Width:** 258 mm (center) + 25 mm (left) + 25 mm (right) = **308 mm**
### Hole Pattern
- **Arrangement:** 12 holes arranged in a rectangular perimeter pattern.
- **Hole Positioning:**
  - Top row: 3 holes
  - Bottom row: 3 holes
  - Left column: 3 holes
  - Right column: 3 holes
  - *Note: Corners are not occupied by holes.*
- **Top Edge:** 74 | 80 | 80 | 74
- **Bottom Edge:** 25 | 258 | 25
"""
BORE_PAGE = "### Item 2: Z-Bend Part\n*   **Hole:** 13 \u03c6 (13mm diameter)\n"


def _plate(w, h, text, holes=()):
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": w, "height": h}],
        "features": list(holes), "dimensions": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
        "metadata": {"ocr_text": text},
    }


def _ks452():
    return [
        (1, _plate(308.0, 308.0, PERIMETER)),
        (2, _plate(125.0, 25.0, BORE_PAGE)),
    ]


def test_the_plate_gets_its_twelve_holes() -> None:
    children = _ks452()
    FP._place_described_holes(children, ["", ""])
    holes = [f for f in children[0][1]["features"] if f.get("kind") == "hole"]
    assert len(holes) == 12, holes


def test_they_take_the_bore_from_the_other_part() -> None:
    children = _ks452()
    FP._place_described_holes(children, ["", ""])
    holes = [f for f in children[0][1]["features"] if f.get("kind") == "hole"]
    assert {f["diameter"] for f in holes} == {13.0}, holes


def test_they_land_where_the_chains_say() -> None:
    children = _ks452()
    FP._place_described_holes(children, ["", ""])
    got = {(round(f["center"][0], 1), round(f["center"][1], 1))
           for f in children[0][1]["features"] if f.get("kind") == "hole"}
    want = set()
    for x in (74.0, 154.0, 234.0):
        want.add((x, 25.0)); want.add((x, 283.0))
    for y in (74.0, 154.0, 234.0):
        want.add((25.0, y)); want.add((283.0, y))
    assert got == want, sorted(got ^ want)


def test_the_operator_is_told_they_came_from_a_description() -> None:
    children = _ks452()
    notes, _ = FP._place_described_holes(children, ["", ""])
    assert [n.get("code") for n in notes] == ["holes_placed_from_description"], notes


def test_the_note_travels_once_not_per_part() -> None:
    """Two plates described the same way is one fact about the document."""
    children = _ks452() + [(3, _plate(308.0, 308.0, PERIMETER))]
    notes, _ = FP._place_described_holes(children, ["", "", ""])
    assert len(notes) == 1, notes


def test_a_part_that_states_no_pattern_is_untouched() -> None:
    children = _ks452()
    before = list(children[1][1]["features"])
    FP._place_described_holes(children, ["", ""])
    assert children[1][1]["features"] == before


def test_the_chains_stay_part_local() -> None:
    """A neighbour's chain must not locate this plate's holes: only the BORE crosses."""
    children = [
        (1, _plate(308.0, 308.0, "**Hole:** 13 \u03c6\n12 holes in a perimeter pattern.")),
        (2, _plate(125.0, 25.0, PERIMETER)),
    ]
    FP._place_described_holes(children, ["", ""])
    holes = [f for f in children[0][1]["features"] if f.get("kind") == "hole"]
    assert holes == [], "page 2's chains located page 1's holes"


def test_it_runs_before_the_join() -> None:
    import inspect

    src = inspect.getsource(FP._run_factory_fugu_pipeline)
    place = src.find("_place_described_holes(\n                    child_irs")
    join = src.find("combine_page_irs(child_irs)")
    assert place != -1, "the pass never runs"
    assert join != -1 and place < join, (
        "each part's text must still be whole -- the join caps and truncates it"
    )


def test_no_children_is_not_a_crash() -> None:
    assert FP._place_described_holes([], []) == ([], 0)


def test_the_document_records_how_many_were_placed() -> None:
    """The join builds fresh metadata, so a fact stamped on a child reaches the
    document only if it is handed over -- and `standing_notes` re-derives the
    operator's warning from that record at every commit point."""
    children = _ks452()
    _, total = FP._place_described_holes(children, ["", ""])
    assert total == 12, total


def test_the_operator_warning_survives_a_clarify_rebuild() -> None:
    """A one-off clarify entry is dropped when the list is rebuilt; this one must not
    be. MEASURED 2026-09-14: twelve holes were placed on KS-452 from a description and
    the shipped job said nothing about it at all."""
    from factory_kernel.standing_notes import standing_notes

    notes = standing_notes({
        "features": [], "metadata": {"holes_placed_from_description": 12},
    })
    assert [n["code"] for n in notes] == ["holes_placed_from_description"], notes
    assert "12" in notes[0]["message_en"], notes[0]


def test_a_document_with_no_described_holes_says_nothing() -> None:
    from factory_kernel.standing_notes import standing_notes

    assert standing_notes({"features": [], "metadata": {}}) == []
