"""The border a drawing is printed in is not the part drawn inside it.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

MEASURED 2026-09-22 on three real pages, every producer returning the same
region — the sheet border:

    easy_drawing_1 p1   1420 x 2185 px   78 % of the page
    easy_drawing_1 p2   1417 x 2183 px   78 %
    143-NGN-HX     p1   3131 x 2273 px   87 %

`_is_sheet_frame` already existed and already said so, and its docstring
says why it was left as evidence: "REFUSING the frame was tried and
measured: 900-TN-YO p2 improved but p6 COLLAPSED to a 111x33 fragment,
because RETR_EXTERNAL traces the border and everything its ink touches as
ONE contour — refuse it and only crumbs remain." It names the fix it
wanted: "an interior retrieval mode, not a filter".

That is what this is. The frame is ERASED from a copy of the ink and the
producers run again on what is left, and those candidates are ADDED to the
pool rather than replacing it. The frame is still there to be picked, so
the collapse the note describes cannot happen; it is merely outranked when
something better exists.

MEASURED after: easy_drawing_1 p1 offers a 1021 x 946 ring at aspect 1.08,
and the truth file says that sheet's part is 80 x 80. p2 offers 897 x 650.

A HYPOTHESIS THIS KILLED, recorded so it is not tried again: text density
does not separate a title block from a part. On easy_drawing_1 p1 the wide
band holds 45 text components and the PART holds 269 — the part has more,
because every dimension label sits on it.
"""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.outline import (
    PART_FRACTION,
    SHEET_FRAME_MIN_FRACTION,
    measure as outline_measure,
    pick as outline_pick,
)


def _sheet(h=800, w=600, frame=True, part=True):
    """A page with a border near its edges and a square part inside."""
    import cv2

    page = np.full((h, w), 255, dtype=np.uint8)
    if frame:
        cv2.rectangle(page, (20, 20), (w - 20, h - 20), 0, 3)
    if part:
        cv2.rectangle(page, (200, 300), (380, 480), 0, 3)
    return page


def _bbox(ring):
    pts = np.asarray(ring["points"], dtype=float)
    return (pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max())


def _size(ring):
    x0, y0, x1, y1 = _bbox(ring)
    return (round(x1 - x0), round(y1 - y0))


# --- the flag reaches every candidate ---------------------------------------

def test_every_producer_is_tested_for_the_frame():
    """`regionprops` PRE-SCORES, so `_is_sheet_frame` was never applied to
    it — and MEASURED on all three real pages above it is the producer that
    WINS. The flag was absent on exactly the candidate it was about."""
    page = _sheet()
    pools = outline_measure(binary=page, segments=(), learned=(), attention=())
    from drawing_pipeline.geometry import outline as om

    rings = tuple(
        om._with_score(name, item, page.shape)
        for name, items in pools.items()
        for item in items
        if om._is_ring(item)
    )
    assert rings
    assert all(r.get("sheet_frame") is not None for r in rings), \
        "a candidate reached the ranking with no verdict on whether it is the border"
    assert any(r["source"] == "regionprops" and r["sheet_frame"] is True for r in rings)


# --- the interior is retrieved, not the frame refused -----------------------

def test_the_part_inside_the_border_is_offered():
    page = _sheet()
    pools = outline_measure(binary=page, segments=(), learned=(), attention=())
    sizes = {
        _size(item)
        for items in pools.values() for item in items
        if isinstance(item, dict) and item.get("points")
    }
    assert any(150 <= w <= 220 and 150 <= h <= 220 for w, h in sizes), \
        f"the 180x180 part is in no producer's output: {sorted(sizes)}"


def test_the_part_is_picked_over_the_border():
    page = _sheet()
    best = outline_pick(
        outline_measure(binary=page, segments=(), learned=(), attention=()),
        page_shape=page.shape,
    )
    w, h = _size(best)
    assert 150 <= w <= 220 and 150 <= h <= 220, f"picked {w}x{h}, not the part"
    assert best.get("sheet_frame") is not True


