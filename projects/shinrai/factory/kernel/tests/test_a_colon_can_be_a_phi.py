"""On a poor scan the ring of a φ prints as a colon.

MEASURED 2026-09-12 on 7098-TN. Its ONLY hole callout reads `3-：24.5` -- three bores at
Ø24.5 -- and because the φ came through as a fullwidth colon, every φ-anchored reader saw
a drawing with no holes at all. The sheet could not corroborate the three rings the file
itself draws, so the holes stayed where a vision model had guessed them: two of the three
outside the part.

Admitted the same way `$` was, and on the same evidence standard. Swept across 439 job
OCR texts in the corpus, `n-[colon]d` matches that one callout and nothing else -- no
second reading, true or false. A colon IS a labelling mark in Japanese, but what stands
before it is a WORD (`材質：SS400`), never a count and a dash. That is why it is safe in
the ANCHORED position and would not be bare.
"""
from __future__ import annotations

import pytest

from factory_kernel.hole_pattern import parse_hole_pattern
from factory_kernel.ocr_alphabet import PHI_OCR_MISREADS

TN = "3-：24.5    338\n        65     220    53\n120    100    118\n"


def test_the_sheets_own_callout_reads() -> None:
    got = parse_hole_pattern(TN)
    assert (got.count, got.diameter) == (3, 24.5)


@pytest.mark.parametrize("text", ["3-：24.5", "3-:24.5", "4－：13", "2x3-：6"])
def test_a_colon_after_a_count_is_a_diameter(text: str) -> None:
    assert parse_hole_pattern(text).diameter is not None, text


@pytest.mark.parametrize("text", ["材質：SS400", "数量：24", "備考：12.5", "：24.5"])
def test_a_label_is_not_a_callout(text: str) -> None:
    """A word before the colon is a label. Only a COUNT and a dash make it a callout."""
    assert parse_hole_pattern(text).diameter is None, text


def test_it_is_anchored_only() -> None:
    """Bare, a colon is punctuation and would invent diameters out of ordinary text."""
    from factory_kernel.ocr_alphabet import PHI_BARE

    assert "：" in PHI_OCR_MISREADS
    assert "：" not in PHI_BARE


def test_the_unambiguous_symbols_still_stand_alone() -> None:
    got = parse_hole_pattern("3-φ24.5")
    assert (got.count, got.diameter) == (3, 24.5)
