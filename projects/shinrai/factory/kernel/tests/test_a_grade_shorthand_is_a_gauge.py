"""`SS16` is a 16 mm sheet, whichever lane delivered it.

MEASURED 2026-09-11 on 074-NAM. The sheet's title says `SS16 t ＝2枚` -- SS steel, 16 mm,
two sheets. The raw OCR lane delivered it as `SS16 + =2枚` (the t read as a plus) and the
document lane as `| **Material** | SS16 (Steel) |`, and every thickness reader lost the
16 in both: the `Nt` readers want a t, and the material-gauge reader wants a three-digit
grade before the number. So the vision model's 5 -- the elongation dimension of a slot
on the right edge -- stood as the thickness of a 16 mm strip.

The rule is about grade numbers, not about this sheet: JIS grades are three or four
digits (SS400, SUS304, SPH270, A5052), so a one- or two-digit number glued to a steel
prefix is the gauge. It is accepted only when it IS a stock gauge, and refused when a
letter follows it (a `2B` finish) or a count unit does (`2枚` is two sheets).
"""
from __future__ import annotations

import pytest

from factory_kernel.merge import harvest_sheet_thickness


def test_the_raw_lane_with_the_t_read_as_a_plus() -> None:
    assert harvest_sheet_thickness("SS16 + =2枚") == 16.0


def test_the_document_lane_with_the_t_dropped() -> None:
    assert harvest_sheet_thickness("| **Material** | SS16 (Steel) |") == 16.0


def test_the_grade_beats_a_stray_number_elsewhere_on_the_page() -> None:
    text = "SS16 + =2枚\nつ 10 143 143 10 3-M12\n3 サ 306 3-の 12長穴 L\n5\n"
    assert harvest_sheet_thickness(text) == 16.0


@pytest.mark.parametrize("text", [
    "SS400",          # a grade number, not a gauge
    "SUS304 2B",      # a finish
    "SS41",           # an old grade, and not a stock gauge
    "SPCC 2枚",       # two sheets
    "SPCC 3 pcs",     # three pieces
    "CROSS 12",       # not a grade prefix at all
    "SPH270",         # a grade number
])
def test_what_is_not_a_gauge_is_refused(text: str) -> None:
    assert harvest_sheet_thickness(text) is None


def test_a_grade_with_its_gauge_spelt_out_still_reads_the_gauge() -> None:
    assert harvest_sheet_thickness("SS400 3.2t") == 3.2
    assert harvest_sheet_thickness("SPHC 3.2") == 3.2


def test_mm_is_a_unit_and_not_a_finish() -> None:
    assert harvest_sheet_thickness("SS 2.0mm") == 2.0
