"""§4.2 2e — page → crop → page is identity within 1 px."""
from __future__ import annotations

import pytest

from drawing_pipeline.ocr.coords import MAP, round_trip, round_trip_rotated, to_page


def test_round_trip_is_identity_under_every_upscale() -> None:
    box = (100.0, 50.0, 180.0, 90.0)
    origin = (80.0, 40.0)
    for upscale in (1, 2, 3, 4):
        back = round_trip(box, origin=origin, upscale=upscale)
        assert max(abs(a - b) for a, b in zip(back, box, strict=True)) < 1.0


def test_crop_space_maps_back_by_origin_and_upscale() -> None:
    # crop pixels of a ×3 tight crop whose origin on the page is (10, 20)
    crop_box = (0.0, 0.0, 30.0, 15.0)
    page_box = to_page(crop_box, space="crop", origin=(10.0, 20.0), upscale=3)
    assert page_box == (10.0, 20.0, 20.0, 25.0)


def test_page_space_is_left_alone() -> None:
    box = (4.0, 8.0, 12.0, 16.0)
    assert to_page(box, space="page", origin=(99.0, 99.0), upscale=4) == box


def test_spaces_are_named_functions() -> None:
    assert tuple(MAP) == ("page", "crop")
    with pytest.raises(KeyError):
        to_page((0.0, 0.0, 1.0, 1.0), space="guess", origin=(0.0, 0.0), upscale=1)


def test_rotated_quad_round_trips_within_one_px() -> None:
    """A rotation is inverted on the polygon. Rotating the AABB is the wrong map."""
    quad = ((100.0, 50.0), (180.0, 50.0), (180.0, 90.0), (100.0, 90.0))
    origin = (80.0, 40.0)
    crop_size = (300.0, 150.0)
    for degrees in (-2.0, 2.0, 0.0):
        back = round_trip_rotated(
            quad, origin=origin, upscale=3, degrees=degrees, crop_size=crop_size
        )
        err = max(
            max(abs(a - b) for a, b in zip(p, q, strict=True))
            for p, q in zip(back, quad, strict=True)
        )
        assert err < 1.0, (degrees, err, back)
