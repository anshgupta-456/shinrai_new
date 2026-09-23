"""P5 — the binding. A number belongs to the line it is WRITTEN ON.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

P3 gave `spans` a producer and `px_per_mm` stopped being `None`. MEASURED on
`143-260302-5738-NGN-HX` with real OCR, both pages:

    page_01  ocr_rows 293  spans 32  px_per_mm 97.0     residual_pct 159.7
    page_02  ocr_rows 129  spans 27  px_per_mm 0.0371   residual_pct  58.7

A 200 dpi page is 7.874 px/mm at 1:1, so 97 is ~12x too large and 0.0371
makes the part 22 metres wide. The lane resolves a scale and the scale is
wrong, and the cross-check says so.

The fault is the BINDING. `scale._one_span` takes the OCR region NEAREST THE
SPAN'S MIDPOINT, and with 293 rows on a sheet that is usually some other
number entirely. `dimension_binding.py` was written to end exactly this, and
its rules are not heuristics:

  * A number sits ON its dimension line: within TEXT_GAP across the line and
    INSIDE the span along it. JIS writes it about 3.5 mm above the line.
  * A number binds ONCE. Two lines cannot both claim it.
  * The scale is the MEDIAN ratio with its support and its outliers — not
    one nearest-neighbour guess.
  * A span whose ends ARE the outline's edges names that axis, whatever the
    number. That is where `width` and `height` come from.
  * A value disagreeing with the pixels by more than GROSS_SCALE_FACTOR is
    not that axis's dimension at all; it is a callout that sat in the band.
"""
from __future__ import annotations

import pytest

from drawing_pipeline.geometry import call

PAGE = (2000.0, 3000.0)          # w, h in pixels


def _region(rid, cx, cy, text, w=40.0, h=18.0):
    return {"id": rid, "text": text, "normalized_text": text,
            "bbox": (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)}


def _hspan(x0, x1, y):
    return ((float(x0), float(y)), (float(x1), float(y)))


def _vspan(y0, y1, x):
    return ((float(x), float(y0)), (float(x), float(y1)))


# --- a number binds to the line it is written on ----------------------------

def test_a_number_written_on_the_line_binds_to_it():
    spans = (_hspan(200, 800, 1000),)                    # 600 px
    regions = (_region("ocr_w", 500, 975, "300"),)       # just above the line, centred
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000))
    assert out["px_per_mm"] == pytest.approx(2.0, rel=0.02)
    assert out["bindings"][0]["region_id"] == "ocr_w"


def test_a_number_nowhere_near_a_line_binds_to_nothing():
    """The whole defect: `nearest to the midpoint` always finds SOMETHING."""
    spans = (_hspan(200, 800, 1000),)
    regions = (_region("ocr_far", 1500, 2500, "300"),)   # a different part of the sheet
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000))
    assert out["px_per_mm"] is None
    assert out["bindings"] == ()


def test_a_number_beyond_the_ends_of_the_line_is_not_on_it():
    spans = (_hspan(200, 800, 1000),)
    regions = (_region("ocr_past", 1200, 1000, "300"),)  # on the line's level, past its end
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000))
    assert out["px_per_mm"] is None


def test_a_number_binds_once():
    """Two lines may not both claim the same number."""
    spans = (_hspan(200, 800, 1000), _hspan(200, 800, 1010))
    regions = (_region("ocr_w", 500, 975, "300"),)
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000))
    assert len(out["bindings"]) == 1


# --- the scale is a median with support, not one guess ----------------------

def test_the_scale_is_the_median_and_the_outlier_is_named():
    """Three lines agree at 2.0 px/mm; one is mislabelled. The median holds
    and the odd one out is RECORDED, which is what `residual_pct 159.7` on
    the real page was trying to say."""
    spans = (_hspan(200, 800, 1000), _hspan(200, 800, 1400),
             _hspan(300, 900, 1800), _hspan(400, 1000, 2200))
    # Every ratio here has to be PHYSICALLY POSSIBLE, or the liar is refused
    # by `binding.SCALE_CEILING_SLACK` before it can be outvoted and this
    # stops exercising the majority rule at all. The liar was `10`, which is
    # 60 px/mm -- 7.6x the 1:1 rate at 200 dpi.
    regions = (
        _region("a", 500, 975, "300"),     # 600/300 = 2.0
        _region("b", 500, 1375, "300"),    # 2.0
        _region("c", 600, 1775, "300"),    # 2.0
        _region("d", 700, 2175, "100"),    # 600/100 = 6.0  <- the liar
    )
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000))
    assert out["px_per_mm"] == pytest.approx(2.0, rel=0.02)
    assert out["support"] >= 3
    assert "d" in out["outliers"]


def test_one_wrong_number_cannot_carry_the_scale():
    """On the real page a single bad pairing produced 97.0 px/mm."""
    spans = (_hspan(200, 800, 1000), _hspan(200, 800, 1400), _hspan(200, 800, 1800))
    regions = (
        _region("a", 500, 975, "300"), _region("b", 500, 1375, "300"),
        _region("c", 500, 1775, "6"),
    )
    assert call("binding.bind", spans, regions, page_shape=(3000, 2000))["px_per_mm"] == pytest.approx(2.0, rel=0.02)


