"""P3 — the missing lane: a dimension line is measured, and a read number is tied to it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`geometry/page.py` says it plainly: "Millimetres are converted from
`px_per_mm` when that exists; they are never taken from a nearby φ callout."
Every hole in the pool is `2 * radius_px / ppm`. And **`ppm` is None on
essentially every sheet**, because `scale.read` can resolve it only from a
printed 尺度 token or from `_bind(spans, ocr_regions)` — and `spans` HAS NO
PRODUCER. It is threaded into five consumers (`scale`, `links`, `ordinate`,
`views`, `page.measure`) and written by nothing, anywhere.

MEASURED on 596-BIN with live Paddle and 39 regions bound:

    scale                 {px_per_mm: None, source: None}
    links.dimension_span  0     beside 35 leader_line and 39 proximity

The bucket is not empty because the sheet is hard. It is empty by construction.

The producer existed — `vision/engineering_parser/ink_dimensions.py`, 219
lines, deleted in 97c28535, and its docstring is the design:

    "A dimension line ties it by CONSTRUCTION: the thin line between two
     extension lines, with the number written on it, IS the span — in
     pixels. One such binding gives millimetres per pixel."
"""
from __future__ import annotations

import numpy as np
import pytest

from drawing_pipeline.geometry import call


def _dimensioned_plate(width_px=600, height_px=240, page=(500, 900)):
    """A plate with a proper width dimension: a thin line between two
    extension lines that CROSS it, which is what makes it a dimension and
    not a part edge."""
    import cv2

    img = np.full(page, 255, dtype="uint8")
    x0, x1, ytop, ybot = 150, 150 + width_px, 120, 120 + height_px
    cv2.rectangle(img, (x0, ytop), (x1, ybot), 0, 3)          # the part, THICK
    ydim = ybot + 70
    cv2.line(img, (x0, ydim), (x1, ydim), 0, 1)               # the dimension line, THIN
    cv2.line(img, (x0, ybot + 20), (x0, ydim + 30), 0, 1)     # extension lines, CROSSING
    cv2.line(img, (x1, ybot + 20), (x1, ydim + 30), 0, 1)
    return img, float(x1 - x0), ydim


# --- the producer ---------------------------------------------------------------

def test_the_span_producer_is_a_named_producer():
    """`spans` had five consumers and no producer. It must be reachable."""
    from drawing_pipeline.geometry import FUNCTIONS

    assert "spans.measure" in FUNCTIONS


def test_a_dimension_line_is_measured_in_pixels():
    img, want, _ydim = _dimensioned_plate()
    spans = call("spans.measure", binary=img, dpi=200.0)
    assert spans, "no dimension line found on a sheet that draws one"
    horizontal = tuple(s for s in spans if abs(s[0][1] - s[1][1]) < 1.0)
    assert horizontal, "the width dimension was not found"
    assert min(abs(abs(s[1][0] - s[0][0]) - want) for s in horizontal) <= 3.0


def test_a_span_is_the_pair_of_points_its_consumers_expect():
    """`scale._one_span` does `p0, p1 = span[0], span[1]`; `ordinate`,
    `links` and `views` read the same pair. The consumers were written
    first and they define the shape."""
    img, _w, _y = _dimensioned_plate()
    span = call("spans.measure", binary=img, dpi=200.0)[0]
    (x0, y0), (x1, y1) = span
    assert all(isinstance(v, float) for v in (x0, y0, x1, y1))
    assert (x1 - x0) ** 2 + (y1 - y0) ** 2 > 0


def test_the_ledger_says_which_mask_the_spans_came_from():
    """The weight split is a premise about the drawing. When it is wrong the
    full-ink fallback must be visible, not silent."""
    img, _w, _y = _dimensioned_plate()
    rep = call("spans.report", binary=img, dpi=200.0)
    assert rep["source"] in ("ink_span", "ink_span_full")
    assert rep["lines"] >= 1


