"""§6.3 — the outline is the ring the THICK lines draw.

A part outline is drawn hollow, and on a scan it is BROKEN, so the area its
contour encloses is the area of the STROKE: measured on easy_drawing_1 page
2, the 72x54 plate's thick component holds 3460 ink pixels inside a 477x360
box, coverage 0.020. Every solid ink blob scores ~1.0 by the same measure --
the sheet frame 0.997 -- so `coverage` does not rank parts against parts at
all. It ranks hollow against solid, and prefers solid.

That is why the pick was the region a VIEW occupies rather than the part:
1021x946 px where the part is 535x566, and 897x650 where it is 477x360.

These fixtures are built the way the real pages are: a part outline in thick
ink, with a GAP in it, surrounded by thin dimension lines that connect it to
everything else on the sheet.
"""
from __future__ import annotations

import numpy as np
import pytest

from drawing_pipeline.geometry import outline as om
from drawing_pipeline.geometry.outline import measure, pick

PAGE = (600, 800)          # h, w -- floor is 0.025 * 600 = 15 px
PART = (200, 220, 360, 420)  # y0, x0, y1, x1  -> 200 x 160
THICK = 4
THIN = 1


def _sheet(*, gap=8, thin=True, part=PART, thickness=THICK):
    """A thick part outline with a break in it, plus thin dimension lines.

    The gap matters: it is what makes the traced contour double back along
    the stroke instead of enclosing the rectangle, which is the whole reason
    `coverage` cannot see a real part.
    """
    page = np.full(PAGE, 255, dtype=np.uint8)
    y0, x0, y1, x1 = part
    page[y0:y0 + thickness, x0:x1] = 0
    page[y1 - thickness:y1, x0:x1] = 0
    page[y0:y1, x0:x0 + thickness] = 0
    page[y0:y1, x1 - thickness:x1] = 0
    # the break, in the top edge
    mid = (x0 + x1) // 2
    page[y0:y0 + thickness, mid:mid + gap] = 255
    if thin:
        # dimension lines drawn well outside the part, in thin ink, reaching
        # the corners of the sheet the way extension lines do
        page[120:120 + THIN, 120:700] = 0
        page[500:500 + THIN, 120:700] = 0
        page[120:500, 120:120 + THIN] = 0
        page[120:500, 700:700 + THIN] = 0
        page[y0:y0 + THIN, 120:x0] = 0
        page[y1:y1 + THIN, x1:700] = 0
    return page


def _pools(page, **kw):
    return measure(binary=page, segments=(), learned=(), attention=(), **kw)


def _wh(ring):
    x0, y0, x1, y1 = om._corners(ring["points"])
    return (round(x1 - x0), round(y1 - y0))


def _is_the_part(ring, want=(200, 160)):
    """Within a couple of pixels: a traced contour runs through pixel
    CENTRES, so a 200 px box comes back 199 wide."""
    wide, tall = _wh(ring)
    return abs(wide - want[0]) <= 2 and abs(tall - want[1]) <= 2


def test_the_thick_lane_offers_the_part_that_coverage_cannot_see():
    """The premise of everything below: the ring IS in the pool and its
    `coverage` is near zero, so no ink-fill ranking could ever pick it."""
    pools = _pools(_sheet())
    thick = pools["weight"]
    assert thick, "the thick-ink lane offered nothing"
    part = min(thick, key=lambda r: abs(_wh(r)[0] - 200) + abs(_wh(r)[1] - 160))
    assert _is_the_part(part), _wh(part)
    assert part["coverage"] < 0.25, (
        f"fixture is not hollow enough to be the real case: {part['coverage']}"
    )


def test_the_part_beats_the_region_the_view_occupies():
    """The measured failure, in miniature. Remove the thick lane from
    `PRODUCERS`, or stop preferring it in `pick`, and this goes red."""
    page = _sheet()
    chosen = pick(_pools(page), PAGE)
    assert chosen["source"] == "weight"
    assert _is_the_part(chosen), _wh(chosen)

    without = {k: v for k, v in _pools(page).items() if k != "weight"}
    assert not _is_the_part(pick(without, PAGE)), (
        "the fixture must actually be one the old ranking gets wrong"
    )


def test_a_page_drawn_at_one_weight_offers_no_thick_evidence():
    """THICK MEANS NOTHING WITHOUT THIN TO BE THICKER THAN.

    MEASURED: normaldrawing_1's thin mask is 0.001 of its ink, and the lane
    offered one ring -- a bundle of angle leaders -- which would have been
    preferred over the 1150x551 saddle plate. Raise `MIN_THIN_SHARE` above
    the real pages' 0.061 and the corpus regresses; drop it to 0.0 and this
    goes red."""
    pools = _pools(_sheet(thin=False))
    assert pools["weight"] == ()
    assert pick(pools, PAGE) is not None, "a page must still get an outline"


def test_a_ring_that_holds_another_part_is_a_border_not_a_part():
    """MEASURED on the two-up 143-NGN page 2: its half-page borders arrive
    at page fraction 0.414 and 0.409, inside the part band and below the
    sheet-frame threshold, and they are the LARGEST thick rings there."""
    page = np.full(PAGE, 255, dtype=np.uint8)
    page[100:104, 100:500] = 0
    page[396:400, 100:500] = 0
    page[100:400, 100:104] = 0
    page[100:400, 496:500] = 0            # the border, 400 x 300
    # BROKEN, the way the real two-up borders are. An intact border encloses
    # its contents, and `RETR_EXTERNAL` then never offers them -- see
    # `_thick_contours`, where that trade was measured.
    page[100:104, 280:300] = 255
    for x0 in (150, 330):                  # two parts inside it
        page[180:184, x0:x0 + 120] = 0
        page[316:320, x0:x0 + 120] = 0
        page[180:320, x0:x0 + 4] = 0
        page[180:320, x0 + 116:x0 + 120] = 0
    page[60:61, 60:740] = 0                # thin ink, so the lane runs
    page[540:541, 60:740] = 0
    rings = tuple(om._with_score(n, i, PAGE)
                  for n, items in _pools(page).items() for i in items if om._is_ring(i))
    parts = om._part_outlines(rings)
    assert parts, "the inner parts must still qualify"
    assert all(not _is_the_part(r, (400, 300)) for r in parts), "the border qualified"