def test_the_frame_is_still_in_the_pool():
    """NOT a refusal. The measured reason is in this module's docstring: on
    a page whose part ink TOUCHES the border, removing the border leaves
    crumbs, and a confidently wrong 14x4 mm part is worse than an obviously
    wrong page-sized one."""
    page = _sheet()
    pools = outline_measure(binary=page, segments=(), learned=(), attention=())
    sizes = {
        _size(item)
        for items in pools.values() for item in items
        if isinstance(item, dict) and item.get("points")
    }
    assert any(w > 500 and h > 700 for w, h in sizes), \
        "the border was removed from the pool instead of outranked"


def test_a_page_with_only_a_border_still_picks_it():
    """The collapse guard. Nothing is inside, so the border is the best
    thing available and it must still come back."""
    page = _sheet(part=False)
    best = outline_pick(
        outline_measure(binary=page, segments=(), learned=(), attention=()),
        page_shape=page.shape,
    )
    assert best is not None
    w, h = _size(best)
    assert w > 500 and h > 700


def test_a_page_with_no_border_is_untouched():
    page = _sheet(frame=False)
    best = outline_pick(
        outline_measure(binary=page, segments=(), learned=(), attention=()),
        page_shape=page.shape,
    )
    w, h = _size(best)
    assert 150 <= w <= 220 and 150 <= h <= 220


def test_a_frame_is_already_out_of_the_part_band():
    """A SURVIVING MUTANT: a frame-specific score penalty could be replaced
    by 1.0 and nothing failed. The thresholds are why — a frame is flagged
    at 0.60 of the page and the part band's ceiling is 0.60, so
    `OUT_OF_BAND` has already pushed every frame down. The penalty was
    removed rather than kept as a multiplier that cannot change an
    outcome; the flag's real job is deciding whether `_interior` runs."""
    assert SHEET_FRAME_MIN_FRACTION >= PART_FRACTION[1]


def test_a_big_part_that_does_not_reach_the_edges_is_not_the_border():
    """The other surviving mutant: dropping `_spans_the_sheet` and keeping
    only the area test left the suite green. A large part drawn in the
    middle of a sheet is big, and it is not a border."""
    import cv2

    # 62 % of the page — OVER the frame threshold — but inset from the top
    # edge by more than the margin, so it reaches only three sides. An area
    # test alone calls this the border; the four-edge test does not.
    page = np.full((800, 600), 255, dtype=np.uint8)
    cv2.rectangle(page, (100, 110), (560, 760), 0, 4)
    pools = outline_measure(binary=page, segments=(), learned=(), attention=())
    biggest = max(
        (item for items in pools.values() for item in items if isinstance(item, dict) and item.get("points")),
        key=lambda item: _size(item)[0] * _size(item)[1],
    )
    w, h = _size(biggest)
    assert (w * h) / (600 * 800) >= SHEET_FRAME_MIN_FRACTION,         f"the fixture stopped being big enough to be mistaken for a border ({w}x{h})"
    from drawing_pipeline.geometry import outline as om

    rings = tuple(
        om._with_score(name, item, page.shape)
        for name, items in pools.items()
        for item in items
        if om._is_ring(item)
    )
    assert rings
    assert not any(r["sheet_frame"] for r in rings),         "an inset part was called the sheet border"
    assert pools["interior"] == (), "no border, so no interior pass"


def test_no_page_shape_means_no_interior_pass():
    """Without a page there is no such thing as "near all four edges", so
    the frame cannot be identified and nothing is erased."""
    page = _sheet()
    pools = outline_measure(binary=page, segments=(), learned=(), attention=())
    best = outline_pick(pools, page_shape=None)
    assert best is not None


def test_the_interior_pass_never_raises():
    assert outline_measure(binary=np.zeros((4, 4), dtype=np.uint8), segments=(),
                           learned=(), attention=()) is not None


def test_the_interior_pass_runs_only_for_a_border():
    """A SURVIVING MUTANT: dropping the `is True` so the interior pass
    fires on ANY ring changed nothing, because the earlier fixtures had
    nothing left to find once the ring was erased. Here a small mark
    survives the erase, so an unconditional pass would return it."""
    import cv2

    page = _sheet(frame=False)                 # a part, no border
    cv2.circle(page, (500, 700), 22, 0, 3)     # and a mark elsewhere
    pools = outline_measure(binary=page, segments=(), learned=(), attention=())
    assert pools["interior"] == (),         "the interior pass ran on a page with no border and erased the part"