def test_a_part_edge_is_not_a_dimension_line():
    """The drafting convention, not a heuristic: an extension line runs from
    the feature PAST the dimension line, so the dimension sits INSIDE its
    span. A rectangle's corner is a TERMINATION — its sides reach the edge
    and stop. This is what separates the two when line weight cannot."""
    import cv2

    img = np.full((400, 600), 255, dtype="uint8")
    cv2.rectangle(img, (100, 100), (500, 300), 0, 1)          # a bare box, no dimensions
    spans = call("spans.measure", binary=img, dpi=200.0)
    assert spans == (), f"a plain rectangle produced {len(spans)} dimension lines"


def test_no_pixels_is_an_empty_tuple_never_a_raise():
    assert call("spans.measure", binary=None, dpi=200.0) == ()


# --- the handshake --------------------------------------------------------------

def test_spans_reach_the_measure_pool():
    """`page.measure` accepted `spans=` from a caller who never existed."""
    img, _w, _y = _dimensioned_plate()
    pool = call("page.measure", gray=img, binary=img, ocr_regions=(), dpi=200.0)
    assert pool["spans"], "the pool produced no spans of its own"


def test_a_read_number_on_a_measured_span_gives_px_per_mm():
    """THE HANDSHAKE. The model/OCR says this number labels that edge; the
    ink says the edge is N pixels; neither alone is a scale."""
    img, want_px, ydim = _dimensioned_plate()
    ocr = ({"id": "ocr_w", "text": "300", "normalized_text": "300",
            "bbox": (380.0, float(ydim - 34), 430.0, float(ydim - 6))},)
    pool = call("page.measure", gray=img, binary=img, ocr_regions=ocr, dpi=200.0)
    ppm = (pool["scale"] or {}).get("px_per_mm")
    assert ppm is not None, "px_per_mm is still None with a number on a measured span"
    assert ppm == pytest.approx(want_px / 300.0, rel=0.05)


def test_millimetres_reach_the_holes_once_a_scale_exists():
    """The line `page.measure` was written for and has never executed:
    every hole in the pool is `2 * radius_px / ppm`."""
    import cv2

    img, want_px, ydim = _dimensioned_plate()
    cv2.circle(img, (450, 240), 30, 0, 3)
    ocr = ({"id": "ocr_w", "text": "300", "normalized_text": "300",
            "bbox": (380.0, float(ydim - 34), 430.0, float(ydim - 6))},)
    pool = call("page.measure", gray=img, binary=img, ocr_regions=ocr, dpi=200.0)
    sized = tuple(h for h in pool["holes"] if h.get("diameter_mm"))
    assert sized, "a scale resolved and not one hole got a millimetre"


def test_no_number_on_any_span_leaves_the_scale_honest():
    """No scale is a recorded absence, never a guess. `page.py`: millimetres
    'are never taken from a nearby φ callout'."""
    img, _w, _y = _dimensioned_plate()
    pool = call("page.measure", gray=img, binary=img, ocr_regions=(), dpi=200.0)
    assert (pool["scale"] or {}).get("px_per_mm") is None


# --- guards the mutation sweep proved were missing -----------------------------

def _single_weight_sheet():
    """Every stroke the same width — a fax with no line-weight hierarchy.
    The thin mask is then EMPTY, which is the case the fallback exists for.
    MEASURED in the source: 'normaldrawing_1's thin mask is 0.00 % of the
    page ... so this lane was handed an empty image and correctly found
    nothing in it.'"""
    import cv2

    img = np.full((500, 900), 255, dtype="uint8")
    cv2.rectangle(img, (150, 120), (750, 360), 0, 4)
    cv2.line(img, (150, 430), (750, 430), 0, 4)              # dimension, SAME weight
    cv2.line(img, (150, 390), (150, 470), 0, 4)              # extension lines, crossing
    cv2.line(img, (750, 390), (750, 470), 0, 4)
    return img


