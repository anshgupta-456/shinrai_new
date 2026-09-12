"""A drawing says which lines are the PART by how heavily it draws them.

MEASURED 2026-09-12 on 7098-TN, a 338 x 210 plate with a diagonal corner and a 10 mm
taper. The file states that outline exactly -- 245 path objects, 634 segments -- and the
lane returned a bounding box instead, so a reader downstream was left to guess a shape
the drawing already contains. It guessed a two-section staircase.

Cycle-finding cannot fix that, and it is worth being precise about why: the extension
lines below the plate drop from its own bottom corners to the dimension line and close
a rectangle AGAINST that bottom edge. The dimension run is a genuine cycle sharing real
vertices with the part. Pruning dangling ink leaves it standing; taking the largest
cycle picks it over the plate, because it is larger.

What separates them is on the page. JIS draws the visible outline thick and draws
dimension lines, extension lines, centrelines and leaders thin -- on this sheet, nine
objects at width 9.0 against 236 at 5.0. The raster lane already reads a sheet this way
(`ink_faces`: "the outline = the face the THICK lines enclose"); a vector PDF simply
states it, so nothing has to be inferred. Take the heavy ink and the plate chains into
exactly the six vertices the drawing dimensions.

A sheet that draws everything in one weight has not made the distinction, and then the
whole page is read exactly as before -- ngn and RK01 in the corpus are such sheets, and
they must not move.
"""
from __future__ import annotations

import pytest

from vector_pdf import VectorPage, thick_segments, vector_outline

THICK, THIN = 9.0, 5.0
#: A plate, drawn thick. Origin top-left, y down -- the frame `norm` produces.
PLATE = [(0.2, 0.2, 0.8, 0.2), (0.8, 0.2, 0.8, 0.6),
         (0.8, 0.6, 0.2, 0.6), (0.2, 0.6, 0.2, 0.2)]
#: Its overall dimension, drawn thin: two extension lines dropped from the plate's OWN
#: bottom corners, and the dimension line between them. Closes a cycle on the part.
DIMENSION = [(0.2, 0.6, 0.2, 0.75), (0.2, 0.75, 0.8, 0.75), (0.8, 0.75, 0.8, 0.6)]


def _page(*, weights: bool = True) -> VectorPage:
    segs = PLATE + DIMENSION
    ws = ([THICK] * len(PLATE) + [THIN] * len(DIMENSION)) if weights else []
    return VectorPage(width_pt=842.0, height_pt=595.0, segments=list(segs), widths=list(ws))


# ── which ink is the part ──────────────────────────────────────────────────────────

def test_the_heavy_ink_is_picked_out() -> None:
    got = thick_segments(_page().segments, _page().widths)
    assert got == [0, 1, 2, 3], got


@pytest.mark.parametrize("widths", [[], [THICK] * 7, [THICK, THIN]])
def test_a_sheet_that_makes_no_distinction_is_left_whole(widths) -> None:
    """No widths, one weight, or a count that does not line up: read everything."""
    assert thick_segments(_page().segments, widths) is None


def test_weights_too_close_together_were_not_meant() -> None:
    """0.5 against 0.55 is a rounding of the same pen, not a statement about the part."""
    segs = _page().segments
    assert thick_segments(segs, [0.55] * 4 + [0.5] * 3) is None
    assert thick_segments(segs, [0.9] * 4 + [0.5] * 3) == [0, 1, 2, 3]


# ── what it does to the outline ────────────────────────────────────────────────────

def test_the_dimension_run_is_not_the_part() -> None:
    """THE BUG. Read every line and the tallest closed shape on the page is the plate
    welded to its own dimension run -- 0.2 to 0.75 rather than 0.2 to 0.6."""
    bbox, polygon, notes = vector_outline(_page(weights=False))
    assert "outline_bbox_fallback" in notes, notes
    assert bbox[3] == pytest.approx(0.75), "it swallowed the dimension line"


def test_the_heavy_ink_gives_the_real_outline() -> None:
    bbox, polygon, notes = vector_outline(_page())
    assert any(n.startswith("thick_ink=") for n in notes), notes
    assert "outline_bbox_fallback" not in notes, notes
    assert len(polygon) == 4, polygon
    assert bbox[3] == pytest.approx(0.6), "the plate stops where the plate stops"
    assert {(round(x, 3), round(y, 3)) for x, y in polygon} == {
        (0.2, 0.2), (0.8, 0.2), (0.8, 0.6), (0.2, 0.6)}


def test_a_single_weight_page_is_unchanged() -> None:
    """ngn and RK01 draw everything in one weight. They must read exactly as before."""
    one = VectorPage(width_pt=842.0, height_pt=595.0,
                     segments=PLATE + DIMENSION, widths=[THIN] * 7)
    assert vector_outline(one) == vector_outline(_page(weights=False))


def test_heavy_ink_that_resolves_to_nothing_falls_back() -> None:
    """A stray heavy tick and a thin part: the heavy ink is not an outline, so the
    reading is the whole page rather than the tick."""
    segs = PLATE + [(0.90, 0.90, 0.91, 0.91)]
    page = VectorPage(width_pt=842.0, height_pt=595.0,
                      segments=segs, widths=[THIN] * 4 + [THICK])
    bbox, polygon, notes = vector_outline(page)
    assert polygon is not None
    assert bbox[0] == pytest.approx(0.2), "it read the plate, not the tick"
