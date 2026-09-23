"""§6.4 — on a chained stack the overall is outside, and the axes agree.

A dimension chain is drawn INSIDE its overall, so the number nearest the
edge measures a PART of it. `bind_plate_extent` took the nearest and read a
72 x 54 plate as 72 x 40.

MEASURED on `easy_drawing_1` page 2, right of the plate (edge 359 px, and
the width resolved to 6.458 px/mm from a real dimension line):
     7  at gap  79 px   not centred on the edge
    40  at gap  80 px   centred   -> 8.975 px/mm, 39 % from the width's scale
     7  at gap  81 px   not centred
    54  at gap 138 px   centred   -> 6.648 px/mm,  3 %
So `40` and `54` cannot be told apart by position -- both sit on the edge's
midpoint -- but they can by whether the two axes name ONE scale. And `54`
was not even reachable: `BAND_MM` was 14 mm, which is 110 px.
"""
from __future__ import annotations

import pytest

from drawing_pipeline.geometry.binding import (BAND_MM, BAND_SCALE_AGREE,
                                               band_px, bind_plate_extent)

PLATE = (600.0, 1170.0, 1076.0, 1530.0)      # 476 x 359 px, the real one
WIDTH_SCALE = 6.458                          # px/mm, from the 72 mm dimension line


def _num(rid, cx, cy, text):
    return {"id": rid, "text": text, "normalized_text": text,
            "bbox": (cx - 13.0, cy - 11.0, cx + 13.0, cy + 11.0)}


def _stack():
    """The real stack: a 7|40|7 chain, then the overall 54 outside it."""
    return (
        _num("c_top", 1157.0, 1177.0, "7"),
        _num("c_mid", 1157.0, 1336.0, "40"),
        _num("c_bot", 1157.0, 1496.0, "7"),
        _num("overall", 1215.0, 1336.0, "54"),
    )


def test_the_overall_is_read_not_the_chain_term():
    """Revert `_chosen` to the nearest candidate and this reads 40."""
    out = bind_plate_extent(PLATE, _stack(), dpi=200.0, px_per_mm=WIDTH_SCALE)
    assert out["height"]["value_mm"] == 54.0
    assert out["height"]["region_id"] == "overall"


def test_the_overall_is_within_reach_at_all():
    """It sits 138 px out; the old 14 mm band reached 110 px and stopped
    inside the chain, so no choice between them was even possible."""
    assert band_px(200.0) >= 138.0
    assert BAND_MM >= 17.5


def test_the_chain_term_is_what_nearest_would_have_taken():
    """The fixture must actually be the trap: without a scale to check
    against, the nearest centred number is the chain's 40."""
    out = bind_plate_extent(PLATE, _stack(), dpi=200.0, px_per_mm=None)
    assert out["height"]["value_mm"] == 40.0


def test_a_number_off_the_edge_s_middle_is_still_refused():
    """The two 7s sit at the chain's ends, not on the edge's midpoint."""
    out = bind_plate_extent(PLATE, _stack(), dpi=200.0, px_per_mm=WIDTH_SCALE)
    assert out["height"]["value_mm"] != 7.0


def test_nothing_agreeing_keeps_the_nearest_rather_than_inventing_one():
    """MEASURED on page 1 of the same drawing: its 80 mm height dimension is
    read by the engine as `08`, so no candidate agrees with the width's
    scale. The fallback is the behaviour this always had -- it must not
    reach past the band for something that merely fits."""
    misread = (_num("near", 1157.0, 1336.0, "60.1"),
               _num("far", 1290.0, 1336.0, "08"))
    out = bind_plate_extent(PLATE, misread, dpi=200.0, px_per_mm=WIDTH_SCALE)
    assert out["height"]["value_mm"] == 60.1


def test_the_agreement_band_is_looser_than_a_span_s():
    """A band number is measured to the EDGE and a span to the arrow tips;
    the two differ by an arrowhead, so this cannot be as tight as
    `SCALE_AGREE`."""
    from drawing_pipeline.geometry.binding import SCALE_AGREE

    assert SCALE_AGREE < BAND_SCALE_AGREE < 0.25


def test_both_axes_then_name_one_scale():
    """The point of the exercise: with 54 read instead of 40, the outline's
    two axes agree and can name the scale."""
    from drawing_pipeline.geometry.binding import outline_scale_candidate

    axes = bind_plate_extent(PLATE, _stack(), dpi=200.0, px_per_mm=WIDTH_SCALE)
    axes = {**axes, "width": {"value_mm": 72.0}}
    out = outline_scale_candidate(axes, (476.0, 359.0), dpi=200.0)
    assert out["source"] == "outline_axes"
    assert out["px_per_mm"] == pytest.approx(6.63, rel=0.01)


def test_the_scale_the_spans_resolved_reaches_the_band():
    """`bind` resolves a scale from the dimension LINES and must hand it to
    the band, or the band has nothing to check a chain term against.

    Pass `None` there instead and the height reads 40 again -- which is
    what the whole page did before this change."""
    from drawing_pipeline.geometry.binding import bind

    # the real 72 mm width dimension line, 464 px between its arrow tips
    width_line = ((611.0, 950.0), (1075.0, 950.0))
    regions = _stack() + (_num("w", 843.0, 928.0, "72"),)
    out = bind((width_line,), regions, page_shape=(2339, 1695), dpi=200.0,
               outline=PLATE, outline_px=(476.0, 359.0))
    assert out["px_per_mm"] == pytest.approx(464.0 / 72.0, rel=0.01), out
    assert out["width"]["value_mm"] == 72.0
    assert out["height"]["value_mm"] == 54.0, "the chain term won again"
