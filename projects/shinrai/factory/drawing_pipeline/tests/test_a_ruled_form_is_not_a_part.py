"""A quotation form is a grid of ruled lines. A part is not.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Once the sheet border stopped winning, the next thing to win was the
`部品見積依頼書` header — the quotation form at the top of the sheet, with
its 見積先 / 品名 / 材質 / 数量 / 客先名 rows. It beats the part because the
score rewards how completely a ring fills its own bounding rectangle, and
a table fills one perfectly while a plate with dimension lines around it
does not.

MEASURED 2026-09-22 on `easy_drawing_1` page 1, whose truth is an 80 x 80
plate: the form scores 0.948 and the part 0.672.

TWO SIGNALS THAT DO NOT WORK, recorded so they are not tried again:

  text density — the PART holds more text than the form (269 components
                 against 45), because every dimension label sits on it.
  aspect ratio — a part is not square. `normaldrawing_1`'s plate is
                 1150 x 550.

WHAT DOES WORK is what a form IS: horizontal rules, spanning most of its
width, at several distinct heights. Counted with `spans._runs`, the same
morphology the span lane uses, because a pixel-row sum finds nothing on a
scan with any skew — measured, 0 rules on all three regions that way.

    easy_drawing_1 p1   form 4 rules   part 0
    easy_drawing_1 p2   form 5 rules   part 0
    normaldrawing_2 p1/p2 (handwritten)      0
    143-NGN-HX p1/p2                         0

Zero false positives on every candidate of the six pages held. The two
frames score 5 and 6, which is consistent and harmless — they are already
out of the part band.
"""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.outline import (
    RULED_MIN_LEVELS,
    RULED_PENALTY,
    RULED_SPAN_FRACTION,
    measure as outline_measure,
    pick as outline_pick,
)


def _page(h=1200, w=900):
    return np.full((h, w), 255, dtype=np.uint8)


def _form(page, x0=60, y0=60, x1=840, y1=380, rows=5):
    """A ruled table: a box crossed by full-width rules."""
    import cv2

    cv2.rectangle(page, (x0, y0), (x1, y1), 0, 3)
    for i in range(1, rows):
        y = y0 + round((y1 - y0) * i / rows)
        cv2.line(page, (x0, y), (x1, y), 0, 3)
    return page


