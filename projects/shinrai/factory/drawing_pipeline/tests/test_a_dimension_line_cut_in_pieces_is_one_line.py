"""§6.4 — a dimension line interrupted is still one line.

`_runs` returns connected components, so a tick, an arrowhead, a centreline
or the number written across the line cuts it into pieces. `_find` then
tests a PIECE's ends, and an inner end has no extension line because it is a
BREAK, not the end of the dimension.

MEASURED on `easy_drawing_1` page 2, whose 72 mm dimension line is the only
span on the sheet that names an axis: it arrives as 626..771 and 779..1063,
an 8 px gap, and neither piece is found. Reunited it is 464 px at
(611,950)-(1075,950) -- 6.44 px/mm against a plate whose own ink says 6.61.
"""
from __future__ import annotations

import numpy as np
import pytest

from drawing_pipeline.geometry import spans as sp

DPI = 200.0


def _page(gap_px, *, height=400, width=900):
    """A horizontal dimension line cut in two, with extension lines that
    cross it at BOTH true ends -- and at neither inner end."""
    page = np.full((height, width), 255, dtype=np.uint8)
    y = 200
    page[y:y + 2, 150:420] = 0                      # left piece
    page[y:y + 2, 420 + gap_px:750] = 0             # right piece
    page[150:260, 150:152] = 0                      # extension line, left end
    page[150:260, 748:750] = 0                      # extension line, right end
    return page


def _lengths(page):
    return sorted(round(max(abs(b[0] - a[0]), abs(b[1] - a[1])))
                  for a, b in sp.measure(binary=page, dpi=DPI))


#: The line runs 150..749 and `_runs` measures INCLUSIVE ends -- first pixel
#: centre to last -- so the whole line is 599, not 600.
WHOLE = 599


def _found(page, want=WHOLE, tol=2):
    return any(abs(length - want) <= tol for length in _lengths(page))


def test_a_line_cut_in_two_is_found_as_one():
    """Set `JOIN_GAP_MM` to 0 and this goes red: the pieces are measured
    separately and neither has an extension line at its inner end, so the
    page yields no span at all."""
    assert _found(_page(8)), _lengths(_page(8))


def test_an_unbroken_line_is_unchanged():
    assert _found(_page(0)), _lengths(_page(0))


def test_the_gap_is_not_wide_enough_to_join_two_dimensions():
    """TOO LARGE IS WORSE THAN TOO SMALL -- joining unrelated collinear
    lines invents a span, and a wrong length is a wrong NUMBER rather than a
    missing one. MEASURED on the A0 `normaldrawing_1`: at 2.5 mm its
    collinear lines merged across the sheet and the scale fell from 2.19 to
    0.078 px/mm."""
    wide = int(round(3.0 * DPI / 25.4))
    assert not _found(_page(wide)), "a 3 mm break was joined"


def test_the_join_is_stated_in_millimetres():
    """A pixel constant would mean three different things across a corpus
    that holds 1695, 3425 and 7306 px pages."""
    assert 0.5 <= sp.JOIN_GAP_MM <= 2.0


def _span(x0, x1, y):
    return ((float(x0), float(y)), (float(x1), float(y)))


def _vspan(y0, y1, x):
    return ((float(x), float(y0)), (float(x), float(y1)))


def test_two_lines_on_one_axis_bound_nothing():
    """`MIN_THIN_LINES` said "two is the floor because bounding a rectangle
    needs one line per axis" and then counted LINES. MEASURED on
    easy_drawing_1 page 2: the thin pass returns two lines, both horizontal
    100 px extension lines, and two was enough to suppress the full-ink pass
    holding the page's only real dimension line -- so the answer moved with
    `JOIN_GAP_MM` for no better reason than how many junk lines survived."""
    assert sp._bounds_a_rectangle((_span(0, 10, 1), _span(0, 10, 2))) is False
    assert sp._bounds_a_rectangle((_span(0, 10, 1), _vspan(0, 10, 5))) is True
    assert sp._bounds_a_rectangle(()) is False


