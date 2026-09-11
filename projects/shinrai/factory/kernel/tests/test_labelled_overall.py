"""When the sheet SAYS which dimension is the overall, believe it.

MEASURED 2026-09-11 on `407-260624-1798-HX-CAD-407`, a flat 1394 x 654 x 4t SUS304 blank.
Three readers, three different outlines, none of them right:

    raw ingest OCR   -> 3781 x 1394   (3781 is the DRAWING NUMBER, taken as a width)
    positioned band  -> 740  x 654    (740 is the lower-left SECTION, not the outline)
    truth            -> 1394 x 654

and all the while the doc lane had written, in words:

    **Total Width:**  1394 mm
    **Total Height:** 654 mm

Nothing in the product looked for that. Every other path infers the outline — from
adjacency (`740        654` happen to sit next to each other), from position, or from
magnitude — and each of those inferences has put a wrong number on a real part.

This is the same principle the callout rules already state: "A φ10 or a t=6 SAYS what it
dimensions. A 57×40 does not." A labelled overall says it too.
"""
from __future__ import annotations

import pytest

from factory_kernel.ir_from_constraints import labelled_overall

# The verbatim shape of the doc lane's output for that drawing.
REAL_MARKDOWN = (
    "# 1394 x 654 mm Sheet Metal Part (L-Shape)\n"
    "| **Material** | SUS304, 2B, 4t |\n"
    "**Overall Dimensions:**\n"
    "*   **Total Width:** 1394 mm\n"
    "*   **Total Height:** 654 mm\n"
    "**Sectional Dimensions:**\n"
    "*   **Top Section Height:** 394 mm\n"
    "*   **Bottom Section Height:** 260 mm\n"
    "*   **Left Section Width:** 740 mm\n"
)


def test_the_drawing_that_prompted_this() -> None:
    assert labelled_overall(REAL_MARKDOWN) == (1394.0, 654.0)


def test_the_section_dimensions_do_not_win() -> None:
    """740 is labelled too — as a SECTION. Only the overall counts."""
    w, h = labelled_overall(REAL_MARKDOWN)
    assert w != 740.0 and h != 394.0


@pytest.mark.parametrize("text,want", [
    ("Overall Width 500 mm\nOverall Height 320 mm", (500.0, 320.0)),
    ("Total Length: 1200 mm | Total Height: 400 mm", (1200.0, 400.0)),
    ("全幅 880\n全高 455", (880.0, 455.0)),
])
def test_the_forms_a_sheet_actually_uses(text: str, want: tuple) -> None:
    assert labelled_overall(text) == want


# --- the refusals ------------------------------------------------------------------

def test_one_labelled_side_is_not_an_outline() -> None:
    """A labelled width beside a guessed height is a mixed-evidence outline, and the
    guessed half is precisely the half that has been wrong."""
    assert labelled_overall("Total Width: 1394 mm\nsome other text 654") is None


def test_no_labels_means_no_opinion() -> None:
    """The existing readers must keep the drawings they already get right."""
    assert labelled_overall("1394 740 654 394 260") is None
    assert labelled_overall("") is None


def test_an_absurd_overall_is_refused() -> None:
    assert labelled_overall("Total Width: 0.4 mm\nTotal Height: 3 mm") is None
    assert labelled_overall("Total Width: 99999 mm\nTotal Height: 88888 mm") is None


# --- it has to be consulted BEFORE the inferring readers ----------------------------

def test_the_label_is_consulted_before_the_x_pair_and_the_guess() -> None:
    import io
    from pathlib import Path

    lines = io.open(
        Path(__file__).resolve().parents[1] / "factory_kernel" / "ir_from_constraints.py",
        encoding="utf-8",
    ).read().splitlines()

    def line_of(needle: str, after: int) -> int:
        for i in range(after, len(lines)):
            if needle in lines[i]:
                return i
        raise AssertionError(f"not found after line {after}: {needle}")

    start = line_of("def _plate_dims(", 0)
    lab = line_of("labelled = labelled_overall(ocr_text", start)
    xpair = line_of("found = _wxh_callout_span(ocr_text)", start)
    guess = line_of('w_source = h_source = "extent_guess"', start)
    assert start < lab < xpair < guess, (start, lab, xpair, guess)


# --- the same fact, two layouts -----------------------------------------------------

def test_the_markdown_table_layout_the_doc_lane_also_uses() -> None:
    """MEASURED 2026-09-11 across nine runs of ONE drawing. The doc lane alternates
    between a bullet list and a markdown table for the same fact:

        **Total Width:** 1394 mm        ->  ':** '   = 4 characters
        | **Total Width** | 1394 mm |   ->  '** | '  = 5 characters

    A 4-character window fits the first and misses the second by ONE. The bullet runs
    resolved 1394; the table runs fell through to the largest-linears guess and returned
    740 — a SECTION width, 47 % short — which is a wrong outline that looks entirely
    plausible. That single character was the whole difference.
    """
    assert labelled_overall(
        "| **Total Width** | 1394 mm |\n| **Total Height** | 654 mm |"
    ) == (1394.0, 654.0)


def test_both_layouts_agree() -> None:
    bullet = labelled_overall("**Total Width:** 1394 mm\n**Total Height:** 654 mm")
    table = labelled_overall("| **Total Width** | 1394 mm |\n| **Total Height** | 654 mm |")
    assert bullet == table == (1394.0, 654.0)


def test_the_wider_window_does_not_reach_an_unrelated_number() -> None:
    """Ten characters is a table cell, not a sentence. A label whose value is a whole
    clause away is not that label's value."""
    assert labelled_overall(
        "Total Width of the finished assembly is quoted at 1394 mm\n"
        "Total Height of the finished assembly is quoted at 654 mm"
    ) is None
