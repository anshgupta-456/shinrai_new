"""A perimeter pattern the sheet describes AND dimensions can be placed.

MEASURED 2026-09-14 on 452-260702-100-KS-452 page 1, second plate. `detect_circles`
returns raw_count 0 on that fax -- no circle candidates at all -- so nothing in the ink
locates these holes. What the sheet does carry, through the doc lane, is a complete
statement of them:

    **Width:**  258 mm (center) + 25 mm (left) + 25 mm (right) = **308 mm**
    **Corner-to-Corner Spacing:** 74 mm (top/bottom) and 74 mm (left/right)
    **Arrangement:** 12 holes arranged in a rectangular perimeter pattern.
    **Hole Positioning:** Top row: 3 / Bottom row: 3 / Left column: 3 / Right column: 3
      *Note: Corners are not occupied by holes; spacing is measured between hole centers.*
    **Top Edge:** 74 | 80 | 80 | 74
    **Bottom Edge:** 25 | 258 | 25

Two chains, each summing to the 308 mm side, and between them they locate every hole:

    74 | 80 | 80 | 74  ->  74, 154, 234      (where holes sit ALONG an edge)
    25 | 258 | 25      ->  25, 283           (the two lines the rows sit ON)

Twelve distinct centres, none of them on a corner. That is the chain law this repo
already trusts at `chain_sum` rank 5 -- the numbers are the drawing's own, not an
inference about them.

THE COUNT IS THE GUARD. If the chains cannot produce exactly the number of holes the
description states, nothing is placed at all. A pattern that half-resolves is the case
that puts cuts where nobody drew them, and the operator is better served by the
`feature_count_underfit` they already get than by eight holes presented as twelve.
"""
from __future__ import annotations

import pytest

from factory_kernel.perimeter_holes import (
    parse_perimeter_pattern,
    perimeter_hole_centers,
    read_chains,
)

KS452_PLATE_B = """
### Overall Envelope
- **Width:** 258 mm (center) + 25 mm (left) + 25 mm (right) = **308 mm**
- **Height:** 258 mm (center) + 25 mm (top) + 25 mm (bottom) = **308 mm**
- **Corner-to-Corner Spacing:** 74 mm (top/bottom) and 74 mm (left/right)

### Hole Pattern
- **Arrangement:** 12 holes arranged in a rectangular perimeter pattern.
- **Hole Spacing (Top/Bottom):** 80 mm between adjacent holes.
- **Hole Positioning:**
  - Top row: 3 holes
  - Bottom row: 3 holes
  - Left column: 3 holes
  - Right column: 3 holes
  - *Note: Corners are not occupied by holes; spacing is measured between hole centers.*

### Dimension Callouts
- **Top Edge:** 74 | 80 | 80 | 74
- **Bottom Edge:** 25 | 258 | 25
"""


# ---------------------------------------------------------------- the chain reader

def test_a_chain_that_balances_locates_its_stations() -> None:
    assert [74.0, 154.0, 234.0] in read_chains("74 | 80 | 80 | 74", 308.0)


def test_a_two_station_chain_is_read_too() -> None:
    assert [25.0, 283.0] in read_chains("25 | 258 | 25", 308.0)


def test_a_chain_that_does_not_balance_is_not_a_chain() -> None:
    """A run of numbers that does not add up to the side is not a statement about it."""
    assert read_chains("74 | 80 | 80 | 50", 308.0) == []


def test_a_plus_joined_chain_reads() -> None:
    assert [25.0, 283.0] in read_chains("258 mm (center) + 25 mm + 25 mm", 308.0) or \
           [25.0, 283.0] in read_chains("25 + 258 + 25", 308.0)


def test_two_terms_are_not_a_chain() -> None:
    """`154 | 154` balances and says nothing about where anything sits."""
    assert read_chains("154 | 154", 308.0) == []


def test_a_chain_needs_a_positive_span() -> None:
    assert read_chains("74 | 80 | 80 | 74", 0.0) == []
    assert read_chains("", 308.0) == []


# ---------------------------------------------------------------- the description

def test_the_pattern_is_read() -> None:
    pattern = parse_perimeter_pattern(KS452_PLATE_B)
    assert pattern is not None
    assert pattern.count == 12, pattern
    assert pattern.per_side == {"top": 3, "bottom": 3, "left": 3, "right": 3}, pattern
    assert pattern.corners_occupied is False, pattern


