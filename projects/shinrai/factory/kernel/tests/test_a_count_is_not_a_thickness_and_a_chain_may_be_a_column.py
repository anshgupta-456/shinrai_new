"""Two readings the 074-NAM strip needed (2026-09-11).

`SS16 t ＝2枚` is "SS400, 16 mm thick, two sheets". The `t =` reader took the 2, so a
16 mm strip was modelled 2 mm thick, because only the `×N 枚` spelling of a quantity was
stripped before the readers ran. The unit marks the count; the sign before it does not.

Its down chain -- 16 | 24 | 10 = 50 -- reached the reader as a table, one row per
segment, and a reader that only walks ACROSS a line saw nothing. A column of bare
numbers is a chain written down the page.
"""
from __future__ import annotations

from factory_kernel.dimension_chain import stations_from_text
from factory_kernel.merge import harvest_sheet_thickness, parse_ocr_dimensions

# ── (a) count units ────────────────────────────────────────────────────────────────

def test_two_sheets_is_not_two_millimetres() -> None:
    assert harvest_sheet_thickness("SS16 t ＝2枚") == 16.0


def test_the_quantity_row_alone_yields_no_thickness() -> None:
    assert harvest_sheet_thickness("| **Quantity** | t = 2枚 (2 pieces) |") is None


def test_every_count_unit_spelling_is_a_count() -> None:
    for text in ("t=2枚", "= 3個", ": 4 pcs", "5 pieces", "×20 枚", "2 sets"):
        assert not {d.value for d in parse_ocr_dimensions(text)} & {2.0, 3.0, 4.0, 5.0, 20.0}, text


def test_a_real_gauge_still_reads() -> None:
    assert harvest_sheet_thickness("SS16t") == 16.0
    assert harvest_sheet_thickness("板厚 t=6.0") == 6.0
    assert harvest_sheet_thickness("SUS304 3.2t") == 3.2


def test_a_plate_dimension_is_not_eaten_by_the_count_rule() -> None:
    """`306 x 50` carries no count unit and must survive untouched."""
    assert {d.value for d in parse_ocr_dimensions("306 x 50 t=16")} >= {306.0, 50.0}


# ── (b) column chains ──────────────────────────────────────────────────────────────

TABLE = (
    "| **L1** | 10 | Distance from left edge to first hole center |\n"
    "| **L2** | 143 | Distance between first and second hole centers |\n"
    "| **L3** | 143 | Distance between second and third hole centers |\n"
    "| **L4** | 10 | Distance from third hole center to right edge |\n"
    "| **W1** | 16 | Distance from bottom edge to lower hole center |\n"
    "| **W2** | 24 | Distance between lower and upper hole centers |\n"
    "| **W3** | 10 | Distance from upper hole center to top edge |\n"
)


def test_a_chain_tabulated_one_row_per_segment_is_read() -> None:
    assert stations_from_text(TABLE, 50.0) == [16.0, 40.0]


def test_the_across_chain_in_the_same_table_is_read_too() -> None:
    assert stations_from_text(TABLE, 306.0) == [10.0, 153.0, 296.0]


def test_a_column_that_does_not_sum_is_not_a_chain() -> None:
    assert stations_from_text("| a | 16 |\n| b | 24 |\n| c | 11 |\n", 50.0) == []


def test_a_row_with_two_numbers_breaks_the_column() -> None:
    """A row carrying two bare numbers is not a segment of a vertical chain."""
    assert stations_from_text("| a | 16 |\n| b | 24 30 |\n| c | 10 |\n", 50.0) == []


def test_a_column_and_a_line_agree_and_do_not_double_count() -> None:
    both = TABLE + "10        143        143        10\n"
    assert stations_from_text(both, 306.0) == [10.0, 153.0, 296.0]
