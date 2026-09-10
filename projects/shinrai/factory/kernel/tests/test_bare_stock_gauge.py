"""A bare `3.2t` is a gauge when 3.2 is a thickness a mill actually rolls.

MEASURED 2026-09-09, normaldrawing_1 on the Phase-0 box. The sheet states 材料:3.2t and OCR
returned the gauge line as `3.2t` alone -- no line in the entire read contains 材質, 材料,
板厚 or 厚. `_RE_BARE_GAUGE_T` requires one of those within 40 characters, so nothing
matched and no thickness was read at all. A PROPOSED 11.0 then snapped to the nearest stock
10.0 and shipped labelled `thickness_source=sheet_gauge`: a number the drawing never
contained, wearing the label of one that had been read. The gate scored it 10.0 against a
truth of 3.2, 212 % off.

The proximity guard is right whenever the title block survives -- a bare number before a
`t` is otherwise a year or an outline dim. So the fix keeps the guard's INTENT and changes
its evidence: drop the requirement for a nearby word, and require instead that the value be
stock. It is the fact `stock_gauge` is built on, used as evidence rather than as a
correction, and it refuses exactly what proximity was protecting against.
"""
from __future__ import annotations

import pytest

from factory_kernel.merge import harvest_sheet_thickness
from factory_kernel.stock_gauge import STANDARD_GAUGES, is_stock


def test_the_measured_case() -> None:
    """`3.2t` alone, which is what OCR returned for normaldrawing_1."""
    assert harvest_sheet_thickness("3.2t") == 3.2


@pytest.mark.parametrize("text,want", [
    ("3.2t", 3.2),
    ("1.6t", 1.6),
    ("3.2T", 3.2),          # capital T
    ("\uff13\uff0e\uff12\uff54", 3.2),  # full-width: folded, or the trailing digit alone reads as a stock 2.0
])
def test_bare_gauge_forms(text: str, want: float | None) -> None:
    assert harvest_sheet_thickness(text) == want


@pytest.mark.parametrize("text", ["2026t", "1150t", "340t", "660t"])
def test_what_the_proximity_guard_was_protecting_against_is_still_refused(text: str) -> None:
    """Years and outline dims. 340 is the hopper that shipped as a 340 mm cube.

    None of these is a thickness a mill rolls, which is the whole reason the stock table
    can stand in for the material word.
    """
    assert harvest_sheet_thickness(text) is None


def test_a_stated_non_stock_thickness_is_not_invented() -> None:
    """A drawing that says 3.5 means 3.5, and this path must not answer for it.

    Accepting it here would be guessing a gauge from a number that is not one; the job is
    supposed to reach `stock_gauge` and raise a clarify instead.
    """
    assert harvest_sheet_thickness("3.5t") is None
    assert is_stock(3.5) is False


def test_the_already_working_forms_still_work() -> None:
    """The fix is additive — it is a last resort, reached only when these all miss."""
    for text in ("SPHC 3.2t", "t=3.2", "\u677f\u539a 3.2", "\u6750\u6599:3.2t"):
        assert harvest_sheet_thickness(text) == 3.2


def test_every_stock_gauge_is_readable_bare() -> None:
    """Whatever the mill rolls, a bare callout of it must read."""
    for g in STANDARD_GAUGES:
        text = f"{g:g}t"
        assert harvest_sheet_thickness(text) == g, text


def test_the_thinner_gauge_wins_on_a_multi_gauge_sheet() -> None:
    """normaldrawing_2 carries t1.6 and t3.2 parts; min matches the reads above."""
    assert harvest_sheet_thickness("1.6t and 3.2t") == 1.6


def test_a_misread_glyph_in_the_middle_of_kana_is_not_a_gauge() -> None:
    """MEASURED 2026-09-10 on 3d_3_2: `ヨーł6` in title-block noise read as a 6mm sheet.

    `ł`, `Ⅰ` and `†` are OCR misreads of a handwritten `t`, so they are held to a stricter
    rule than a real `t`: they must START a token. A false gauge is worse than none — it
    satisfies every "did we read a thickness" check and blocks the lanes that exist to
    fill that hole, which is exactly what it did to the size-note re-read on the one sheet
    that needed it.
    """
    assert harvest_sheet_thickness("\u30e8\u30fc\u01426") is None
    # a real misread, standing on its own, still reads
    assert harvest_sheet_thickness(" \u01426") == 6.0


def test_the_ordinary_thickness_forms_are_untouched() -> None:
    for text, want in (("t=3.2", 3.2), ("t3.2", 3.2), ("\u677f\u539a 3.2", 3.2),
                       ("\u539a=6", 6.0), ("3.2t", 3.2), ("SPHC 3.2t", 3.2)):
        assert harvest_sheet_thickness(text) == want, text
