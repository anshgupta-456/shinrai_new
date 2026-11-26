"""A `t` glued to the end of a number is that number's thickness suffix, not a prefix for the next number.

MEASURED 2026-11-26 on KS-452 page 1: the chain `74 80 80 74` came back from the OCR as `n4 80 8t 14`, and `t 14` was
harvested as a 14 mm gauge on a sheet that says t3.2.
"""
from __future__ import annotations

import pytest

from factory_kernel.merge import harvest_sheet_thickness, parse_ocr_dimensions


def _thicknesses(text: str) -> list[float]:
    return [d.value for d in parse_ocr_dimensions(text) if d.kind == "thickness"]


def test_the_garbled_chain_states_no_14_mm_gauge() -> None:
    assert 14.0 not in _thicknesses("n4 80 8t 14")


def test_a_number_in_a_row_of_numbers_is_not_a_bare_gauge() -> None:
    """`8t` is a garbled `80` of the chain, not an 8 mm stock gauge: the harvest finds nothing on that line."""
    assert harvest_sheet_thickness("n4 80 8t 14") is None
    assert harvest_sheet_thickness("n4 80 8t 14\n80 0 D 258\n74 D O 25\n25 258 25 X") is None


def test_the_same_chain_listed_one_number_per_line_is_not_a_gauge_either() -> None:
    """The OCR ALSO lists KS-452's chain a number per line; `8t` stood alone on its line between them."""
    assert harvest_sheet_thickness("ＬＳ：5 NHL 9ｚоｚ\nn4 80\n8t\n14\n25\n0\n258") is None


@pytest.mark.parametrize("text, value", [("3.2t", 3.2), ("  3.2t  ", 3.2), ("3.2t\n74 80 80 74", 3.2),
                                         ("1.6t 2026", 1.6), ("12\n3.2t\nmaterial", 3.2), ("note\n2.3t\n40", 2.3)])
def test_a_gauge_written_alone_is_still_harvested(text: str, value: float) -> None:
    assert harvest_sheet_thickness(text) == value


@pytest.mark.parametrize("text, value", [
    ("t3.2", 3.2), ("t 3.2", 3.2), ("t=3.2", 3.2), ("SS400 t3.2", 3.2), ("SS400t3.2", 3.2),
    ("120 x 80 t=10", 10.0), ("(t2.3)", 2.3), ("板厚 4.5", 4.5),
])
def test_a_real_gauge_is_still_read(text: str, value: float) -> None:
    assert value in _thicknesses(text)
