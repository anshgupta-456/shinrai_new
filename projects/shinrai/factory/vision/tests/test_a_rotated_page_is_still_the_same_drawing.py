"""A rotated sheet is the same drawing; its coordinates have to say so.

MEASURED 2026-09-12 on 7098-TN. The page is `/Rotate 270` with a box of 595 x 842,
and `page.get_size()` reports the ROTATED size, 842 x 595. The objects, though, come
back in the page's own box -- so every y became `(595 - py) / 595` with py running up
to 842, and the part's own bounding box landed at y = -0.158: above the top of the
page. All thirty-two ink components failed as noise, the lane fell back to that
impossible box, and a reader was left to guess an outline the file states exactly as
634 segments. It guessed a two-section staircase for a plate whose whole point is a
diagonal.

Not one sheet: ks225 and 074-NAM are 270, thirteen HX drawings are 90, three are 180.

The property these tests hold is the one that broke -- a point inside the page maps
inside the page, whatever the rotation -- plus the corner bookkeeping that makes the
mapping a rotation rather than an arbitrary shuffle.
"""
from __future__ import annotations

import pytest

from vector_pdf import normalised_point

W0, H0 = 595.0, 842.0          # 7098-TN's own box: portrait A4
ROTATIONS = (0, 90, 180, 270)


def _corners() -> list[tuple[float, float]]:
    return [(0.0, 0.0), (W0, 0.0), (W0, H0), (0.0, H0)]


@pytest.mark.parametrize("rotation", ROTATIONS)
def test_the_page_stays_on_the_page(rotation: int) -> None:
    """THE BUG, stated directly. Nothing inside the sheet may land outside it."""
    for x in (0.0, W0 / 3, W0 / 2, W0):
        for y in (0.0, H0 / 3, H0 / 2, H0):
            nx, ny = normalised_point(x, y, W0, H0, rotation)
            assert 0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0, (rotation, x, y, nx, ny)


@pytest.mark.parametrize("rotation", ROTATIONS)
def test_the_four_corners_stay_four_corners(rotation: int) -> None:
    """A rotation permutes the corners; it never collapses or duplicates one."""
    got = {normalised_point(x, y, W0, H0, rotation) for x, y in _corners()}
    assert got == {(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)}, (rotation, got)


def test_an_unrotated_page_is_untouched() -> None:
    """The behaviour every non-rotated sheet in the corpus already relies on."""
    assert normalised_point(0.0, H0, W0, H0) == (0.0, 0.0), "top-left"
    assert normalised_point(W0, 0.0, W0, H0) == (1.0, 1.0), "bottom-right"
    assert normalised_point(W0 / 2, H0 / 2, W0, H0) == (0.5, 0.5)


def test_the_centre_is_the_centre_whatever_the_rotation() -> None:
    for rotation in ROTATIONS:
        assert normalised_point(W0 / 2, H0 / 2, W0, H0, rotation) == (0.5, 0.5), rotation


def test_the_tn_sheet_is_the_right_way_up() -> None:
    """`/Rotate 270` is 90 counter-clockwise: the page's own TOP edge becomes the LEFT
    edge of what the operator sees. Measured against the drawing -- the reading it
    produces has the plate's 338 x 210 aspect, where the broken frame gave 0.59."""
    left_edge_x, _ = normalised_point(0.0, H0, W0, H0, 270)
    assert left_edge_x == 0.0
    # A landscape run along the page's own long axis reads as a horizontal run.
    ax, ay = normalised_point(W0 / 2, 0.0, W0, H0, 270)
    bx, by = normalised_point(W0 / 2, H0, W0, H0, 270)
    assert ay == by, "same y: it is horizontal once displayed"
    assert abs(bx - ax) == pytest.approx(1.0), "and it spans the displayed width"


@pytest.mark.parametrize("rotation", (360, 450, -90))
def test_rotation_is_read_modulo_a_turn(rotation: int) -> None:
    """pdfium may hand back any multiple of 90; a full turn is no turn."""
    plain = normalised_point(123.0, 456.0, W0, H0, rotation % 360)
    assert normalised_point(123.0, 456.0, W0, H0, rotation) == plain
