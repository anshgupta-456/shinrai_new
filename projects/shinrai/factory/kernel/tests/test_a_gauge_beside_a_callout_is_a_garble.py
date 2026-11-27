"""A bare `Nt` that runs straight into a feature callout is a garble, not the sheet's gauge.

MEASURED 2026-11-26 on normaldrawing_2 ③ (a photographed hand sketch): the leader arrow and the `R5` at a corner came
back from the OCR as `1t p5`; the last-resort stock-gauge scan took the bare `1t` as a 1 mm gauge, and the plate --
noted t3.2 on its own header line -- shipped 1 mm thick, the size-note re-read deferring to "the text". Across every
stored job's text on both boxes, the rule changes two readings, both wrong ones: this sheet's 1 and an old KS-452
text's 14 (the sheet says t3.2).
"""
from __future__ import annotations

from factory_kernel.merge import harvest_sheet_thickness


def test_the_crop_s_own_ocr_gives_no_gauge() -> None:
    text = "3  t321=z. /6\n    20  70    +\n    1t p5     R5-    20\n\n$42     7\n      $79%    x3     29 25"
    assert harvest_sheet_thickness(text) is None


def test_a_gauge_before_any_callout_letter_is_refused() -> None:
    for after in ("R5", "C5", "M8", "φ8", "p5", "R-5"):
        assert harvest_sheet_thickness(f"1t {after}") is None, after


def test_a_gauge_written_alone_or_with_a_size_still_counts() -> None:
    """normaldrawing_1's lone `3.2t` is what this last-resort scan exists for; a size after it is not a callout."""
    assert harvest_sheet_thickness("3.2t") == 3.2
    assert harvest_sheet_thickness("3.2t x1219 x2438") == 3.2
    assert harvest_sheet_thickness("3.2t ミガキ") == 3.2