def test_prose_without_a_perimeter_is_not_a_perimeter() -> None:
    assert parse_perimeter_pattern("12 holes in a row, 80 mm apart") is None
    assert parse_perimeter_pattern("") is None


def test_a_perimeter_without_side_counts_is_not_placeable() -> None:
    """"12 holes around the edge" says how many and nothing about where."""
    assert parse_perimeter_pattern(
        "**Arrangement:** 12 holes arranged in a rectangular perimeter pattern.") is None


# ---------------------------------------------------------------- the placement

def test_twelve_holes_land_where_the_sheet_says() -> None:
    pattern = parse_perimeter_pattern(KS452_PLATE_B)
    centers = perimeter_hole_centers(308.0, 308.0, KS452_PLATE_B, pattern)
    assert centers is not None, "the chains locate every hole"
    assert len(centers) == 12, centers
    got = {(round(x, 1), round(y, 1)) for x, y in centers}
    want = set()
    for x in (74.0, 154.0, 234.0):
        want.add((x, 25.0)); want.add((x, 283.0))
    for y in (74.0, 154.0, 234.0):
        want.add((25.0, y)); want.add((283.0, y))
    assert got == want, sorted(got ^ want)


def test_no_hole_sits_on_a_corner() -> None:
    pattern = parse_perimeter_pattern(KS452_PLATE_B)
    centers = perimeter_hole_centers(308.0, 308.0, KS452_PLATE_B, pattern)
    corners = {(25.0, 25.0), (25.0, 283.0), (283.0, 25.0), (283.0, 283.0)}
    assert not ({(round(x, 1), round(y, 1)) for x, y in centers} & corners), centers


def test_every_hole_is_inside_the_plate() -> None:
    pattern = parse_perimeter_pattern(KS452_PLATE_B)
    for x, y in perimeter_hole_centers(308.0, 308.0, KS452_PLATE_B, pattern):
        assert 0.0 < x < 308.0 and 0.0 < y < 308.0, (x, y)


def test_the_count_is_the_guard() -> None:
    """THE central refusal. Strip the chain that locates the rows and the pattern can
    no longer be resolved -- so nothing is placed, rather than a partial ring."""
    without_rows = KS452_PLATE_B.replace("- **Bottom Edge:** 25 | 258 | 25", "")
    without_rows = without_rows.replace(
        "- **Width:** 258 mm (center) + 25 mm (left) + 25 mm (right) = **308 mm**", "")
    without_rows = without_rows.replace(
        "- **Height:** 258 mm (center) + 25 mm (top) + 25 mm (bottom) = **308 mm**", "")
    pattern = parse_perimeter_pattern(without_rows)
    assert perimeter_hole_centers(308.0, 308.0, without_rows, pattern) is None


def test_a_mismatched_count_places_nothing() -> None:
    """The description says twelve; if the chains would yield a different number, the
    two disagree and neither is trusted."""
    lying = KS452_PLATE_B.replace(
        "**Arrangement:** 12 holes", "**Arrangement:** 16 holes")
    pattern = parse_perimeter_pattern(lying)
    assert perimeter_hole_centers(308.0, 308.0, lying, pattern) is None


def test_no_pattern_places_nothing() -> None:
    assert perimeter_hole_centers(308.0, 308.0, KS452_PLATE_B, None) is None


def test_a_plate_with_no_size_places_nothing() -> None:
    pattern = parse_perimeter_pattern(KS452_PLATE_B)
    assert perimeter_hole_centers(0.0, 308.0, KS452_PLATE_B, pattern) is None
    assert perimeter_hole_centers(308.0, 0.0, KS452_PLATE_B, pattern) is None


# ---------------------------------------------------------------- the repair operator

def _plate_ir(features=None):
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 308.0, "height": 308.0}],
        "features": list(features or []),
        "dimensions": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
        "metadata": {},
    }


BORE_TEXT = KS452_PLATE_B + "\n*   **Hole:** 13 \u03c6 (13mm diameter)\n"


def test_the_repair_places_the_described_pattern() -> None:
    from factory_kernel.cad_j_repair import _repair_perimeter_holes

    out = _repair_perimeter_holes(_plate_ir(), BORE_TEXT)
    assert out is not None, "a fully stated perimeter must resolve"
    holes = [f for f in out["features"] if f.get("kind") == "hole"]
    assert len(holes) == 12, holes