# --- a span on the outline's edges names its axis ---------------------------

def test_a_span_across_the_outline_names_the_width():
    outline = (200.0, 400.0, 800.0, 1000.0)              # x0,y0,x1,y1
    spans = (_hspan(200, 800, 1100),)
    regions = (_region("ocr_w", 500, 1075, "300"),)
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000), outline=outline)
    assert out["width"] is not None
    assert out["width"]["value_mm"] == pytest.approx(300.0)
    assert out["width"]["role"] == "width"


def test_a_span_down_the_outline_names_the_height():
    outline = (200.0, 400.0, 800.0, 1000.0)
    spans = (_vspan(400, 1000, 900),)
    regions = (_region("ocr_h", 925, 700, "200"),)
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000), outline=outline)
    assert out["height"] is not None
    assert out["height"]["role"] == "height"


def test_a_span_that_is_not_the_outline_names_no_axis():
    """The SPAN lane is the subject: a 200 px chain term is not the 600 px
    extent, so it may not name the width at rank `ink_span`.

    This asserted `width is None`, and passed VACUOUSLY -- the band lane
    could never bind anything, because `BAND_COVER` asked a glyph cluster to
    cover a quarter of the edge. With the band working, this fixture's `100`
    sits centred directly below the plate, which is exactly what a width
    label looks like, so the band names the width at the weaker
    `ocr_positioned` rank. That is the designed behaviour -- most plates
    carry no drawn dimension line for the overall size -- and it is not what
    this test is about."""
    outline = (200.0, 400.0, 800.0, 1000.0)
    spans = (_hspan(300, 500, 1100),)                    # a chain term, not the extent
    regions = (_region("ocr_c", 400, 1075, "100"),)
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000), outline=outline)
    assert (out["width"] or {}).get("source") != "ink_span", (
        "a chain term must not be read as the outline's own span"
    )
    assert (out["width"] or {}).get("span_px") is None


def test_a_value_that_cannot_be_its_own_axis_is_rejected():
    """GROSS_SCALE_FACTOR: a handwritten phi-13 once bound as a plate's
    HEIGHT — 13 mm against 516 mm of pixels, a factor of 40."""
    outline = (200.0, 400.0, 800.0, 1000.0)              # 600 px wide
    spans = (_hspan(200, 800, 1100),)
    regions = (_region("ocr_bad", 500, 1075, "13"),)     # 600/13 = 46 px/mm
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000),
               outline=outline, outline_px=(600.0, 600.0), known_px_per_mm=2.0)
    assert out["width"] is None or out["width"]["source"] == "cv"


# --- nothing is invented ----------------------------------------------------

def test_no_spans_is_no_scale():
    out = call("binding.bind", (), (_region("a", 500, 975, "300"),), page_shape=(3000, 2000))
    assert out["px_per_mm"] is None
    assert out["support"] == 0


def test_the_binding_never_raises_on_rubbish():
    out = call("binding.bind", (((0, 0), (0, 0)),), ({"id": "x"},), page_shape=(10, 10))
    assert out["px_per_mm"] is None


# --- a minority median is not a scale --------------------------------------

def test_a_median_that_is_outvoted_is_not_a_scale():
    """MEASURED on the real CAD page after the binding fix: three spans
    bound, giving 781, 447 and 26.8 px/mm. The median 447 was returned with
    `support 1, outliers 2` — a value two thirds of the evidence contradicts.

    The median must be the MAJORITY view. Where the ratios genuinely
    disagree there is no scale, and saying so is the answer (L-018): a
    confident wrong number is worse than an honest absence."""
    spans = (_hspan(200, 981, 1000), _hspan(200, 1094, 1400), _hspan(300, 434, 1800))
    # Those three real ratios are all far above what a drawing can carry, so
    # all three are now refused as impossible and nothing is left to outvote
    # anything. The DISAGREEMENT is the subject here, so it is rebuilt at
    # possible values: 7.81, 5.96 and 2.68 px/mm.
    regions = (_region("a", 590, 975, "100"), _region("b", 647, 1375, "150"),
               _region("c", 367, 1775, "50"))
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000))
    assert len(out["bindings"]) == 3, "the fixture stopped binding three spans"
    assert out["px_per_mm"] is None, "a 1-against-2 median was still returned"
    assert out["disagreed"] is True


def test_a_majority_still_carries_the_scale():
    spans = (_hspan(200, 800, 1000), _hspan(200, 800, 1400),
             _hspan(300, 900, 1800), _hspan(400, 1000, 2200))
    regions = (_region("a", 500, 975, "300"), _region("b", 500, 1375, "300"),
               _region("c", 600, 1775, "300"), _region("d", 700, 2175, "10"))
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000))
    assert out["px_per_mm"] == pytest.approx(2.0, rel=0.02)
    assert out["disagreed"] is False


def test_a_lone_binding_is_weak_but_not_contradicted():
    """One ratio has no majority to be outvoted by. It stands, recorded."""
    out = call("binding.bind", (_hspan(200, 800, 1000),),
               (_region("a", 500, 975, "300"),), page_shape=(3000, 2000))
    assert out["px_per_mm"] == pytest.approx(2.0, rel=0.02)
    assert out["support"] == 1


