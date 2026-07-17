"""coords.py gate (INGEST-PLAN step 3): conversion math, round-trips, the
ODL flip (incl. rotated-displayed-dims), strict validation — plus the
render-verified overlay fixture proving canonical boxes land on real ink.
"""
from __future__ import annotations

import pytest

from shinrai_ingest.coords import (
    clamp_to_page,
    odl_to_canonical,
    pixels_to_points,
    points_to_pixels,
    validate_bbox,
)
from tests.fixtures.build_fixtures import (
    RECT_CANONICAL,
    RECT_PAGE_H,
    build_rect_pdf,
)
from tests.overlay import assert_overlay_lands, check_golden, draw_overlay, render_page


def test_validate_rejects_garbage():
    for bad in (
        [0, 0, 0],  # wrong arity
        [10, 10, 5, 20],  # x0 >= x1
        [10, 20, 30, 20],  # y0 >= y1
        [-1, 0, 10, 10],  # negative
        [0, 0, float("inf"), 10],  # non-finite
        [0, 0, float("nan"), 10],
    ):
        with pytest.raises(ValueError):
            validate_bbox(bad)


def test_odl_flip_bottom_left_to_top_left():
    # ODL [left, bottom, right, top] on a 100pt-high page
    assert odl_to_canonical([50, 40, 120, 60], 100) == [50.0, 40.0, 120.0, 60.0]
    # asymmetric case: bottom=10..top=30 on a 200pt page → y0=170, y1=190
    assert odl_to_canonical([0, 10, 5, 30], 200) == [0.0, 170.0, 5.0, 190.0]


def test_odl_flip_uses_displayed_height_for_rotated_pages():
    # a /Rotate 90 page with MediaBox 100x200 displays as 200x100 — the
    # caller passes the DISPLAYED height (100), and the flip must use it
    assert odl_to_canonical([20, 30, 80, 70], 100) == [20.0, 30.0, 80.0, 70.0]


def test_pixel_point_round_trip_identity():
    box = [50.0, 40.0, 120.0, 60.0]
    for dpi in (72.0, 150.0, 300.0):
        assert pixels_to_points(points_to_pixels(box, dpi), dpi) == pytest.approx(box)


def test_pixels_to_points_scale():
    # 150 dpi: 1pt = 150/72 px
    assert points_to_pixels([0, 0, 72, 72], 150) == pytest.approx([0, 0, 150, 150])
    assert pixels_to_points([0, 0, 150, 150], 150) == pytest.approx([0, 0, 72, 72])


def test_dpi_must_be_positive():
    with pytest.raises(ValueError):
        points_to_pixels([0, 0, 1, 1], 0)
    with pytest.raises(ValueError):
        pixels_to_points([0, 0, 1, 1], -150)


def test_clamp_to_page():
    assert clamp_to_page([10, 10, 500, 500], 200, 100) == [10.0, 10.0, 200.0, 100.0]


def test_overlay_lands_on_the_fixture_rect():
    """THE §6.1 gate: render the fixture, draw the canonical box, pixel-assert
    it sits on the blue ink. Mutant C (a dropped/inverted flip) fails here."""
    pdf = build_rect_pdf()
    img = render_page(pdf, dpi=150)
    assert_overlay_lands(img, RECT_CANONICAL, target_rgb=(0, 0, 255), dpi=150)

    # the same box pushed through a WRONG convention (bottom-left flip applied
    # to already-canonical coords) must NOT land — proves the test sees coords
    x0, y0, x1, y1 = RECT_CANONICAL
    wrong = [x0, RECT_PAGE_H - y1, x1, RECT_PAGE_H - y0]
    if wrong != RECT_CANONICAL:  # guard against a symmetric fixture
        with pytest.raises(AssertionError):
            assert_overlay_lands(img, wrong, target_rgb=(0, 0, 255), dpi=150)

    check_golden("coords_rect_overlay", draw_overlay(img, [RECT_CANONICAL], dpi=150))
