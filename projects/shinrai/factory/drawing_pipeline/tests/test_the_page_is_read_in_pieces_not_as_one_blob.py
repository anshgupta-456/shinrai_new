"""§5 / §6.4 — a number is evidence only if something knows WHERE it is.

Two defects, one symptom. `easy_drawing_1` prints 尺度1:1.5 (5.249 px/mm at
200 dpi) for a plate whose ink measures 476 x 359 px against a stated
72 x 54 mm -- 6.61 and 6.65, two independent axes agreeing. The pipeline
used the printed number and was 21 % wrong, because the measured lane
produced nothing at all:

  1. `form_regions` unions every ink cluster a reading's box overlaps.
     Unlimited-OCR is a DOCUMENT parser -- it returns `<table><tr><td …>`
     for a whole page and its box is the page body. One such box joined 104
     of 112 clusters and the sheet left Stage 2 as SEVEN regions, one of
     them 65 % of the page holding every number in one string with one
     page-sized bbox. Nothing could tie a number to a line.

  2. With that fixed the binder found the real 72 mm dimension line at
     465 px -- and still returned no scale, because two of the sheet's
     VERTICAL 7 mm dimensions had bound to the HORIZONTAL extension lines
     beside them at 15.7 and 16.6 px/mm. A drawing is drawn at 1:N with
     N >= 1, so at 200 dpi nothing can exceed 7.87 px/mm; both were
     impossible, and being wrong twice they outvoted the right answer.
"""
from __future__ import annotations

import pytest

from drawing_pipeline.geometry.binding import (SCALE_CEILING_SLACK, bind,
                                               ceiling_px_per_mm)
from drawing_pipeline.ocr.regions import MAX_CLUSTERS_PER_READING, form_regions


def _cluster(i, x, y, w=30, h=20):
    return {"id": f"c{i}", "bbox": (float(x), float(y), float(x + w), float(y + h))}


def _reading(text, x0, y0, x1, y1):
    return {"text": text, "bbox": (float(x0), float(y0), float(x1), float(y1))}


def _grid(n):
    """`n` well-separated ink clusters across a page."""
    return tuple(_cluster(i, 100 + (i % 10) * 120, 100 + (i // 10) * 90) for i in range(n))


def test_a_whole_page_block_does_not_merge_the_page():
    """MEASURED: one uocr block at 78.6 % of the sheet joined 104 of 112
    clusters. Raise `MAX_CLUSTERS_PER_READING` past the cluster count and
    this goes red."""
    clusters = _grid(40)
    page_block = _reading("<table><tr><td colspan=\"5\">…", 0, 0, 2000, 2000)
    regions = form_regions(uocr=(page_block,), clusters=clusters)
    assert len(regions) == len(clusters), (
        f"{len(clusters)} clusters collapsed to {len(regions)} regions"
    )


def test_a_whole_page_block_does_not_lend_its_text_to_every_region():
    """It must not ATTACH either: a page-wide string is not an account of
    where anything is, and every region would otherwise report it."""
    clusters = _grid(40)
    regions = form_regions(uocr=(_reading("<table>…", 0, 0, 2000, 2000),),
                           clusters=clusters)
    assert all(not r["engine_readings"] for r in regions)


def test_a_printed_line_still_merges_the_clusters_it_sits_on():
    """The merging is the FEATURE -- `SUS304 No1 t8` is one printed line on
    three clusters. Only a reading that spans far more than a line is
    refused."""
    clusters = (_cluster(0, 100, 100), _cluster(1, 140, 100), _cluster(2, 180, 100))
    regions = form_regions(paddle=(_reading("SUS304 No1 t8", 95, 95, 215, 125),),
                           clusters=clusters)
    assert len(regions) == 1
    assert regions[0]["engine_readings"][0]["text"] == "SUS304 No1 t8"


def test_the_cap_is_above_what_a_printed_line_needs():
    """MEASURED across 876 readings on 8 pages: paddle spans at most 2
    clusters and paddle_en at most 3; the harmful uocr blocks start at 7."""
    assert 3 < MAX_CLUSTERS_PER_READING < 7


@pytest.mark.parametrize("dpi,ratio,possible", [
    (200.0, 6.458, True),    # the real 72 mm dimension line on easy p2
    (200.0, 7.874, True),    # exactly 1:1 at 200 dpi
    (200.0, 15.714, False),  # 7 mm bound to a 110 px extension line
    (200.0, 16.571, False),  # and to a 116 px one
    (200.0, 210.5, False),   # what 143-NGN page 2 was returning
    (400.0, 15.0, True),     # the SAME ratio is ordinary at 400 dpi
])
def test_a_drawing_is_drawn_at_one_to_n(dpi, ratio, possible):
    assert (ratio <= ceiling_px_per_mm(dpi)) is possible


def _hspan(x0, x1, y):
    return ((float(x0), float(y)), (float(x1), float(y)))


def _region(rid, x, y, text):
    return {"id": rid, "text": text, "normalized_text": text,
            "bbox": (float(x) - 10, float(y) - 8, float(x) + 10, float(y) + 8)}


def test_an_impossible_pairing_is_not_a_binding():
    """600 px over 10 mm is 60 px/mm -- 7.6x the 1:1 rate. Drop the ceiling
    and it returns, and on the real sheet two such pairings outvoted the one
    correct dimension line."""
    spans = (_hspan(200, 800, 1000),)
    regions = (_region("a", 500, 975, "10"),)
    out = bind(spans, regions, page_shape=(3000, 2000), dpi=200.0)
    assert out["bindings"] == ()
    assert out["px_per_mm"] is None


def test_a_refused_pairing_leaves_the_number_free_to_bind_elsewhere():
    """ONE number within reach of TWO lines: the long one first.

    `bind_spans` walks the spans in order and a number binds once. If the
    refused pairing still marked the number taken, the line it actually
    measures would find nothing left -- so this needs a single region that
    both lines can see, not two regions."""
    long_line = _hspan(200, 3200, 1000)      # 3000 px / 100 mm = 30 px/mm
    real_line = _hspan(200, 800, 1040)       #  600 px / 100 mm =  6 px/mm
    regions = (_region("a", 500, 1020, "100"),)
    out = bind((long_line, real_line), regions, page_shape=(2000, 3400), dpi=200.0)
    assert len(out["bindings"]) == 1, "the number never reached the line it measures"
    assert out["bindings"][0]["span_px"] == pytest.approx(600.0)
    assert out["px_per_mm"] == pytest.approx(6.0, rel=0.01)


def test_the_slack_covers_render_dpi_not_an_enlargement():
    """STATED LIMIT: a sheet drawn 2:1 exceeds this and is refused here; its
    printed 尺度 is the lane for it. The slack must not quietly grow into
    one."""
    assert 1.0 <= SCALE_CEILING_SLACK < 2.0


def test_a_zero_does_not_void_every_binding_on_the_page():
    """ZERO IS NOT A DIMENSION, and dividing by it was a crash that `bind`'s
    own guard turned into silence: one region reading `0` cost the page
    EVERY binding, with nothing recorded.

    MEASURED on `complex_drawing_2`: the page scaled fine while few spans
    were offered and went to no scale at all the moment one more span put a
    `0` within reach."""
    spans = (_hspan(200, 800, 1000), _hspan(200, 800, 1400))
    regions = (_region("zero", 500, 975, "0"), _region("real", 500, 1375, "100"))
    out = bind(spans, regions, page_shape=(3000, 2000), dpi=200.0)
    assert out["px_per_mm"] == pytest.approx(6.0, rel=0.01)
    assert [row["region_id"] for row in out["bindings"]] == ["real"]
