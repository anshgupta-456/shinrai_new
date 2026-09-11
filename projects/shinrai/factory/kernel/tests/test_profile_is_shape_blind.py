"""The profile path must not know what an L is.

A first attempt at the notched blank DID build its outline from label names
(`Top/Bottom/Left Section`) and was deleted: it describes exactly ONE topology, and the
next customer drawing is a T, a trapezoid, a hexagon, or a blank notched at both ends. A
reader that recognises named shapes only ever reads the shapes someone already named.

`profile_to_mm` therefore takes a MEASURED contour and fits it to the READ extent, and
knows nothing else. These tests feed it shapes it has never been told about and check
that each one survives with its corners, its area and its extent intact — which is the
only way to show generality rather than assert it.
"""
from __future__ import annotations

import pytest

from factory_kernel.ir_from_constraints import profile_to_mm


def _area(points: list[list[float]]) -> float:
    n = len(points)
    return abs(sum(
        points[i][0] * points[(i + 1) % n][1] - points[(i + 1) % n][0] * points[i][1]
        for i in range(n)
    )) / 2.0


# Page-normalised contours, as `detect_part_outline` returns them. None is an L.
SHAPES = {
    "T_shape": [
        (0.30, 0.10), (0.70, 0.10), (0.70, 0.40), (0.90, 0.40),
        (0.90, 0.60), (0.10, 0.60), (0.10, 0.40), (0.30, 0.40),
    ],
    "trapezoid": [(0.20, 0.20), (0.80, 0.20), (0.65, 0.70), (0.35, 0.70)],
    "hexagon": [
        (0.50, 0.10), (0.85, 0.30), (0.85, 0.70),
        (0.50, 0.90), (0.15, 0.70), (0.15, 0.30),
    ],
    "two_notches": [
        (0.20, 0.20), (0.40, 0.20), (0.40, 0.35), (0.60, 0.35),
        (0.60, 0.20), (0.80, 0.20), (0.80, 0.80), (0.20, 0.80),
    ],
    "plain_rect": [(0.10, 0.10), (0.90, 0.10), (0.90, 0.50), (0.10, 0.50)],
}


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_every_corner_survives(name: str) -> None:
    pts = profile_to_mm(SHAPES[name], 300.0, 120.0)
    assert len(pts) == len(SHAPES[name]), name


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_the_extent_is_exactly_what_was_read(name: str) -> None:
    """Whatever the shape, it is as wide and as tall as the dimensions say."""
    pts = profile_to_mm(SHAPES[name], 300.0, 120.0)
    assert (min(p[0] for p in pts), max(p[0] for p in pts)) == (0.0, 300.0), name
    assert (min(p[1] for p in pts), max(p[1] for p in pts)) == (0.0, 120.0), name


@pytest.mark.parametrize("name", ["T_shape", "trapezoid", "hexagon", "two_notches"])
def test_a_non_rectangular_part_is_not_its_bounding_box(name: str) -> None:
    """The reason the polygon path exists: the box overstates the material."""
    pts = profile_to_mm(SHAPES[name], 300.0, 120.0)
    assert _area(pts) < 300.0 * 120.0, name


def test_a_rectangle_keeps_its_full_area() -> None:
    """Generality must not cost the simple case."""
    pts = profile_to_mm(SHAPES["plain_rect"], 300.0, 120.0)
    assert abs(_area(pts) - 300.0 * 120.0) < 1e-6


def test_the_shape_is_preserved_not_normalised_away() -> None:
    """Relative proportions survive the fit: a T keeps its stem, a trapezoid its taper."""
    t = profile_to_mm(SHAPES["T_shape"], 300.0, 120.0)
    xs = sorted({round(p[0], 3) for p in t})
    # four distinct x stations: stem sides and flange sides
    assert len(xs) == 4, xs
    trap = profile_to_mm(SHAPES["trapezoid"], 300.0, 120.0)
    # The page's y=0.20 edge is the HIGHEST on the sheet, so after the flip it is the
    # profile's y=120 edge — and on this trapezoid that is the wide one.
    wide = [p for p in trap if p[1] == 120.0]
    narrow = [p for p in trap if p[1] == 0.0]
    wide_span = max(p[0] for p in wide) - min(p[0] for p in wide)
    narrow_span = max(p[0] for p in narrow) - min(p[0] for p in narrow)
    assert wide_span > narrow_span, "the taper must survive"


def test_area_ratio_is_independent_of_the_extent_it_is_fitted_to() -> None:
    """Scale-invariance: the same contour in a different part size is the same shape."""
    small = profile_to_mm(SHAPES["two_notches"], 100.0, 100.0)
    large = profile_to_mm(SHAPES["two_notches"], 2000.0, 900.0)
    r_small = _area(small) / (100.0 * 100.0)
    r_large = _area(large) / (2000.0 * 900.0)
    # `profile_to_mm` rounds to 3 decimal places, so the ratios agree to about 1e-5,
    # not exactly. The point is that the SHAPE does not change with the part size.
    assert abs(r_small - r_large) < 1e-4