# --- a number in the dimension BAND names the edge it sits beside ----------

def _box(rid, x0, y0, x1, y1, text):
    return {"id": rid, "text": text, "normalized_text": text, "bbox": (x0, y0, x1, y1)}


OUT = (20.0, 20.0, 80.0, 60.0)          # a plate, 60 x 40 px


def test_a_number_below_the_plate_is_its_width():
    """No dimension LINE is drawn — this is the ordinary case the span lane
    cannot serve, and it is not "the largest number": the row sits in the
    band under the bottom edge and spans most of that edge."""
    out = call("binding.bind", (), (_box("w", 30.0, 62.0, 70.0, 76.0, "80 mm"),),
               page_shape=(80, 100), outline=OUT, dpi=200.0)
    assert out["width"]["value_mm"] == 80.0
    assert out["width"]["source"] == "ocr_positioned"
    assert out["height"] is None


def test_a_number_beside_the_plate_is_its_height():
    out = call("binding.bind", (), (_box("h", 82.0, 30.0, 98.0, 50.0, "50 mm"),),
               page_shape=(80, 100), outline=OUT, dpi=200.0)
    assert out["height"]["value_mm"] == 50.0
    assert out["height"]["source"] == "ocr_positioned"


def test_a_number_that_spans_a_sliver_of_the_edge_is_not_that_edge():
    """A corner note is not a dimension. It must cover the edge to claim it."""
    out = call("binding.bind", (), (_box("n", 20.0, 62.0, 25.0, 70.0, "80"),),
               page_shape=(80, 100), outline=OUT, dpi=200.0)
    assert out["width"] is None


def test_a_number_inside_the_plate_is_not_its_extent():
    out = call("binding.bind", (), (_box("i", 30.0, 35.0, 70.0, 45.0, "80"),),
               page_shape=(80, 100), outline=OUT, dpi=200.0)
    assert out["width"] is None
    assert out["height"] is None


def test_a_drawn_dimension_line_outranks_the_band():
    """A span on the edges is rank 5; a number merely sitting beside them is
    rank 4. When both speak, the measured line wins."""
    spans = (((20.0, 66.0), (80.0, 66.0)),)
    regions = (_box("on", 45.0, 63.0, 55.0, 69.0, "60"),
               _box("band", 25.0, 70.0, 75.0, 78.0, "999"))
    out = call("binding.bind", spans, regions, page_shape=(80, 100), outline=OUT, dpi=200.0)
    assert out["width"]["value_mm"] == 60.0
    assert out["width"]["source"] == "ink_span"


def test_the_band_reads_a_trailing_unit():
    """`80 mm` is an ordinary dimension string and used to parse as nothing."""
    out = call("binding.bind", (), (_box("w", 30.0, 62.0, 70.0, 76.0, "80mm"),),
               page_shape=(80, 100), outline=OUT, dpi=200.0)
    assert out["width"]["value_mm"] == 80.0


def test_a_gauge_is_not_an_extent():
    """`t10` is a THICKNESS. `wire._gauge` owns it; it is never a width."""
    out = call("binding.bind", (), (_box("t", 30.0, 62.0, 70.0, 76.0, "t10"),),
               page_shape=(80, 100), outline=OUT, dpi=200.0)
    assert out["width"] is None


def test_no_outline_means_no_band():
    out = call("binding.bind", (), (_box("w", 30.0, 62.0, 70.0, 76.0, "80"),),
               page_shape=(80, 100), dpi=200.0)
    assert out["width"] is None


def test_a_number_directly_above_but_far_from_the_line_is_not_on_it():
    """A SURVIVING MUTANT found this gap: with `reach_px` replaced by 1e9
    the whole suite still passed, because the only "far away" case put the
    number outside the span's ALONG range too, where containment catches it
    first. The row below is centred on the span and rejected by DISTANCE
    alone — the next dimension line up on a drawing is the thing this
    actually has to refuse."""
    spans = (_hspan(200, 800, 1000),)
    regions = (_region("ocr_next_row", 500, 700, "300"),)   # 300 px above, dead centre
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000))
    assert out["px_per_mm"] is None
    assert out["bindings"] == ()


def test_a_number_just_above_the_line_is_still_on_it():
    """The other side of the same boundary: 8 mm at 200 dpi is 63 px, and a
    number written the conventional 3.5 mm clear must still bind."""
    spans = (_hspan(200, 800, 1000),)
    regions = (_region("ocr_w", 500, 972, "300"),)          # 28 px above
    out = call("binding.bind", spans, regions, page_shape=(3000, 2000))
    assert out["px_per_mm"] == pytest.approx(2.0, rel=0.02)


def test_a_number_far_outside_the_band_is_not_the_edge():
    """The band's own distance limit, for the same reason."""
    out = call("binding.bind", (), (_box("w", 30.0, 300.0, 70.0, 320.0, "80"),),
               page_shape=(400, 100), outline=OUT, dpi=200.0)
    assert out["width"] is None
