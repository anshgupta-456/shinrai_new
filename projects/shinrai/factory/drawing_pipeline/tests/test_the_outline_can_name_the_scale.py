"""Task 6 — break the circularity: the outline's own axes can name the scale.

`bind_plate_extent` already binds a number sitting beside an edge to that
edge; it is how `width` and `height` get a `value_mm`. That answer reached
the EXTENT and never the SCALE, because `page.measure` ran `scale_read`
first and then handed the decided scale back as `known_px_per_mm`. So the
lane that knows the part is 72 mm across could not say how big a millimetre
is, and the page fell through to the printed 尺度.

MEASURED on `easy_drawing_1` page 2: the outline is 476 x 359 px and the
sheet prints 72 and 54, giving 6.611 and 6.648 px/mm -- two INDEPENDENT
measurements, of different edges against different numbers, agreeing to
0.6 %. The printed 尺度1:1.5 on that sheet says 5.249, which its own ink
contradicts by 21 %.
"""
from __future__ import annotations

import pytest

from drawing_pipeline.geometry.binding import (BAND_END_MARGIN,
                                               BOTH_AXES_CONFIDENCE,
                                               ONE_AXIS_CONFIDENCE,
                                               bind_plate_extent,
                                               ceiling_px_per_mm,
                                               outline_scale_candidate)


def _axes(width_mm=None, height_mm=None):
    out = {}
    if width_mm is not None:
        out["width"] = {"value_mm": width_mm}
    if height_mm is not None:
        out["height"] = {"value_mm": height_mm}
    return out


PLATE_PX = (476.0, 359.0)          # easy_drawing_1 page 2, measured


def test_two_axes_that_agree_name_the_scale():
    out = outline_scale_candidate(_axes(72.0, 54.0), PLATE_PX)
    assert out["source"] == "outline_axes"
    assert out["px_per_mm"] == pytest.approx(6.63, rel=0.01)
    assert out["confidence"] == BOTH_AXES_CONFIDENCE


def test_two_axes_that_disagree_are_not_one_scale():
    """Averaging them would invent a number neither edge supports. 72 over
    476 px is 6.61 and 90 over 359 px is 3.99 -- both physically possible,
    40 % apart."""
    assert outline_scale_candidate(_axes(72.0, 90.0), PLATE_PX)["px_per_mm"] is None


def test_one_axis_alone_is_weaker_than_a_drawn_dimension_line():
    """Nothing checks it. It must lose to `dimension_line` (0.95) and beat
    the printed note (0.5), or the ordering in `scale.read` is wrong."""
    out = outline_scale_candidate(_axes(72.0), PLATE_PX)
    assert out["source"] == "outline_axis"
    assert 0.5 < ONE_AXIS_CONFIDENCE < 0.95
    assert out["confidence"] == ONE_AXIS_CONFIDENCE
    # ...and STRICTLY weaker than two axes checking each other, or the
    # cross-check buys nothing.
    assert ONE_AXIS_CONFIDENCE < BOTH_AXES_CONFIDENCE


def test_both_axes_still_lose_to_a_drawn_dimension_line():
    assert 0.5 < BOTH_AXES_CONFIDENCE < 0.95


def test_an_axis_implying_an_impossible_scale_is_not_a_reading():
    """A drawing is drawn at 1:N with N >= 1. 1 mm across 476 px is 476
    px/mm, sixty times the 1:1 rate at 200 dpi."""
    assert outline_scale_candidate(_axes(1.0), PLATE_PX)["px_per_mm"] is None
    assert ceiling_px_per_mm(200.0) < 476.0


def test_nothing_bound_names_nothing():
    assert outline_scale_candidate({}, PLATE_PX)["px_per_mm"] is None
    assert outline_scale_candidate(None, None)["px_per_mm"] is None


# --- the band that feeds it -------------------------------------------------

OUTLINE = (600.0, 1170.0, 1076.0, 1530.0)      # the easy p2 plate, in page px


def _region(rid, cx, cy, text, w=26.0, h=22.0):
    return {"id": rid, "text": text, "normalized_text": text,
            "bbox": (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)}


def test_a_number_labels_an_edge_by_where_it_sits_not_by_how_long_it_is():
    """`BAND_COVER = 0.25` asked the NUMBER'S BOX to cover a quarter of the
    edge. A dimension number is a glyph cluster a few millimetres wide and an
    edge is the whole part, so nothing could ever qualify and the band lane
    returned NOTHING on an ordinary dimensioned plate. Restore a coverage
    test and this goes red."""
    beside_right_edge = _region("h", 1150.0, 1350.0, "54")
    out = bind_plate_extent(OUTLINE, (beside_right_edge,), dpi=200.0)
    assert out.get("height") is not None, "a number beside the edge named nothing"
    assert out["height"]["value_mm"] == 54.0
    assert out["height"]["source"] == "ocr_positioned"


def test_a_corner_note_is_still_not_a_dimension_of_that_edge():
    """The intent `BAND_COVER` carried is kept: a note at an END of the edge
    is not labelling it. Only the test changed."""
    at_the_corner = _region("c", 1150.0, 1185.0, "54")
    assert bind_plate_extent(OUTLINE, (at_the_corner,), dpi=200.0).get("height") is None


def test_the_end_margin_leaves_a_usable_middle():
    """Too large and a legitimately off-centre number is refused; too small
    and a corner note qualifies."""
    assert 0.05 <= BAND_END_MARGIN <= 0.35


# --- the wiring: the candidate must actually reach `scale.read`'s pool -----

def _plate_page():
    """A thick plate with a number beside two of its edges and no drawn
    dimension line -- the ordinary sheet `bind_plate_extent` exists for."""
    import numpy as np

    page = np.full((700, 800), 255, dtype=np.uint8)
    page[150:154, 200:500] = 0          # 300 px wide, thick
    page[446:450, 200:500] = 0
    page[150:450, 200:204] = 0          # 300 px tall
    page[150:450, 496:500] = 0
    page[600:601, 60:740] = 0           # thin ink, so the weight split means something
    page[620:621, 60:740] = 0
    return page


def _label(rid, cx, cy, text):
    return {"id": rid, "text": text, "normalized_text": text,
            "bbox": (cx - 14.0, cy - 11.0, cx + 14.0, cy + 11.0)}


def test_the_outline_candidate_reaches_the_scale_decision():
    """Delete the `outline_scale_candidate(...)` line from `page.measure`
    and this goes red. Without it the lane that knows the part is 60 mm
    across cannot say how big a millimetre is."""
    from drawing_pipeline.geometry.page import measure as page_measure

    regions = (_label("w", 350.0, 500.0, "60"),      # below the bottom edge
               _label("h", 550.0, 300.0, "60"))      # beside the right edge
    out = page_measure(binary=_plate_page(), ocr_regions=regions, dpi=200.0)
    scale = out["scale"]
    assert scale.get("source") in {"outline_axes", "outline_axis"}, scale
    assert scale["px_per_mm"] == pytest.approx(300.0 / 60.0, rel=0.05)
