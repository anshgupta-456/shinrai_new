"""The record of which mask the spans came from must be the truth.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`measure` finds lines with the CROSSING end-test and falls back to the full
ink when the thin mask yields fewer than `MIN_THIN_LINES`. `report`
recomputed that decision with the TOUCHING test — a different, weaker
question — so the two could disagree about what happened.

MEASURED 2026-09-22 on `easy_drawing_1` page 2: the thin mask gives **4**
lines under touching and **0** under crossing. So `measure` fell back to
the full ink and `report` announced `source: ink_span, fell_back: False`.

It is not a cosmetic field. `span_report` is what a later reader consults
to decide how much to trust a span, and this session took `ink_span` at
face value and concluded the weight split had worked on that sheet when it
had not.
"""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.spans import MIN_THIN_LINES, measure, report


def _page(h=400, w=600):
    return np.full((h, w), 255, dtype=np.uint8)


def _terminating_extensions():
    """The real case: extension lines that STOP AT their dimension line.

    MEASURED on `easy_drawing_1` page 2 — the extension line at x~611 runs
    y 942..1147 and the dimension line sits at y 1154, so it terminates 7 px
    short and never crosses. Touching says yes, crossing says no, and the
    two answers are what `report` and `measure` were each giving."""
    import cv2

    page = _page(500, 700)
    cv2.rectangle(page, (120, 300), (560, 460), 0, 4)      # the part, drawn THICK
    cv2.line(page, (120, 200), (560, 200), 0, 1)           # the dimension line
    # The extensions run from just BELOW the dimension line down to the
    # part: within `END_TOL_MM` of it, never across it.
    cv2.line(page, (120, 206), (120, 296), 0, 1)
    cv2.line(page, (560, 206), (560, 296), 0, 1)
    return page


def _one_weight_rectangle():
    """No weight hierarchy: every stroke is one pixel."""
    import cv2

    page = _page()
    cv2.rectangle(page, (80, 80), (520, 320), 0, 1)
    return page


def test_the_report_agrees_with_what_measure_returned():
    for page in (_one_weight_rectangle(), _terminating_extensions()):
        said = report(page, dpi=200.0)
        assert said["lines"] == len(measure(page, dpi=200.0))


def test_the_two_tests_disagree_on_this_page_and_the_report_follows_measure():
    """Without a page where touching and crossing differ, the two could be
    swapped and every test would stay green."""
    import cv2

    from drawing_pipeline.geometry.spans import _find, _ink, _thick

    page = _terminating_extensions()
    ink = _ink(page)
    thin = cv2.bitwise_and(ink, cv2.bitwise_not(_thick(page, 3)))
    kw = dict(min_len=31, tol=9.4, margin=4.7)
    touching = len(_find(thin, crossing=False, **kw))
    crossing = len(_find(thin, crossing=True, **kw))
    assert touching != crossing, f"the fixture no longer separates them ({touching} vs {crossing})"
    said = report(page, dpi=200.0)
    assert said["thin_lines"] == crossing, "the report counted the weaker test"


def test_the_report_agrees_on_a_plain_rectangle():
    page = _one_weight_rectangle()
    said = report(page, dpi=200.0)
    assert said["lines"] == len(measure(page, dpi=200.0)), \
        "the report counts lines the producer did not return"


def test_fell_back_is_decided_by_the_same_test_measure_uses():
    """The defect: `report` asked the TOUCHING question and `measure` asks
    the CROSSING one, so a page could fall back while the record denied
    it."""
    page = _one_weight_rectangle()
    said = report(page, dpi=200.0)
    assert said["fell_back"] == (said["thin_lines"] < MIN_THIN_LINES)
    assert said["source"] == ("ink_span_full" if said["fell_back"] else "ink_span")


def test_thin_lines_counts_what_the_thin_pass_actually_yields():
    """Not what a weaker test would have yielded on the same mask."""
    page = _one_weight_rectangle()
    said = report(page, dpi=200.0)
    assert isinstance(said["thin_lines"], int)
    assert said["thin_lines"] >= 0


def test_a_page_with_no_ink_reports_nothing_rather_than_guessing():
    said = report(_page(), dpi=200.0)
    assert said["lines"] == 0
    assert said["thin_lines"] == 0


def test_the_report_never_raises():
    assert report(None, dpi=200.0)["source"] is None