def test_the_fallback_keeps_what_the_weight_split_found():
    thin = (_span(0, 10, 1),)
    full = (_span(0, 10, 1), _span(0, 20, 9))
    out = sp._added(thin, full)
    assert out[0] == thin[0], "the thin line must keep first claim on a number"
    assert len(out) == 2, "the line both passes found must not be counted twice"


def test_the_report_and_measure_ask_the_same_question():
    """They diverged once already (crossing vs touching) and the record
    followed the pass that did not run. The join is the same trap: a report
    that did not join would count the PIECES and call a found line a
    fallback."""
    page = _page(8)
    rep = sp.report(page, dpi=DPI)
    assert rep["lines"] == len(sp.measure(binary=page, dpi=DPI))
    assert rep["thin_lines"] <= rep["lines"]


def _mixed_weight_page():
    """Two THIN lines on one axis, and the only line that bounds anything on
    the other axis drawn THICK -- so it exists in the full ink and not in the
    thin mask. This is the shape `easy_drawing_1` page 2 has.
    """
    page = np.full((600, 900), 255, dtype=np.uint8)
    for y, x0, x1 in ((100, 150, 450), (250, 500, 800)):     # thin, 2 px
        page[y:y + 2, x0:x1] = 0
        page[y - 40:y + 42, x0:x0 + 2] = 0
        page[y - 40:y + 42, x1 - 2:x1] = 0
    page[400:500, 300:304] = 0                               # thick vertical, 4 px
    page[398:402, 260:350] = 0        # thick crossers, AT the line's ends
    page[496:500, 260:350] = 0
    return page


def test_two_thin_lines_on_one_axis_do_not_suppress_the_full_ink_pass():
    """The floor is about AXES, not a count. With it counting lines, the two
    thin horizontals are "enough" and the vertical -- the only line that
    bounds the other axis -- is never looked for."""
    page = _mixed_weight_page()
    thin_only = sp._bounds_a_rectangle(
        sp._find(
            __import__("cv2").bitwise_and(
                sp._ink(page),
                __import__("cv2").bitwise_not(
                    sp._thick(page, max(2, int(round(sp.THICK_MM * DPI / 25.4)))))),
            min_len=max(8, int(round(sp.MIN_LINE_MM * DPI / 25.4))),
            tol=max(3.0, sp.END_TOL_MM * DPI / 25.4),
            margin=max(2.0, max(3.0, sp.END_TOL_MM * DPI / 25.4) * 0.5),
            crossing=True, gap=sp.JOIN_GAP_MM * DPI / 25.4,
        )
    )
    assert thin_only is False, "the fixture must not already bound both axes"
    axes = {sp._axis_of_span(span) for span in sp.measure(binary=page, dpi=DPI)}
    assert "y" in axes, "the vertical line in the full ink was never reached"


def test_the_report_counts_a_rejoined_line_not_its_pieces():
    """`report` and `measure` must ask the same question. Drop the join from
    `report` and the thin pass counts the PIECES -- none of which is a span --
    so it announces a fallback that did not happen."""
    joined = sp.report(_page(8), dpi=DPI)
    assert joined["thin_lines"] == 1, joined
    assert joined["lines"] == 1, "measure and report disagree about the page"


def test_the_report_calls_a_one_axis_thin_pass_a_fallback():
    """The count rule and the axis rule only differ when the thin pass finds
    two or more lines that all lie on ONE axis -- which is exactly the case
    that cost `easy_drawing_1` page 2 its scale. `_page(8)` yields a single
    thin line, where both rules agree, so it cannot pin this."""
    rep = sp.report(_mixed_weight_page(), dpi=DPI)
    assert rep["thin_lines"] == 2, rep
    assert rep["fell_back"] is True, "two lines on one axis bound nothing"
    assert rep["source"] == "ink_span_full"