def _ring(x1, y1, *, frac, ruled=0, x0=0.0, y0=0.0):
    return {"points": ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), "source": "weight",
            "page_fraction": frac, "ruled_levels": ruled, "sheet_frame": False}


def test_a_ring_that_fills_the_sheet_is_not_a_part():
    """Confirmed parts sit at 0.015-0.076 of their sheet; the confirmed
    non-parts at 0.409-0.546 -- the two halves of a two-up sheet and a
    full-height scan band on normaldrawing_1.

    The fraction here is 0.45 ON PURPOSE. `PART_FRACTION`'s own ceiling is
    0.60, so a fixture above that is refused by the band that was already
    there and proves nothing about this guard: at 0.64 the mutant
    `PART_OF_SHEET_MAX = 1.0` survived."""
    assert om._plausible(0.45) == 1.0, "the old band must NOT be what refuses this"
    assert om._part_outlines((_ring(600.0, 480.0, frac=0.45),)) == ()
    assert om._part_outlines((_ring(200.0, 160.0, frac=0.05),)) != ()


def test_a_ruled_form_is_not_a_part_however_thick_its_rules_are():
    """A title block is drawn in the same heavy ink a part outline is, so
    the thick lane offers it and nothing about its WEIGHT rules it out.
    MEASURED on easy_drawing_1: the title block reads 4 and 5 rule levels
    against 1 and 2 for the plates on the same sheets."""
    form = _ring(400.0, 300.0, frac=0.12, ruled=4)
    plate = _ring(1200.0, 1100.0, frac=0.05, ruled=1, x0=1000.0, y0=900.0)
    assert om._part_outlines((form, plate)) == (plate,)


@pytest.mark.parametrize("box,ok", [
    ((0.0, 0.0, 200.0, 160.0), True),    # aspect 1.25 -- a drawn view
    ((0.0, 0.0, 1284.0, 159.0), False),  # 8.08 -- the 669-KS form table
    ((0.0, 0.0, 641.0, 95.0), False),    # 6.75 -- a line of handwriting
    ((0.0, 0.0, 159.0, 745.0), True),    # 4.69 -- the narrowest real view
])
def test_a_drawn_view_is_not_a_strip(box, ok):
    assert om._proportionate(box) is ok


def test_a_speck_is_not_corroborated_by_the_region_the_ink_fills():
    """Every confirmed-right pick covers 0.14-0.32 of what the old ranking
    chose; the two confirmed-wrong ones covered 0.021 and 0.029 -- a crumb
    on a dense CAD sheet and a line of handwriting. Drop
    `MIN_SHARE_OF_INK_REGION` to 0.0 and both come back."""
    reference = {"points": ((0.0, 0.0), (1000.0, 0.0), (1000.0, 800.0), (0.0, 800.0))}
    speck = {"points": ((10.0, 10.0), (110.0, 10.0), (110.0, 90.0), (10.0, 90.0))}
    big = {"points": ((10.0, 10.0), (510.0, 10.0), (510.0, 410.0), (10.0, 410.0))}
    assert om._corroborated(speck, reference) is False
    assert om._corroborated(big, reference) is True
    assert om._corroborated(speck, None) is True, "no second opinion: allow"


def test_the_thick_lane_reads_the_ink_before_the_text_mask():
    """MEASURED on easy_drawing_1 page 1: the 80x80 plate's thick ring is
    535x566 on the raw ink and 535x190 on the masked ink, because the mask
    paints over the box text was found in and a dimension number is written
    ACROSS the edge it measures."""
    page = _sheet()
    masked = page.copy()
    # a mask box painted over a number written across BOTH side edges: the
    # ring stops being one component and falls apart into pieces
    masked[270:290, PART[1]:PART[1] + THICK] = 255
    masked[270:290, PART[3] - THICK:PART[3]] = 255
    raw_pool = measure(binary=masked, segments=(), raw=page)["weight"]
    masked_pool = measure(binary=masked, segments=(), raw=None)["weight"]
    assert any(_is_the_part(r) for r in raw_pool), [_wh(r) for r in raw_pool]
    assert not any(_is_the_part(r) for r in masked_pool), (
        "the fixture must actually be broken by the mask"
    )


def test_the_stroke_width_is_asked_at_the_page_s_own_resolution():
    """`THICK_MM` is millimetres. At an assumed 200 dpi on a finer scan the
    kernel is smaller than the thin strokes and the filter stops filtering."""
    page = _sheet()
    assert measure(binary=page, segments=(), dpi=200.0)["weight"]
    # far too coarse a kernel for this fixture: nothing survives as thick
    assert measure(binary=page, segments=(), dpi=2000.0)["weight"] == ()


def test_without_thick_evidence_the_ranking_is_the_one_it_always_was():
    """14 of the 26 corpus pages are unchanged by this lane. A page it
    cannot speak for must land exactly where it did before."""
    page = _sheet(thin=False)
    pools = _pools(page)
    before = pick({k: v for k, v in pools.items() if k != "weight"}, PAGE)
    assert _wh(pick(pools, PAGE)) == _wh(before)
