"""The same heavy ink that states the boundary states the bores.

MEASURED 2026-09-12 on 7098-TN. Its three rings give (64.9, 160.0), (64.9, 60.0) and
(284.9, 145.0) at 24.4 mm on a 338 x 210 plate, against a sheet stating `3-φ24.5` at
(65,160) (65,60) (285,145) -- every centre within 0.1 mm. What the reader shipped were a
vision model's (65,100) (118,50) (220,130), two of them outside the part, which is where
`holes_off_plate` came from.

Believing a drawn ring is not free: it could be a washer face, a counterbore edge or a
detail view. So the sheet has to corroborate -- its own `n-φd` must agree on BOTH count
and diameter -- and the positions are the file's while the DIAMETER stays the sheet's,
because a ring is drawn at the hole's edge and reads a fraction small.
"""
from __future__ import annotations

import pytest

from vector_pdf import VectorPage, vector_bores

#: A landscape page: 842 wide, 595 tall. Page FRACTIONS therefore have a different
#: physical scale on each axis, which is the trap these tests exist for.
W_PT, H_PT = 842.0, 595.0
OUTLINE = [(0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)]


def _ring(cx: float, cy: float, d_frac_x: float, n: int = 16):
    """A circle that is ROUND ON THE PAGE: its height in fractions is smaller than its
    width by exactly the page's own aspect, which is what a real one looks like."""
    import math

    rx = d_frac_x / 2.0
    ry = rx * (W_PT / H_PT)
    pts = [(cx + rx * math.cos(2 * math.pi * i / n),
            cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]
    return [(*a, *b) for a, b in zip(pts, pts[1:] + pts[:1])]


def _page(rings, *, weights=(9.0, 5.0)):
    heavy, thin = weights
    segs, ws = [], []
    for a, b in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1]):
        segs.append((*a, *b)); ws.append(heavy)
    for ring in rings:
        for s in ring:
            segs.append(s); ws.append(heavy)
    # a thin centreline through the middle: talking about the part, not part of it
    segs.append((0.5, 0.1, 0.5, 0.9)); ws.append(thin)
    return VectorPage(width_pt=W_PT, height_pt=H_PT, segments=segs, widths=ws)


def test_the_bores_are_found() -> None:
    page = _page([_ring(0.35, 0.35, 0.04), _ring(0.35, 0.65, 0.04), _ring(0.65, 0.5, 0.04)])
    got = vector_bores(page, OUTLINE)
    assert len(got) == 3, got


def test_roundness_is_physical_not_normalised() -> None:
    """THE TRAP. On this page a true circle measures 0.71 wide for its height in page
    fractions. Judging the shape in fractions rejects every real bore as an ellipse."""
    page = _page([_ring(0.5, 0.5, 0.04)])
    assert len(vector_bores(page, OUTLINE)) == 1, "a round hole must survive"


def test_something_genuinely_elongated_is_not_a_bore() -> None:
    slot = [(0.40, 0.50, 0.60, 0.50), (0.60, 0.50, 0.60, 0.52),
            (0.60, 0.52, 0.40, 0.52), (0.40, 0.52, 0.40, 0.50)]
    assert vector_bores(_page([slot]), OUTLINE) == []


def test_the_part_itself_is_not_a_bore() -> None:
    """The outline is heavy ink and closed too; it is the thing the bores are in."""
    got = vector_bores(_page([]), OUTLINE)
    assert got == [], got


def test_thin_ink_is_never_a_bore() -> None:
    """Dimension circles, centre marks and detail bubbles are drawn thin."""
    ring = _ring(0.5, 0.5, 0.04)
    segs, ws = [], []
    for a, b in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1]):
        segs.append((*a, *b)); ws.append(9.0)
    for s in ring:
        segs.append(s); ws.append(5.0)
    page = VectorPage(width_pt=W_PT, height_pt=H_PT, segments=segs, widths=ws)
    assert vector_bores(page, OUTLINE) == []


def test_a_sheet_with_one_pen_weight_states_nothing() -> None:
    page = _page([_ring(0.5, 0.5, 0.04)], weights=(5.0, 5.0))
    assert vector_bores(page, OUTLINE) == []


def test_without_an_outline_there_is_no_inside() -> None:
    assert vector_bores(_page([_ring(0.5, 0.5, 0.04)]), None) == []


def test_the_order_is_stable() -> None:
    """Down the page then across, so a trace diff means a real change."""
    rings = [_ring(0.65, 0.5, 0.04), _ring(0.35, 0.35, 0.04), _ring(0.35, 0.65, 0.04)]
    got = vector_bores(_page(rings), OUTLINE)
    assert got == sorted(got, key=lambda b: (round(b[1], 4), round(b[0], 4)))
