"""A document reader that repeats itself has stopped reading the drawing.

MEASURED 2026-09-12 on 7098-TN, a plate with a diagonal corner, uploaded from the UI. Its
doc lane fell into a loop: a `Top Section / Bottom Section` block emitted five times over
and an ASCII table frame thirty-three times, 47 % of its substantive lines duplicates.

What came out still read like a document, so everything downstream treated it as one. The
reader built a two-section STAIRCASE outline the drawing does not contain — eight
rectilinear segments for a plate whose distinguishing feature is a diagonal — and hole
coordinates that contradicted the holes it had itself placed. The job was refused, but on
the strength of the geometry disagreeing rather than of the reading being junk, so the
operator was told to "edit hole centres" on a part whose entire outline was fiction.

The threshold is not a tuning knob. Measured across the corpus on the same day, every
drawing that reads normally scores 0.0 to 0.125 — and the 0.125 is a multi-part sheet
that genuinely repeats its part table — while the looping one scores 0.468.

Table rules and borders are excluded because they repeat by design; on this very sheet a
frame line appeared thirty-three times, and counting those would make every bordered
table look degenerate.
"""
from __future__ import annotations

import pytest

from factory_kernel.document_context import (
    DOC_LOOP_MIN_LINES,
    DOC_LOOP_RATIO,
    doc_text_looped,
)

LOOP_BLOCK = (
    "*   **Top Section Width:** 220 mm\n"
    "*   **Bottom Section Width:** 100 mm\n"
    "*   **Top Section Height:** 130 mm\n"
    "*   **Bottom Section Height:** 80 mm\n"
)


def _unique(n: int) -> str:
    return "\n".join(f"*   **Dimension {i} of the plate:** {i * 7} mm" for i in range(n))


def test_a_looped_document_is_caught() -> None:
    looped, ratio = doc_text_looped(LOOP_BLOCK * 8)
    assert looped is True and ratio > DOC_LOOP_RATIO


def test_a_document_that_reads_normally_is_not() -> None:
    looped, ratio = doc_text_looped(_unique(30))
    assert looped is False and ratio == 0.0


def test_the_margin_the_corpus_measured() -> None:
    """0.125 is the worst a real drawing scored; the looping one scored 0.468. The
    threshold must sit between them with room on both sides."""
    assert 0.125 < DOC_LOOP_RATIO < 0.468


def test_mild_duplication_is_not_a_loop() -> None:
    """A sheet repeating a line or two is ordinary; it is not a generation loop."""
    looped, ratio = doc_text_looped(_unique(30) + "\n" + "*   **A repeated line:** 5 mm\n" * 6)
    assert looped is False, ratio


def test_table_rules_repeat_by_design() -> None:
    """The looping sheet's frame line appeared 33 times. Counting borders would
    condemn every bordered table."""
    text = "\n".join(["+" + "-" * 24 + "+"] * 33 + ["|" + " " * 24 + "|"] * 33)
    assert doc_text_looped(text + "\n" + _unique(25))[0] is False


def test_a_short_document_cannot_be_judged() -> None:
    """A title block can repeat a line innocently; below the floor the ratio is noise."""
    assert doc_text_looped("*   **A line with content here:** 5 mm\n" * 4) == (False, 0.0)
    assert DOC_LOOP_MIN_LINES >= 20


@pytest.mark.parametrize("text", ["", None, "   \n\n  \n"])
def test_nothing_to_read_is_not_a_loop(text) -> None:
    assert doc_text_looped(text) == (False, 0.0)
