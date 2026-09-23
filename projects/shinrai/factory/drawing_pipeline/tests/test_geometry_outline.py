"""§4.3 / 5b — every outline producer always runs; absence is an empty set."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.outline import PRODUCERS, measure


def _thick_rectangle():
    page = np.full((200, 220), 255, dtype=np.uint8)
    page[50:54, 40:161] = 0
    page[146:150, 40:161] = 0
    page[50:150, 40:44] = 0
    page[50:150, 157:161] = 0
    return page


def test_every_producer_always_runs_and_absence_is_an_empty_set():
    """The rule is that no pool is ever a MISSING KEY, not that the pools
    are a particular list.

    This asserted the exact ordered tuple of names, so it failed twice for
    a producer being ADDED rather than for anything being skipped: once for
    `interior` (2026-09-22, the pass that traces inside a detected sheet
    border) and once for `weight` (the thick-ink lane). Neither was the
    defect the test is for. It now asserts the property: every registered
    producer is present, the derived `interior` pass is present, and with
    no pixels every one of them is empty."""
    out = measure(binary=None, segments=())
    assert set(PRODUCERS) <= set(out)
    assert "interior" in out
    assert all(out[name] == () for name in out), out


def test_raster_rectangle_yields_a_closed_outline_vector_stays_empty():
    out = measure(binary=_thick_rectangle(), segments=())
    assert out["vector"] == ()
    assert out["learned"] == ()
    assert out["attention"] == ()
    assert len(out["contour"]) == 1
    item = out["contour"][0]
    pts = np.asarray(item["points"])
    assert item["valid"] is True
    assert item["coverage"] > 0.5
    assert item["closure_px"] < 5.0
    assert pts.shape[0] > 20
    assert pts[:, 0].min() < 50
    assert pts[:, 0].max() > 150
    assert pts[:, 1].min() < 60
    assert pts[:, 1].max() > 140


def test_learned_and_attention_are_empty_without_weights():
    """Missing files are the empty set — not an exception, not gray ink."""
    out = measure(binary=_thick_rectangle(), segments=((0.0, 0.0, 1.0, 1.0),))
    assert out["learned"] == ()
    assert out["attention"] == ()
    assert out["vector"] == ((0.0, 0.0, 1.0, 1.0),)


def _self_intersecting_ring():
    """What `findContours` hands back on real ink: a traced ring that walks
    the outside of every stroke and doubles back on itself."""
    base = [(20.0, 20.0), (180.0, 20.0), (180.0, 140.0), (20.0, 140.0)]
    return tuple(base + [(100.0, 80.0), (60.0, 10.0)])


def test_an_invalid_ring_is_repaired_not_annihilated():
    """MEASURED on a real page: `heavy_ink` (coverage 0.981) and `contour`
    (0.998) both scored EXACTLY 0.000 because the score was multiplied by
    is_valid, leaving a 14-point convex hull to win every page. Restore the
    0/1 gate and this goes red."""
    from shapely.geometry import Polygon

    from drawing_pipeline.geometry.outline import _score

    ring = _self_intersecting_ring()
    assert not Polygon(ring).is_valid, "the fixture must actually be invalid"
    scored = _score(ring, "contour")
    assert scored["valid"] is False, "validity is still recorded as evidence"
    assert scored["score"] > 0.0, "an invalid ring must not be annihilated"
    assert scored["coverage"] > 0.0


def test_a_one_pixel_gap_on_a_large_ring_is_not_a_fifty_percent_penalty():
    """`coverage / (1 + gap_px)` halved the score of a closed 3000 px ring
    for a 1 px endpoint gap — measured: coverage 0.996 scored 0.498."""
    from drawing_pipeline.geometry.outline import _score

    ring = ((0.0, 0.0), (1500.0, 0.0), (1500.0, 900.0), (0.0, 900.0), (0.0, 1.0))
    scored = _score(ring, "contour")
    assert scored["closure_px"] == 1.0
    assert scored["closure_rel"] < 0.001
    assert scored["score"] > 0.9 * scored["coverage"]


def test_every_producer_can_win_the_argmax():
    """§6.0 is a pool with an argmax over it. A producer that always scores
    zero is not in the pool, and `source` then never names it."""
    from drawing_pipeline.geometry.outline import _score, pick

    pools = {
        "contour": (_score(_self_intersecting_ring(), "contour"),),
        "regionprops": (_score(((0.0, 0.0), (10.0, 0.0), (10.0, 4.0), (0.0, 4.0)), "regionprops"),),
    }
    chosen = pick(pools)
    assert chosen is not None
    assert chosen["source"] in {"contour", "regionprops"}
    assert all(item["score"] > 0.0 for items in pools.values() for item in items)


def test_a_page_sized_outline_reports_how_much_of_the_page_it_covers():
    """A drawing's border frame is the largest ink structure on the sheet,
    so every producer returns IT and not the part — measured 79.6% of the
    page on 900-TN-YO p2. Nothing here decides on that; it is recorded so
    the failure is visible instead of silent."""
    page = np.full((400, 500), 255, dtype=np.uint8)
    page[10:14, 10:491] = 0
    page[386:390, 10:491] = 0
    page[10:390, 10:14] = 0
    page[10:390, 487:491] = 0
    out = measure(binary=page, segments=())
    framed = out["contour"][0]
    assert framed["page_fraction"] > 0.8

    small = np.full((400, 500), 255, dtype=np.uint8)
    small[150:250, 200:300] = 0
    part = measure(binary=small, segments=())["contour"][0]
    assert part["page_fraction"] < 0.1


def test_page_fraction_is_none_without_a_page():
    from drawing_pipeline.geometry.outline import _score

    assert _score(((0.0, 0.0), (10.0, 0.0), (10.0, 4.0)), "vector")["page_fraction"] is None


def test_the_sheet_border_is_recorded_as_such():
    """MEASURED on 900-TN-YO p2: the picked outline is the page border,
    79.7% of the sheet. REFUSING it was tried and reverted — p2 improved,
    p6 collapsed to a 111x33 fragment, because RETR_EXTERNAL traces the
    border and every piece of ink touching it as one contour. So it is
    flagged, and §6.3's owner gets the signal without a silent regression."""
    page = np.full((400, 500), 255, dtype=np.uint8)
    page[10:14, 10:491] = 0
    page[386:390, 10:491] = 0
    page[10:390, 10:14] = 0
    page[10:390, 487:491] = 0
    framed = measure(binary=page, segments=())["contour"][0]
    assert framed["sheet_frame"] is True
    assert framed["page_fraction"] > 0.8

    small = np.full((400, 500), 255, dtype=np.uint8)
    small[150:250, 200:300] = 0
    part = measure(binary=small, segments=())["contour"][0]
    assert part["sheet_frame"] is False
