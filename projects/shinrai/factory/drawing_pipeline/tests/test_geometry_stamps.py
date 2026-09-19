"""§6.5 — a 印鑑 is a circle. It is named as a class, and never deleted."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry import FUNCTIONS, call
from drawing_pipeline.geometry.stamps import STAMP_RADIUS_PX, measure

H, W = 600, 800


def _page():
    return np.full((H, W, 3), 255, dtype=np.uint8)


def _ring(page, center, radius, colour, thickness=5):
    yy, xx = np.ogrid[:H, :W]
    dist = np.hypot(xx - center[0], yy - center[1])
    band = (dist >= radius - thickness) & (dist <= radius + thickness)
    page[band] = colour
    return page


def _hole(hole_id, center, radius):
    return {"id": hole_id, "center": center, "radius_px": float(radius), "kind": "circle"}


STAMP_R = float(np.mean(STAMP_RADIUS_PX))


def test_the_module_is_a_named_function():
    assert "stamps.measure" in FUNCTIONS
    assert call("stamps.measure") == ()


def test_a_red_hanko_in_the_signature_field_is_flagged():
    page = _ring(_page(), (650.0, 480.0), STAMP_R, (220, 30, 30))
    found = measure((_hole("h1", (650.0, 480.0), STAMP_R),), rgb=page)
    assert len(found) == 1
    assert found[0]["id"] == "h1"
    assert found[0]["type"] == "stamp_candidate"
    assert found[0]["position_zone"] == "corner_zone"
    assert found[0]["diameter_class"] == "stamp_range"
    assert found[0]["red_fraction"] > 0.5
    assert found[0]["score"] == 3


def test_a_drilled_hole_mid_field_is_not_a_stamp():
    """Black ink, mid-field, hole-sized: none of the three signals fire."""
    page = _ring(_page(), (300.0, 250.0), 30.0, (0, 0, 0))
    assert measure((_hole("h1", (300.0, 250.0), 30.0),), rgb=page) == ()


def test_size_alone_does_not_convict_and_colour_alone_does_not_either():
    """Two signals are required, so a stamp-sized BLACK bore mid-field
    survives, and so does a small red correction mark mid-field."""
    big_black = _ring(_page(), (300.0, 250.0), STAMP_R, (0, 0, 0))
    assert measure((_hole("h1", (300.0, 250.0), STAMP_R),), rgb=big_black) == ()
    small_red = _ring(_page(), (300.0, 250.0), 20.0, (220, 30, 30))
    assert measure((_hole("h1", (300.0, 250.0), 20.0),), rgb=small_red) == ()


def test_a_flagged_hole_is_never_removed_from_the_pool():
    """This module tags; it does not delete. A wrongly-flagged real hole
    stays reachable by every consumer that ignores the flag."""
    page = _ring(_page(), (650.0, 480.0), STAMP_R, (220, 30, 30))
    holes = (_hole("h1", (650.0, 480.0), STAMP_R), _hole("h2", (300.0, 250.0), 30.0))
    found = measure(holes, rgb=page)
    assert tuple(hole["id"] for hole in holes) == ("h1", "h2")
    assert all("stamp_candidate" not in hole for hole in holes)
    assert tuple(item["id"] for item in found) == ("h1",)


def test_no_colour_channel_is_the_empty_set_not_a_guess():
    holes = (_hole("h1", (650.0, 480.0), STAMP_R),)
    assert measure(holes, rgb=None) == ()
    assert measure((), rgb=_page()) == ()


def test_the_stamp_size_band_is_15_to_25_mm_at_the_fixed_render_dpi():
    lo, hi = STAMP_RADIUS_PX
    assert abs(lo * 2 / (200.0 / 25.4) - 15.0) < 1e-6
    assert abs(hi * 2 / (200.0 / 25.4) - 25.0) < 1e-6


def test_a_real_page_worth_of_circles_is_tractable():
    """MEASURED: `holes.py` returns 2963 circles on one real page, and
    building the ring's distance field over the WHOLE PAGE for each of
    them cost 175 s — 46% of the entire Stage 3 budget. The ring lives in
    the circle's own bbox; only circles that already have one cheap signal
    are looked at in colour at all."""
    import time

    rng = np.random.default_rng(5)
    page = _page()
    holes = tuple(
        _hole(f"h{i}", (float(rng.uniform(0, W)), float(rng.uniform(0, H))), float(rng.uniform(2, 90)))
        for i in range(3000)
    )
    started = time.perf_counter()
    found = measure(holes, rgb=page)
    took = time.perf_counter() - started
    assert took < 10.0, f"stamps took {took:.1f}s on a real page's worth of circles"
    assert isinstance(found, tuple)


def test_an_unmeasured_colour_is_none_not_zero():
    """A circle that is neither stamp-sized nor in the signature field is
    never looked at in colour. Reporting 0.0 there would be a measurement
    that never happened."""
    from drawing_pipeline.geometry.stamps import _evidence

    page = _page()
    record = _evidence(_hole("h1", (300.0, 250.0), 30.0), page, np.asarray(page).shape)
    assert record["red_fraction"] is None
    assert record["stamp_candidate"] is False


def test_size_and_position_without_red_never_convict():
    """MEASURED on 452-KS-452 page 1: with any two of three sufficient this
    module returned 132 candidates on one sheet, every one
    (corner_zone, stamp_range) with red_fraction exactly 0.000. A 朱肉 seal
    is red. Make colour optional again and this goes red."""
    page = _ring(_page(), (650.0, 480.0), STAMP_R, (0, 0, 0))
    found = measure((_hole("h1", (650.0, 480.0), STAMP_R),), rgb=page)
    assert found == ()


def test_red_plus_one_corroborating_signal_convicts():
    page = _ring(_page(), (650.0, 480.0), STAMP_R, (220, 30, 30))
    found = measure((_hole("h1", (650.0, 480.0), STAMP_R),), rgb=page)
    assert len(found) == 1
    assert found[0]["red_ink"] is True