def test_the_placed_holes_take_the_stated_bore() -> None:
    from factory_kernel.cad_j_repair import _repair_perimeter_holes

    out = _repair_perimeter_holes(_plate_ir(), BORE_TEXT)
    assert {f["diameter"] for f in out["features"]} == {13.0}, out["features"]


def test_the_holes_say_where_they_came_from() -> None:
    """Chain-located, not laid out -- `margin_pitch_chain`, which is deliberately not
    one of the 'this pipeline chose the place' sources."""
    from factory_kernel.cad_j_repair import _repair_perimeter_holes

    out = _repair_perimeter_holes(_plate_ir(), BORE_TEXT)
    assert {f["position_source"] for f in out["features"]} == {"margin_pitch_chain"}


def test_the_repair_declares_what_it_added() -> None:
    """`repair_verifies_better` accepts a repair that announces its own change."""
    from factory_kernel.cad_j_repair import _repair_perimeter_holes

    out = _repair_perimeter_holes(_plate_ir(), BORE_TEXT)
    codes = {c.get("code") for c in (out.get("clarify") or []) if isinstance(c, dict)}
    assert "holes_placed_from_description" in codes, out.get("clarify")


def test_a_plate_that_already_has_its_holes_is_left_alone() -> None:
    from factory_kernel.cad_j_repair import _repair_perimeter_holes

    twelve = [{"kind": "hole", "id": f"h{i}", "center": [20.0 * (i + 1), 30.0],
               "diameter": 13.0} for i in range(12)]
    assert _repair_perimeter_holes(_plate_ir(twelve), BORE_TEXT) is None


def test_no_bore_places_nothing() -> None:
    """A hole with no diameter is not a hole."""
    from factory_kernel.cad_j_repair import _repair_perimeter_holes

    assert _repair_perimeter_holes(_plate_ir(), KS452_PLATE_B) is None


def test_a_sheet_without_a_perimeter_is_untouched() -> None:
    from factory_kernel.cad_j_repair import _repair_perimeter_holes

    assert _repair_perimeter_holes(_plate_ir(), "4-\u00d813 on a 308 plate") is None


def test_it_runs_before_the_row_layout() -> None:
    """`hole_count` satisfies the same code by laying holes out in a ROW. Chain-located
    positions are better evidence, so they must be offered first."""
    from factory_kernel.cad_j_repair import _REPAIR_OPERATORS

    names = [n for n, _ in _REPAIR_OPERATORS]
    assert "perimeter_holes" in names, names
    assert names.index("perimeter_holes") < names.index("hole_count"), names


def test_the_bore_may_come_from_the_document() -> None:
    """MEASURED 2026-09-14: KS-452 page 1 draws both plates and never gives a hole size
    ("Hole Diameter: Not specified"); `13 φ` is written on page 2. A part read from its
    own page has every number that PLACES its holes and none that SIZES them."""
    from factory_kernel.cad_j_repair import _repair_perimeter_holes

    ir = _plate_ir()
    ir["metadata"]["document_ocr_text"] = "*   **Hole:** 13 \u03c6 (13mm diameter)"
    out = _repair_perimeter_holes(ir, KS452_PLATE_B)
    assert out is not None, "the document states the bore the page does not"
    assert {f["diameter"] for f in out["features"]} == {13.0}


def test_the_page_bore_outranks_the_document() -> None:
    """A page that states its OWN hole size means it, whatever another page says."""
    from factory_kernel.cad_j_repair import _repair_perimeter_holes

    ir = _plate_ir()
    ir["metadata"]["document_ocr_text"] = "*   **Hole:** 13 \u03c6"
    out = _repair_perimeter_holes(ir, KS452_PLATE_B + "\n穴は9φ\n")
    assert {f["diameter"] for f in out["features"]} == {9.0}, out["features"]


def test_only_the_bore_comes_from_the_document() -> None:
    """The chains that LOCATE holes stay page-local: another page's dimensions
    balancing against this plate's side would put holes where that page's part has
    them. So a document bore alone, with no perimeter stated on the page, places
    nothing."""
    from factory_kernel.cad_j_repair import _repair_perimeter_holes

    ir = _plate_ir()
    ir["metadata"]["document_ocr_text"] = KS452_PLATE_B + "\n**Hole:** 13 \u03c6"
    assert _repair_perimeter_holes(ir, "a plate, 308 x 308") is None