def _part(page, x0=250, y0=600, x1=650, y1=1000):
    import cv2

    cv2.rectangle(page, (x0, y0), (x1, y1), 0, 3)
    cv2.circle(page, ((x0 + x1) // 2, (y0 + y1) // 2), 40, 0, 3)
    return page


def _size(ring):
    pts = np.asarray(ring["points"], dtype=float)
    return (round(pts[:, 0].max() - pts[:, 0].min()), round(pts[:, 1].max() - pts[:, 1].min()))


def _rings(pools, shape):
    from drawing_pipeline.geometry import outline as om

    return tuple(
        om._with_score(name, item, shape)
        for name, items in pools.items() for item in items if om._is_ring(item)
    )


# --- the count itself -------------------------------------------------------

def _box(x0, y0, x1, y1):
    return ((float(x0), float(y0)), (float(x1), float(y0)),
            (float(x1), float(y1)), (float(x0), float(y1)))


def test_a_ruled_form_is_counted_and_a_part_is_not():
    """The count itself, asked of the two regions directly. A producer
    offers only its LARGEST ring, so a page holding both never puts both
    in the pool — that is what the interior pass and producer disagreement
    are for on a real sheet, and it is not what this test is about."""
    from drawing_pipeline.geometry.outline import _ruled_levels

    page = _part(_form(_page()))
    assert _ruled_levels(page, _box(60, 60, 840, 380)) >= RULED_MIN_LEVELS
    # Below the floor, not zero: a plain rectangle's own top and bottom
    # edges ARE full-width runs, which is why the floor is three. On the
    # real pages the part measures 0, because its bounding box includes
    # the dimension lines around it so its edges span less of the width.
    assert _ruled_levels(page, _box(250, 600, 650, 1000)) < RULED_MIN_LEVELS


def test_every_candidate_carries_a_count():
    """The gap `sheet_frame` had. A producer that pre-scores must not
    arrive without the verdict that decides against it."""
    page = _part(_form(_page()))
    pools = outline_measure(binary=page, segments=(), learned=(), attention=())
    rings = _rings(pools, page.shape)
    assert rings
    assert all(r.get("ruled_levels") is not None for r in rings)


# --- and it changes the pick ------------------------------------------------

def _ring(x0, y0, x1, y1, score, ruled):
    """A candidate as the producers hand one over, pre-scored."""
    return {
        "points": ((float(x0), float(y0)), (float(x1), float(y0)),
                   (float(x1), float(y1)), (float(x0), float(y1))),
        "score": score, "ruled_levels": ruled, "sheet_frame": False,
    }


#: The pool `easy_drawing_1` page 1 actually produces, measured.
REAL_POOL = {
    "interior": (
        _ring(166, 222, 1563, 756, 0.948, 4),     # the 部品見積依頼書 form
        _ring(326, 812, 1347, 1758, 0.672, 0),    # the 80 x 80 part
    ),
}
REAL_SHAPE = (2339, 1695)


def test_the_part_is_picked_over_the_form():
    """THE RANKING is the unit here, driven by the pool measured off
    `easy_drawing_1` page 1: the form scores 0.948 and the part 0.672, so
    without a penalty the form wins by a wide margin."""
    best = outline_pick(REAL_POOL, page_shape=REAL_SHAPE)
    assert _size(best) == (1021, 946), f"picked {_size(best)} — the form, not the part"
    assert best["ruled_levels"] == 0


def test_without_the_penalty_the_form_would_win():
    """Names the margin the penalty has to overcome, so a later change to
    `RULED_PENALTY` that stops working says so."""
    form, part = REAL_POOL["interior"]
    assert form["score"] > part["score"]
    assert form["score"] * RULED_PENALTY < part["score"]


def test_a_page_of_nothing_but_a_form_still_returns_it():
    """A preference, not a gate — the same rule as `OUT_OF_BAND`. If the
    only thing on the sheet is ruled, it is still the best available."""
    best = outline_pick({"interior": (REAL_POOL["interior"][0],)}, page_shape=REAL_SHAPE)
    assert best is not None
    assert best["ruled_levels"] >= RULED_MIN_LEVELS


def test_the_pick_runs_end_to_end_on_a_drawn_page():
    """And the same thing through the real producers, on a page whose form
    is SMALLER than its part — the arrangement every real page held has,
    and the reason the pool needs no widening."""
    page = _part(_form(_page(), x1=520, y1=300, rows=5), 150, 500, 850, 1150)
    best = outline_pick(
        outline_measure(binary=page, segments=(), learned=(), attention=()),
        page_shape=page.shape,
    )
    w, h = _size(best)
    assert 650 <= w <= 750 and 600 <= h <= 700, f"picked {w}x{h}"


# --- the constants are what the measurement says ----------------------------

def test_the_thresholds_match_what_was_measured():
    assert RULED_MIN_LEVELS == 3
    assert 0.5 <= RULED_SPAN_FRACTION <= 0.9
    assert 0.0 < RULED_PENALTY < 1.0


def test_the_count_never_raises_on_a_tiny_candidate():
    page = _page(40, 40)
    assert outline_measure(binary=page, segments=(), learned=(), attention=()) is not None


# --- two gaps a surviving mutant found -------------------------------------

def test_a_doubled_rule_is_one_rule():
    """A SURVIVING MUTANT: counting RUNS instead of distinct LEVELS left
    everything green. It is not an equivalent mutant — MEASURED on
    `easy_drawing_1` page 2 the form gives **6 runs at 5 levels**, because
    a printed rule traced off a scan arrives as two runs a pixel or two
    apart. Count those separately and a four-row form reads as eight."""
    import cv2

    from drawing_pipeline.geometry.outline import _ruled_levels

    page = _page()
    cv2.rectangle(page, (60, 60), (840, 380), 0, 3)
    for y in (160, 163, 260, 263):          # two rules, each traced twice
        cv2.line(page, (60, y), (840, y), 0, 1)
    assert _ruled_levels(page, _box(60, 60, 840, 380)) <= 4,         "a doubled rule was counted twice"


def test_a_producer_proposes_one_ring():
    """The other surviving mutant, pinned where it lives. Widening this to
    four admits small perfect rectangles — MEASURED on `easy_drawing_1`
    page 1 a 517 x 79 sliver at 0.933 beat the 1021 x 946 part at 0.672.
    The pool does not need widening: on every real page the producers
    already disagree, so the part is offered by one of them."""
    import cv2

    from drawing_pipeline.geometry.outline import MAX_RINGS, _largest

    assert MAX_RINGS == 1
    page = _part(_form(_page()))
    ink = (page < 128).astype(np.uint8)
    contours, _h = cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    assert len(contours) > 1, "the fixture offers only one contour to choose from"
    assert len(_largest(contours, "contour", page.shape)) == 1


def test_a_small_perfect_rectangle_does_not_beat_the_part():
    """A SURVIVING MUTANT: widening the pool back to four rings per
    producer left the suite green, and MEASURED on `easy_drawing_1` page 1
    it makes a 517 x 79 sliver at aspect 6.5 win with 0.933 against the
    part's 0.672 — the `bero` LOGO failure by another door.

    A scale box, a revision stamp and a title cell are all small perfect
    rectangles, and there are always several."""
    import cv2

    page = _part(_page(), 150, 500, 850, 1150)
    for i in range(4):                                 # scale box, stamps, cells
        y = 100 + i * 60
        cv2.rectangle(page, (500, y), (820, y + 40), 0, 3)
    best = outline_pick(
        outline_measure(binary=page, segments=(), learned=(), attention=()),
        page_shape=page.shape,
    )
    w, h = _size(best)
    assert w >= 600 and h >= 600, f"picked {w}x{h} — a small box, not the part"
