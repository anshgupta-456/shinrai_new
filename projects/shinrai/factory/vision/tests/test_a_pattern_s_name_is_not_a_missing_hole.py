"""A dimension on a pattern's shared name (`h2` for `h2_1` .. `h2_4`) is about the pattern, not a hole nobody declared.

MEASURED 2026-11-26 on 013-260303-4586-HT: the model declared `4-5φ` as `h2_1` .. `h2_4` and put the printed `5` on
`h2`. Read as an undeclared hole, it was asked for and placed as a fifth Ø5 -- in the middle of the plate's Ø25.4 bore.
"""
from __future__ import annotations

from extract_sketch import _dangling_hole_ids
from ir_self_consistency import names_a_group, undeclared_reference_ids

HT = {
    "entities": [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 150, "height": 90}],
    "features": [{"kind": "hole", "id": "h1", "center": [75, 45], "diameter": 25.4}]
    + [{"kind": "hole", "id": f"h2_{i}", "center": c, "diameter": 5}
       for i, c in enumerate(([45, 45], [105, 45], [45, 15], [105, 15]), start=1)],
    "ops": [{"kind": "extrude", "profile": "plate", "height": 44, "op": "add"}],
    "dimensions": [{"type": "diameter", "id": "h2", "value": 5, "target": "h2"},
                   {"type": "diameter", "id": "h1", "value": 25.4, "target": "h1"}],
}


def test_the_group_name_is_recognised() -> None:
    known = {"h1", "h2_1", "h2_2", "h2_3", "h2_4"}
    assert names_a_group("h2", known) and names_a_group("h2", {"h2-1", "h2-2"})
    assert not names_a_group("h3", known) and not names_a_group("h2", {"h2"}) and not names_a_group("", known)
    assert not names_a_group("h", {"hole1"})                # a prefix of an id is not its group


def test_it_is_not_reported_as_an_undeclared_hole() -> None:
    assert "h2" not in undeclared_reference_ids(HT)


def test_it_is_not_asked_for_as_a_hole() -> None:
    assert "h2" not in _dangling_hole_ids(HT)


def test_a_hole_that_really_is_missing_still_is() -> None:
    doc = {**HT, "dimensions": [*HT["dimensions"], {"type": "diameter", "id": "d9", "value": 9, "target": "h9"}]}
    assert "h9" in _dangling_hole_ids(doc) and "h9" in undeclared_reference_ids(doc)
