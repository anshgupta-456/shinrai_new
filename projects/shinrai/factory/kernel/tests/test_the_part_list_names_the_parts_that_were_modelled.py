"""The operator's part picker must offer the parts the model actually contains.

MEASURED 2026-09-14 on 452-260702-100-KS-452. The document models FOUR parts --
`p1_plate`, `p1b_plate`, `p2_l_profile`, `p3_l_profile` -- and the picker offered THREE:

    parts:    page-01, page-02, page-03
    entities: p1_plate, p1b_plate, p2_l_profile, p3_l_profile

Page 1 draws two plates, the splitter found both, and both were modelled -- then the
part list collapsed them back into one entry, because it was built per PAGE. The two
things the operator sees disagree about how many parts there are, and the second plate
is not selectable at all.

`combine_page_irs` already keeps two parts off one page apart everywhere else: it
prefixes their ids `p1_` and `p1b_` precisely so the second does not overwrite the first.
The part list is the one place that never learned the same trick, so it emitted the same
`page-01` twice -- or, once the caller's per-page list replaced it, only once.

Part ids follow the entity prefixes: `page-01`, `page-01b`. A lock still resolves to its
PAGE, because that is what re-running a selection needs.
"""
from __future__ import annotations

from factory_kernel.page_catalog import (
    combine_page_irs,
    page_from_part_id,
    page_part_id,
)


def _plate(name: str, w: float, h: float) -> dict:
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": name, "corner": [0.0, 0.0],
                      "width": w, "height": h}],
        "features": [], "dimensions": [],
        "ops": [{"kind": "extrude", "profile": name, "height": 3.2, "op": "add"}],
        "metadata": {"ocr_text": f"{name} {w} x {h}"},
    }


#: KS-452 as it reads: page 1 twice (two plates), then pages 2 and 3.
KS452 = [
    (1, _plate("plate", 272.0, 145.0)),
    (1, _plate("plate", 308.0, 308.0)),
    (2, _plate("bar", 128.2, 125.0)),
    (3, _plate("bar", 70.0, 66.5)),
]


def test_every_modelled_part_is_offered() -> None:
    out = combine_page_irs(KS452)
    assert len(out.get("parts") or []) == 4, out.get("parts")


def test_no_two_parts_share_an_id() -> None:
    """The defect: two plates off page 1 both called `page-01`, so one of them cannot
    be selected however the picker is clicked."""
    ids = [p["id"] for p in combine_page_irs(KS452)["parts"]]
    assert len(ids) == len(set(ids)), ids


def test_the_ids_follow_the_entity_prefixes() -> None:
    """`p1_` / `p1b_` for the entities, `page-01` / `page-01b` for the parts, so the
    two halves of the record can be read against each other."""
    ids = [p["id"] for p in combine_page_irs(KS452)["parts"]]
    assert ids == ["page-01", "page-01b", "page-02", "page-03"], ids


def test_a_part_still_locks_to_its_page() -> None:
    """Selecting the second plate re-runs page 1 -- there is no other page to run."""
    assert page_from_part_id("page-01b") == 1
    assert page_from_part_id("page-01") == 1
    assert page_from_part_id("page-03") == 3


def test_a_circled_numeral_is_still_not_a_page_lock() -> None:
    assert page_from_part_id("part-01") is None
    assert page_from_part_id("") is None
    assert page_from_part_id(None) is None


def test_the_part_says_which_page_it_came_off() -> None:
    parts = combine_page_irs(KS452)["parts"]
    assert [p["page"] for p in parts] == [1, 1, 2, 3], parts


def test_one_part_per_page_is_unchanged() -> None:
    """The ordinary multi-page document must keep the ids it always had."""
    pages = [(1, _plate("plate", 40.0, 40.0)), (2, _plate("plate", 50.0, 50.0))]
    ids = [p["id"] for p in combine_page_irs(pages)["parts"]]
    assert ids == ["page-01", "page-02"], ids


def test_the_id_helper_takes_an_index() -> None:
    assert page_part_id(1) == "page-01"
    assert page_part_id(1, 0) == "page-01"
    assert page_part_id(1, 1) == "page-01b"
    assert page_part_id(12, 2) == "page-12c"


def test_a_single_part_document_offers_no_picker() -> None:
    """One part is not a choice."""
    out = combine_page_irs([(1, _plate("plate", 40.0, 40.0))])
    assert not out.get("parts"), out.get("parts")
