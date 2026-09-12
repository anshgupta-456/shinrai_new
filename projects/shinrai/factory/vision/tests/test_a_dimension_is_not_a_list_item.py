"""A numbered list item has WORDS after its numeral. A dimension does not.

MEASURED 2026-09-13 on 590-260625-9253-MH, a one-part plate. The doc lane's markdown
for it matched the multi-part rule three times -- `50.0`, `40.  -`, `40.  -` -- a
dimension at the start of a line and two rulers in an ASCII table -- so the sheet was
classed `multi_part_sheet`, Pipeline A returned no plate, and a degraded vision read
shipped a 50 x 50 x 12 block with no features. The 4,000-character copy a job stores held
only one of the three, which is why the classifier looked right on the record and was
not.

Two guards. The separator may not be a decimal point: `50.0` is not item fifty. And
what follows must carry a letter, a digit or a CJK character: `40.  ----` is a ruler,
not a part. Genuine part lists -- `1. ブラケット 2個`, `2) Base plate` -- still read.
"""
from __future__ import annotations

import pytest

from engineering_parser.part_family import PartFamily, _MULTI, classify_part_family

PLATE = (
    "# TEL HOT材5t\n\n**Dimensions (mm):**\n"
    "*   **Overall Width:** 60.0\n*   **Overall Height:** 90.0\n"
    "\n```text\n      60.0\n      |\n40.  ----------\n      |\n40.  ----------\n```\n"
    "50.0\n30.0\n"
)


def test_dimensions_and_rulers_are_not_list_items() -> None:
    assert [m.group(0).strip() for m in _MULTI.finditer(PLATE)] == []
    assert classify_part_family(PLATE) is PartFamily.PLATE


@pytest.mark.parametrize("text", [
    "1. ブラケット 2個\n2. ベースプレート 1個\n",
    "1) Base plate 60x90 t3\n2) Cover plate 60x90 t3\n",
    "1、部品A\n2、部品B\n",
])
def test_a_real_part_list_still_reads(text: str) -> None:
    assert len(_MULTI.findall(text)) >= 2
    assert classify_part_family(text) is PartFamily.MULTI_PART_SHEET


def test_circled_numerals_are_untouched() -> None:
    assert classify_part_family("① 60x90 t3\n② 40x40 t3\n") is PartFamily.MULTI_PART_SHEET


def test_a_decimal_after_the_separator_is_a_number() -> None:
    assert _MULTI.findall("12.5 mm\n7.0\n") == []
    assert len(_MULTI.findall("12. Bracket\n7. Cover\n")) == 2