def test_an_empty_thin_mask_falls_back_to_all_the_ink():
    """SURVIVED MUTANT: deleting the fallback changed nothing, because the
    fixture's thin pass always succeeded. On a real fax it is the fallback
    that finds every span — 596-BIN and normaldrawing_1 both report
    `source: ink_span_full`."""
    img = _single_weight_sheet()
    rep = call("spans.report", binary=img, dpi=200.0)
    assert rep["thin_lines"] < 2, "this fixture no longer exercises the fallback"
    assert rep["fell_back"] is True
    assert rep["source"] == "ink_span_full"
    assert call("spans.measure", binary=img, dpi=200.0), "the fallback found nothing"


def test_the_fallback_can_only_ever_add():
    """SURVIVED MUTANT: making the fallback always win let a full-ink pass
    DELETE spans the thin pass had already found. It runs only because the
    thin pass came up short; it may never cost a line.

    `_KEEP` kept whichever LIST was longer, which is not the same sentence
    and loses a good line whenever the other list is bigger. MEASURED on
    `complex_drawing_2`: the thin pass finds that sheet's 40 mm dimension at
    58 px -- its only binding, and the page's whole scale -- and handing the
    page 63 full-ink lines instead dropped it. `_added` keeps both, thin
    FIRST because a number binds once."""
    from drawing_pipeline.geometry import spans as mod

    thin = (((0.0, 1.0), (10.0, 1.0)), ((0.0, 2.0), (10.0, 2.0)))
    assert mod._added(thin, ()) == thin, "an empty full-ink pass erased the thin spans"

    extra = (((0.0, 9.0), (10.0, 9.0)),)
    both = mod._added(thin, extra)
    assert both[:len(thin)] == thin, "the thin pass must keep first claim on a number"
    assert set(thin) | set(extra) == set(both)

    # and a line found by BOTH passes is one line, not two
    assert mod._added(thin, thin) == thin


def test_a_producer_that_cannot_run_contributes_nothing():
    """SURVIVED MUTANT: dropping the try/except let a bad image raise out of
    MEASURE. §7A.4 — one failure is one empty collection, recorded."""
    assert call("spans.measure", binary="not an image", dpi=200.0) == ()
    assert call("spans.measure", binary=np.zeros((4,), dtype="uint8"), dpi=200.0) == ()


# --- a dimension line ends in an arrowhead; a table rule does not ----------

def test_an_arrowhead_at_an_end_confirms_a_span():
    """RECORDED, NOT ENFORCED. See `spans.arrow_confirmed` for the measured
    reason: on a real CAD sheet this rejects every span the lane found, so
    it is a diagnostic and not a filter."""
    span = ((100.0, 500.0), (900.0, 500.0))
    near = {"bbox": (94.0, 494.0, 106.0, 506.0)}
    assert call("spans.arrow_confirmed", (span,), (near,), dpi=200.0) == 1


def test_an_arrowhead_in_the_middle_confirms_nothing():
    """A leader landing on the line is not a terminator."""
    span = ((100.0, 500.0), (900.0, 500.0))
    middle = {"bbox": (494.0, 494.0, 506.0, 506.0)}
    assert call("spans.arrow_confirmed", (span,), (middle,), dpi=200.0) == 0


def test_a_ruled_table_line_is_not_confirmed():
    """MEASURED: page 1 of `143-260302-5738-NGN-HX` carries 334 arrowheads
    and six near-identical 894 px spans stacked 33 px apart in the title
    block. Not one of the 32 spans is confirmed."""
    rules = tuple(((2334.0, y), (3230.0, y)) for y in (1916.0, 1950.0, 1982.0, 2016.0, 2049.0))
    elsewhere = tuple({"bbox": (x, 700.0, x + 10.0, 710.0)} for x in (300.0, 640.0, 980.0))
    assert call("spans.arrow_confirmed", rules, elsewhere, dpi=200.0) == 0


def test_the_confirmation_never_raises_and_counts_each_span_once():
    span = ((100.0, 500.0), (900.0, 500.0))
    both = ({"bbox": (94.0, 494.0, 106.0, 506.0)}, {"bbox": (894.0, 494.0, 906.0, 506.0)})
    assert call("spans.arrow_confirmed", (span,), both, dpi=200.0) == 1
    assert call("spans.arrow_confirmed", (span,), (), dpi=None) == 0
