"""A reader that measures the same hole twice has still seen one hole.

`_dimensioned_but_unmodelled` is one of the three sources behind "the drawing calls out
~N holes/features but only M were modeled" -- the reader's OWN dimensions, naming features
it never emitted. It counted DIMENSIONS.

MEASURED 2026-09-15 on `225-260702-100-KS`. The model returned

    {"type": "linear", "id": "d1", "value": 180, "target": "h1"}
    {"type": "radius", "id": "r1", "value":   9, "target": "h1"}
    {"type": "linear", "id": "d2", "value":  18, "target": "h2"}
    {"type": "linear", "id": "d3", "value":  18, "target": "h3"}
    {"type": "linear", "id": "d4", "value":  10, "target": "h4"}

-- four holes, one of them measured twice (a position AND its radius, which is the normal
way to describe a bore). The operator was told **"~5 holes"**, and that number is not
cosmetic: it is what `feature_count_underfit` reports and what the repair gate goes looking
for, so the loop hunts a fifth hole nobody drew.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import _dimensioned_but_unmodelled


def _ir(dimensions, features=()):
    out = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 270.0, "height": 240.0}],
        "features": list(features),
        "dimensions": list(dimensions),
        "ops": [{"kind": "extrude", "profile": "plate", "height": 20.0, "op": "add"}],
    })
    assert out.ir is not None, out.errors
    return out.ir


KS225 = [
    {"type": "linear", "id": "d1", "value": 180.0, "target": "h1"},
    {"type": "radius", "id": "r1", "value": 9.0, "target": "h1"},
    {"type": "linear", "id": "d2", "value": 18.0, "target": "h2"},
    {"type": "linear", "id": "d3", "value": 18.0, "target": "h3"},
    {"type": "linear", "id": "d4", "value": 10.0, "target": "h4"},
]


def test_a_position_and_a_radius_are_one_hole() -> None:
    """ks225 verbatim: four holes, five dimensions."""
    assert _dimensioned_but_unmodelled(_ir(KS225)) == 4


def test_each_distinct_feature_still_counts() -> None:
    assert _dimensioned_but_unmodelled(_ir(KS225[2:])) == 3


def test_a_pitch_counts_only_the_hole_that_is_missing() -> None:
    """`h1,h9` with h1 modelled is evidence of ONE feature that was not placed."""
    holes = [{"kind": "hole", "id": "h1", "center": [10.0, 10.0], "diameter": 6.0}]
    dims = [{"type": "linear", "id": "p", "value": 50.0, "target": "h1,h9"}]
    assert _dimensioned_but_unmodelled(_ir(dims, holes)) == 1


def test_a_pitch_between_two_modelled_holes_counts_nothing() -> None:
    """The behaviour that already worked: both ends exist, only the joined string does
    not, and counting that as a missing feature is the older mistake this file guards."""
    holes = [{"kind": "hole", "id": f"h{i}", "center": [10.0 * i, 10.0], "diameter": 6.0}
             for i in (1, 2)]
    dims = [{"type": "linear", "id": "p", "value": 50.0, "target": "h1,h2"}]
    assert _dimensioned_but_unmodelled(_ir(dims, holes)) == 0


def test_a_target_naming_the_sheet_is_not_a_feature() -> None:
    """Unchanged: a drawing states thickness against `t` / `*.t`, and nothing carries
    that id."""
    dims = [{"type": "linear", "id": "t", "value": 20.0, "target": "plate.t"},
            {"type": "linear", "id": "w", "value": 270.0, "target": "plate.w"}]
    assert _dimensioned_but_unmodelled(_ir(dims)) == 0


def test_no_dimensions_is_zero() -> None:
    assert _dimensioned_but_unmodelled(_ir([])) == 0
