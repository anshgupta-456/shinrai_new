"""§6.3 — every outline producer always runs; Shapely scores; argmax picks.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Missing vector ink, missing weights, missing encoder: empty tuple, never a
skipped key and never a gray-ink fallback. A later fit owns any number taken
from the polyline.

`pick` is that argmax with ONE exception, and the exception is the point of
`_part_outlines`: a ring the THICK-ink lane offered, that survives its
priors, wins outright. It has to be outright, because the score cannot rank
it -- `coverage` is an ink FILL and a part outline is hollow and, on a scan,
broken, so every real part measures 0.015-0.029 and every solid blob ~1.0.
The score separates hollow from solid and prefers solid, which is backwards.
When the thick lane offers nothing that survives, this is the ranking it
always was.
"""
from __future__ import annotations


def _nothing(_payload=None):
    return ()


SHEET_FRAME_MIN_FRACTION = 0.6
SHEET_MARGIN_FRACTION = 0.12


def _spans_the_sheet(pts, page_shape):
    """A drawing's border frame runs near all four page edges. MEASURED on
    900-TN-YO p2: the largest ink structure is 2937x2121 on a 3278x2385
    page — 79.7% of it, solidity 0.01 — and it is the BORDER, not the
    part. Every outline producer returned it, so `parts.assign` was seeded
    with the sheet."""
    import numpy as np

    h, w = page_shape[:2]
    mx, my = float(w) * SHEET_MARGIN_FRACTION, float(h) * SHEET_MARGIN_FRACTION
    return (
        float(np.min(pts[:, 0])) <= mx
        and float(np.max(pts[:, 0])) >= float(w) - mx
        and float(np.min(pts[:, 1])) <= my
        and float(np.max(pts[:, 1])) >= float(h) - my
    )


def _frame_flag(pts, page_shape):
    import numpy as np

    h, w = page_shape[:2]
    fraction = float(np.ptp(pts[:, 0]) * np.ptp(pts[:, 1])) / max(float(h) * float(w), 1e-9)
    return bool(fraction >= SHEET_FRAME_MIN_FRACTION and _spans_the_sheet(pts, page_shape))


_FRAME = {True: _frame_flag, False: lambda _p, _s: None}


def _is_sheet_frame(pts, page_shape):
    """EVIDENCE, not a refusal. REFUSING the frame was tried and measured:
    900-TN-YO p2 improved (79.6% of the page -> 11.3%, the actual view) but
    p6 COLLAPSED to a 111x33 fragment, because `RETR_EXTERNAL` traces the
    border and everything its ink touches as ONE contour — refuse it and
    only crumbs remain. A confidently wrong 14x4 mm part is worse than an
    obviously wrong page-sized one, so this is recorded and left to §6.3's
    owner, who needs an interior retrieval mode, not a filter."""
    return _FRAME[page_shape is not None](pts, page_shape)


def _extent_fraction(coords, page_shape):
    import numpy as np

    pts = np.asarray(coords, dtype=float)
    h, w = page_shape[:2]
    return round(
        float(np.ptp(pts[:, 0]) * np.ptp(pts[:, 1])) / max(float(h) * float(w), 1e-9), 4
    )


_FRACTION = {True: _extent_fraction, False: lambda _c, _s: None}


def _page_fraction(coords, page_shape):
    return _FRACTION[page_shape is not None](coords, page_shape)


def _biggest(fixed):
    return max(fixed.geoms, key=lambda part: part.area)


_LARGEST = {True: _biggest, False: lambda fixed: fixed}


def _repair(poly):
    """A traced ink contour self-intersects — it walks the OUTSIDE of every
    stroke and doubles back — so `is_valid` is False for the producers that
    carry the real geometry. `buffer(0)` is Shapely's own idiom for that.

    MEASURED on a real page: `heavy_ink` (coverage 0.981) and `contour`
    (0.998) were both multiplied to EXACTLY ZERO by an is_valid gate, so
    the pool §6.0 describes was in practice a single producer and `source`
    was always `regionprops`. Validity is evidence, recorded; it is not a
    gate. (It is also not what was choosing the wrong region — all four
    producers return the same extent on these pages.)"""
    fixed = poly.buffer(0)
    return _LARGEST[fixed.geom_type == "MultiPolygon"](fixed)


_USABLE = {True: lambda poly: poly, False: _repair}


def _perimeter(simple):
    usable = simple.geom_type == "Polygon" and not simple.is_empty
    return {True: lambda g: float(g.exterior.length), False: lambda _g: 1.0}[usable](simple)


def _score(pts, producer="contour", page_shape=None):
    from shapely.geometry import Point, Polygon

    coords = tuple((float(x), float(y)) for x, y in pts)
    poly = Polygon(coords)
    valid = bool(poly.is_valid and not poly.is_empty)
    simple = _USABLE[valid](poly).simplify(1.0)
    mrr = simple.minimum_rotated_rectangle
    gap = float(Point(coords[0]).distance(Point(coords[-1])))
    area = float(simple.area)
    mrr_area = float(mrr.area)
    coverage = area / max(mrr_area, 1e-9)
    # Closure is RELATIVE to the ring. In pixels, a 1 px gap on a 3000 px
    # part halved the score (measured: contour 0.996 coverage -> 0.498),
    # which is a scale dependence nothing in §6.3 asks for.
    closure = gap / max(_perimeter(simple), 1e-9)
    return {
        "points": coords,
        "valid": valid,
        # EVIDENCE, not a decision. A drawing's border frame is the largest
        # ink structure on the sheet, so every producer here returns IT and
        # not the part: measured 79.6% of the page on 900-TN-YO p2, where a
        # part would be a fraction of that. Recorded so the ledger can show
        # it; §6.3 has no producer that tells a frame from a part yet.
        "page_fraction": _page_fraction(coords, page_shape),
        "closure_px": gap,
        "closure_rel": closure,
        "coverage": coverage,
        "producer": producer,
        "source": producer,
        "score": coverage / (1.0 + closure),
    }


#: How many rings a contour producer may propose. ONE, and a measurement
#: of my own making is why.
#:
#: Proposing only the largest IS a ranking decision made inside a producer,
#: and §6.3's own sentence is "producers run; Shapely scores; argmax
#: picks" — so widening it to four looked obviously right. MEASURED on
#: `easy_drawing_1` page 1 it was obviously wrong: the extra rings are
#: small PERFECT rectangles, and the winner became a 517 x 79 sliver at
#: aspect 6.5 scoring 0.933, beating the 1021 x 946 part at 0.672. That is
#: the failure `PART_FRACTION` already records — "too small: 596-BIN chose
#: the `bero` anvil LOGO at page_fraction 0.0019" — returning by a
#: different door, because a sliver at fraction 0.0103 is inside the band.
#:
#: The pool does not need widening. On every real page held, the part is
#: already offered, because the producers disagree: `regionprops` returns
#: the form and `contour`/`heavy_ink` return the part. Ranking them
#: correctly is enough, and that is `RULED_PENALTY`'s job.
MAX_RINGS = 1


def _largest(contours, producer="contour", page_shape=None):
    import cv2

    ranked = sorted(contours, key=cv2.contourArea, reverse=True)[:MAX_RINGS]
    return tuple(
        {**_score(pts, producer, page_shape), "sheet_frame": _is_sheet_frame(pts, page_shape)}
        for item in ranked
        for pts in (item.reshape(-1, 2).astype(float),)
        if len(pts) >= 3
    )


def _from_ink(binary, producer="contour"):
    import cv2
    import numpy as np

    ink = (np.asarray(binary) < 128).astype(np.uint8)
    contours, _hier = cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    return {True: lambda: _largest(contours, producer, ink.shape), False: _nothing}[
        len(contours) > 0
    ]()


def _contour(binary):
    return {True: lambda: _from_ink(binary, "contour"), False: _nothing}[binary is not None]()


def _heavy_ink(binary):
    import cv2
    import numpy as np

    ink = (np.asarray(binary) < 128).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    thick = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, kernel)
    contours, _hier = cv2.findContours(thick, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    return {True: lambda: _largest(contours, "heavy_ink", ink.shape), False: _nothing}[
        len(contours) > 0
    ]()


def _heavy(binary):
    return {True: lambda: _heavy_ink(binary), False: _nothing}[binary is not None]()


def _regionprops_ring(binary):
    import numpy as np
    from shapely.geometry import MultiPoint
    from skimage.measure import label, regionprops

    ink = np.asarray(binary) < 128
    props = tuple(regionprops(label(ink)))
    return {True: lambda: _hull(max(props, key=lambda item: item.area), ink.shape), False: _nothing}[
        len(props) > 0
    ]()


def _hull(chosen, page_shape=None):
    import numpy as np
    from shapely.geometry import MultiPoint

    pts = np.column_stack((chosen.coords[:, 1], chosen.coords[:, 0])).astype(float)
    hull = MultiPoint([(float(x), float(y)) for x, y in pts]).convex_hull
    ring = tuple(hull.exterior.coords)
    return (_score(ring, "regionprops", page_shape),)


def _regionprops(binary):
    return {True: lambda: _regionprops_ring(binary), False: _nothing}[binary is not None]()


#: THE OUTLINE IS THE RING THE THICK LINES DRAW.
#:
#: JIS draws a part outline thick and a dimension line thin, so the ink a
#: ring is drawn in says what the ring IS. This is what the deleted reader
#: did (`ink_faces.py`: "the outline = the face the THICK lines enclose"),
#: and without it the only rings on offer are traced from ALL the ink, so
#: the best answer available is the region a VIEW occupies: MEASURED on
#: easy_drawing_1 the pick was 1021x946 px where the part is 535x566, and
#: 897x650 where it is 477x360, because the dimension lines drawn around a
#: part are inside the blob that contains it.
#:
#: Ranked BY BOUNDING BOX, never by area. A part outline is hollow, and on
#: a scan it is BROKEN, so `cv2.contourArea` measures the STROKE: MEASURED
#: on page 2 the 72x54 plate's thick component holds 3460 ink pixels inside
#: a 477x360 box, and a flood fill of its own traversal leaks straight out
#: through the break. Rank this pool by area and the part falls out of its
#: own pool -- which is exactly what happened the first time this was
#: tried, and is why the note below records a 517x60 sliver winning.
#:
#: Offering several is safe because the pool is SMALL: 9 components at
#: least 60x60 px on easy_drawing_1 page 1, 5 on page 2, 11 on the two-up
#: 143-NGN page 2.
WEIGHT_RINGS = 12
#: Below this share of the page's short side is a glyph, a tapped circle or
#: an arrowhead. RELATIVE, because the pages are not one size: the corpus
#: holds 1695x2339 and 3425x2385 and 7306x5189, and a flat 60 px floor
#: means three different things across them.
WEIGHT_MIN_FRACTION = 0.025
#: The resolution to assume when a caller does not say. `spans` owns the
#: stroke width that matters (`THICK_MM`); this module only asks it the
#: question, and it must ask at the page's OWN resolution -- a fixed 200
#: turns the filter into a no-op on a finer scan. MEASURED on
#: normaldrawing_1, a 7306x5189 page at about 440 dpi: at an assumed 200
#: the kernel is 3 px where a 0.35 mm stroke is 6, so nothing is removed,
#: every dimension line survives as "thick", and the pick was a bundle of
#: angle leaders rather than the 1150x551 saddle plate.
ASSUMED_DPI = 200.0


#: THICK MEANS NOTHING WITHOUT THIN TO BE THICKER THAN.
#:
#: `spans.MIN_THIN_LINES` already records the phenomenon -- "on a fax with
#: no line-weight hierarchy there is nothing left in [the thin mask] ...
#: normaldrawing_1's thin mask is 0.00 % of the page". On such a page the
#: thick mask is simply ALL the ink, so this lane is not a filter and its
#: rings are not evidence about the part.
#:
#: MEASURED across all 26 pages held, as the share of ink that is NOT
#: thick: 0.001 on the two single-weight pages (normaldrawing_1 and the
#: same drawing filed as 023-NAM) and 0.061 to 0.436 on the other 24. This
#: sits in that gap. Withheld, the lane offered one ring on
#: normaldrawing_1 -- a bundle of angle leaders -- and it would have been
#: preferred over the 1150x551 saddle plate the page is about.
MIN_THIN_SHARE = 0.05


def _has_hierarchy(ink, thick):
    inked = int((ink > 0).sum())
    return bool(inked > 0 and 1.0 - int((thick > 0).sum()) / inked >= MIN_THIN_SHARE)


def _thick_contours(binary, dpi):
    """OUTERMOST thick contours. Connected components were tried instead and
    MEASURED WORSE, so the narrower pool is deliberate.

    The argument for components is real: `RETR_EXTERNAL` cannot see a part
    drawn inside an INTACT border, so on such a page the part is never
    offered. (`RETR_LIST` is not the alternative -- it returns each ring's
    inner wall too, and a ring's inner wall is slightly smaller than its
    outer, so every ring would "hold" itself and disqualify itself.)

    But the pages pay for the wider pool. Components let fragments in on
    dense multi-view sheets: on 900-TN-YO pages 2 to 5 the pick moved off
    the view and onto a piece of one -- p2 went to a 346x525 box across the
    side elevation, where the note in `_is_sheet_frame` calls the 1040x847
    it had "the actual view".

    And the case components were for does not arise here: the borders that
    made `_holds_a_part` necessary, on the two-up 143-NGN page 2, are
    BROKEN, so they enclose nothing and their contents are outermost
    contours in their own right. Containment is a test on bounding boxes,
    so the rule still fires on exactly the pages that need it.
    """
    import cv2

    from drawing_pipeline.geometry.spans import THICK_MM, _ink, _thick

    kernel = max(2, int(round(THICK_MM * dpi / 25.4)))
    thick = _thick(binary, kernel)
    floor = max(8, int(round(WEIGHT_MIN_FRACTION * min(binary.shape[:2]))))
    found, _hier = cv2.findContours(thick, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    return _HIERARCHY[_has_hierarchy(_ink(binary), thick)](found, floor)


def _sized_contours(found, floor):
    import cv2

    return tuple(
        (w * h, item)
        for item in found
        for _x, _y, w, h in (cv2.boundingRect(item),)
        if len(item) >= 3 and w >= floor and h >= floor
    )


_HIERARCHY = {True: _sized_contours, False: lambda _found, _floor: ()}


def _weight_rings(binary, dpi):
    import numpy as np

    ink = np.asarray(binary)
    ranked = sorted(_thick_contours(ink, dpi), key=lambda pair: -pair[0])[:WEIGHT_RINGS]
    return tuple(
        {**_score(pts, "weight", ink.shape), "sheet_frame": _is_sheet_frame(pts, ink.shape)}
        for _area, item in ranked
        for pts in (item.reshape(-1, 2).astype(float),)
    )


def _safe_weight(binary, dpi):
    try:
        return _weight_rings(binary, dpi)
    except Exception:  # a lane that cannot run offers nothing, never a failure
        return ()


def _weight(payload):
    binary, dpi = payload
    return {True: lambda: _safe_weight(binary, dpi), False: _nothing}[binary is not None]()


def _vector(segments):
    return tuple(segments)


def _passthrough(payload):
    return tuple(payload or ())


#: A JIS LINE-WEIGHT PRODUCER WAS REJECTED ON 2026-09-22 AND ADMITTED THE
#: SAME DAY. Both readings were right about what they measured; the first
#: one measured the wrong thing, and the note is kept because the mistake
#: is easy to repeat.
#:
#: The rejection simulated the producer THROUGH `_score` and found its
#: best-scoring ring on easy_drawing_1 page 1 was a 517x60 sliver at
#: 0.942, beating the 1021x946 pick at 0.672 — and concluded that
#: `coverage` rewards a ring that is nearly a LINE.
#:
#: That conclusion was half the truth. `coverage` is an INK FILL, and a
#: part outline is hollow, so the measure cannot see a part at all:
#: MEASURED across easy_drawing_1, every real outline fills 0.015-0.029 of
#: its own box (the 72x54 plate 0.020, the 80x80 plate 0.029) while every
#: SOLID blob fills ~1.0 (the sheet frame 0.997). `coverage` does not rank
#: parts against parts — it ranks hollow against solid, and prefers solid.
#: So the sliver did not beat the part because it was thin. It beat it
#: because BOTH were hollow, and the ranking was reading noise.
#:
#: Which is why the pool is ranked by bounding box and picked by
#: `_part_outlines` below, on priors that do not ask about ink fill, and
#: not by `_score`.
PRODUCERS = {
    "vector": _vector,
    "heavy_ink": _heavy,
    "contour": _contour,
    "regionprops": _regionprops,
    "weight": _weight,
    "learned": _passthrough,
    "attention": _passthrough,
}


#: How wide a stroke to wipe when erasing the border, in pixels. Wide
#: enough for a printed frame line and its ticks; MEASURED across 5, 11
#: and 21 px on easy_drawing_1 the revealed part moved by 16 px, so this
#: is not a sensitive number.
FRAME_WIPE_PX = 11


def _erase(binary, ring):
    import cv2
    import numpy as np

    pts = np.asarray(ring, dtype=np.int32).reshape(-1, 1, 2)
    mask = np.zeros(np.asarray(binary).shape[:2], dtype=np.uint8)
    cv2.polylines(mask, [pts], True, 255, FRAME_WIPE_PX)
    out = np.asarray(binary).copy()
    out[mask > 0] = 255
    return out


def _frames_in(pools, page_shape):
    return tuple(
        item
        for items in pools.values() for item in items
        if _is_ring(item) and _frame_of(item, item["points"], page_shape) is True
    )


def _interior(binary, pools, page_shape):
    """Trace again with the border wiped off a COPY of the ink.

    The mode `_is_sheet_frame`'s note asks for. Additive: the frame stays
    in the pool, so the collapse that note measured cannot happen — the
    interior merely outranks it when it finds something."""
    frames = _frames_in(pools, page_shape)
    return _INTERIOR[len(frames) > 0 and binary is not None](binary, frames)


def _trace_interior(binary, frames):
    widest = max(frames, key=lambda item: len(item["points"]))
    cleaned = _erase(binary, widest["points"])
    return tuple(
        {**item, "producer": "interior"}
        for name in ("heavy_ink", "contour", "regionprops")
        for item in PRODUCERS[name](cleaned)
    )


def _safe_interior(binary, frames):
    try:
        return _trace_interior(binary, frames)
    except Exception:  # a pass that cannot run adds nothing, never a failure
        return ()


_INTERIOR = {True: _safe_interior, False: lambda _b, _f: ()}


def measure(binary=None, segments=(), *, learned=(), attention=(), dpi=ASSUMED_DPI, raw=None):
    """`raw` is the ink BEFORE the text mask, and only the thick lane reads it.

    Masking text is right for the lanes that would otherwise read a glyph
    counter as a hole, and WRONG for an outline: the mask paints over the
    boxes text was found in, and on a drawing a dimension number is written
    ACROSS the edge it measures. MEASURED on easy_drawing_1 page 1 the
    80x80 plate's thick ring is 535x566 on the raw ink and 535x190 on the
    masked ink -- cut into pieces, with the largest surviving fragment
    keeping the right width and a third of the height.

    The thick lane does not need the mask: a glyph stroke is thin, so
    `_thick` drops it, and anything small enough to be a character is under
    `WEIGHT_MIN_FRACTION`. Every other producer reads `binary` as before."""
    payloads = {
        "vector": segments,
        "heavy_ink": binary,
        "contour": binary,
        "regionprops": binary,
        "weight": ({True: raw, False: binary}[raw is not None], dpi or ASSUMED_DPI),
        "learned": learned,
        "attention": attention,
    }
    pools = {name: PRODUCERS[name](payloads[name]) for name in PRODUCERS}
    shape = _shape_of(binary)
    whole = {**pools, "interior": _interior(binary, pools, shape)}
    # Stamped HERE, where the ink is: `_with_score` never sees the page, and
    # stamping inside each producer is how `sheet_frame` came to be missing
    # on `regionprops` — the one that wins.
    return _STAMP[binary is not None](whole, binary)


def _stamp_rules(pools, binary):
    return {
        name: tuple(
            {**item, "ruled_levels": _ruled_levels(binary, item["points"])}
            if _is_ring(item) else item
            for item in items
        )
        for name, items in pools.items()
    }


_STAMP = {True: _stamp_rules, False: lambda pools, _b: pools}


def _np_shape(binary):
    import numpy as np

    return np.asarray(binary).shape


_SHAPE = {True: _np_shape, False: lambda _b: None}


def _shape_of(binary):
    return _SHAPE[binary is not None](binary)


def _is_ring(item):
    return isinstance(item, dict) and len(item.get("points") or ()) >= 3


#: A part occupies a plausible share of the sheet it is drawn on. Outside
#: this band a candidate is something else, and the two things it is are the
#: two failures this ranking had:
#:
#:   too small — 596-BIN chose the `bero` anvil LOGO at page_fraction 0.0019
#:   too large — "a drawing's border frame is the largest ink structure on
#:               the sheet", measured at 0.796 on 900-TN-YO p2
#:
#: `coverage / (1 + closure)` is scale-free, so it could see neither. The
#: fraction was already computed on every candidate and simply never ranked
#: on — the source calls it "EVIDENCE, not a decision", which was the right
#: call when nothing could tell a frame from a part and is not any more.
PART_FRACTION = (0.004, 0.60)

#: A PREFERENCE, not a gate. An implausible candidate is pushed down, never
#: removed: if every ring on the page is out of band one of them is still the
#: best guess available, and a part we are unsure of beats no part at all.
OUT_OF_BAND = 0.15


def _plausible(fraction):
    return _BAND[fraction is None](fraction)


def _in_band(fraction):
    low, high = PART_FRACTION
    return {True: 1.0, False: OUT_OF_BAND}[low <= fraction <= high]


_BAND = {True: lambda _f: 1.0, False: _in_band}


def _fraction_of(scored, points, page_shape):
    """The prior may not depend on whether a producer happened to pre-score.

    `_with_score` skips `_score` entirely for an item that already carries a
    `score`, so for those producers `page_fraction` was absent and the
    plausibility multiplier silently became 1.0 — a no-op exactly where it was
    needed. MEASURED on 596-BIN: the masked page offers the real plate at
    frac 0.0193, and a one-pixel-tall vector rule from the PDF footer beat it
    because that rule is perfectly rectangular and carried no fraction."""
    given = scored.get("page_fraction")
    return _FRACTION_OF[given is None and page_shape is not None](given, points, page_shape)


_FRACTION_OF = {
    True: lambda _g, points, shape: _page_fraction(points, shape),
    False: lambda given, _p, _s: given,
}


def _frame_of(scored, points, page_shape):
    """The verdict may not depend on whether a producer pre-scored.

    Same gap as `_fraction_of`, one field along: `_largest` stamps
    `sheet_frame` but `_hull` does not, so `regionprops` reached the
    ranking with no verdict at all — and MEASURED on easy_drawing_1 p1/p2
    and 143-NGN-HX p1, `regionprops` is the producer that WINS. The flag
    was missing on exactly the candidate it was about."""
    import numpy as np

    given = scored.get("sheet_frame")
    return _FRAME_OF[given is None and page_shape is not None](
        given, np.asarray(points, dtype=float), page_shape
    )


_FRAME_OF = {
    True: lambda _g, pts, shape: _is_sheet_frame(pts, shape),
    False: lambda given, _p, _s: given,
}

#: A ruled FORM is not a part. Once the border stopped winning, the thing
#: that won was the `部品見積依頼書` quotation table at the top of the sheet
#: — it beats the part because `coverage` rewards a ring that fills its own
#: rectangle, and a table fills one perfectly while a plate surrounded by
#: dimension lines does not.
#:
#: MEASURED 2026-09-22 across every candidate on six real pages:
#:
#:     easy_drawing_1 p1   form 4 rules   part 0   (truth: an 80x80 plate)
#:     easy_drawing_1 p2   form 5 rules   part 0
#:     normaldrawing_2 p1/p2 (handwritten)         0
#:     143-NGN-HX p1/p2                            0
#:
#: Zero false positives. Counted with `spans._runs`, the same morphology
#: the span lane uses: a pixel-row sum finds NOTHING on a scan with any
#: skew, measured at 0 rules on all three regions that way.
#:
#: THREE, because a plain rectangle offers its own top and bottom edge as
#: full-width runs and two is not a table.
RULED_MIN_LEVELS = 3
#: How much of a candidate's width a rule must span to be one of its rules.
RULED_SPAN_FRACTION = 0.7
#: Rules within this many pixels of each other are one rule, not two.
#:
#: CLUSTERED BY GAP, not by integer division into buckets. `y // 6` splits
#: two runs 3 px apart whenever they straddle a bucket boundary — 160 and
#: 163 land in 26 and 27 — so a doubled rule counted twice half the time,
#: depending only on where it happened to sit on the page.
RULED_LEVEL_PX = 6
#: A PREFERENCE, not a gate, exactly like `OUT_OF_BAND`: a sheet whose only
#: content is ruled still has to return something. Unlike the frame
#: penalty below, this one is NOT redundant — the form measured above sits
#: at page fraction 0.188, comfortably inside the part band, so nothing
#: else demotes it.
RULED_PENALTY = 0.25


def _ruled_levels(binary, points):
    """How many full-width horizontal rules cross this candidate."""
    try:
        return _count_rules(binary, points)
    except Exception:  # a count that cannot run accuses nobody
        return 0


def _count_rules(binary, points):
    import numpy as np

    from drawing_pipeline.geometry.spans import _ink, _runs

    page = np.asarray(binary)
    pts = np.asarray(points, dtype=float)
    x0, y0 = max(int(pts[:, 0].min()), 0), max(int(pts[:, 1].min()), 0)
    x1 = min(int(pts[:, 0].max()), page.shape[1])
    y1 = min(int(pts[:, 1].max()), page.shape[0])
    return _RULES[x1 - x0 >= 24 and y1 - y0 >= 24](page[y0:y1, x0:x1], x1 - x0)


def _rules_in(crop, width):
    from drawing_pipeline.geometry.spans import _ink, _runs

    runs = _runs(_ink(crop), horizontal=True,
                 min_len=max(8, int(RULED_SPAN_FRACTION * width)))
    return _levels(sorted((r[1] + r[3]) / 2.0 for r in runs))


def _levels(ys):
    """How many distinct heights, merging anything within RULED_LEVEL_PX."""
    gaps = tuple(b for a, b in zip(ys, ys[1:]) if b - a > RULED_LEVEL_PX)
    return _LEVELS[len(ys) > 0](gaps)


_LEVELS = {True: lambda gaps: len(gaps) + 1, False: lambda _gaps: 0}


_RULES = {True: _rules_in, False: lambda _c, _w: 0}


def _ruled_weight(levels):
    return {True: RULED_PENALTY, False: 1.0}[(levels or 0) >= RULED_MIN_LEVELS]


#: NO SEPARATE FRAME PENALTY, and a surviving mutant is why. Replacing
#: the weight with a constant 1.0 changed NOTHING in the suite, and the
#: thresholds say it never could: a candidate is flagged a frame at
#: `SHEET_FRAME_MIN_FRACTION` 0.60 of the page and `PART_FRACTION`'s
#: ceiling is 0.60, so `OUT_OF_BAND` has already pushed every frame down
#: before any frame-specific rule is consulted. A second multiplier that
#: cannot change an outcome is the registered-but-unreachable pattern this
#: tree keeps a ledger of, so it is not here. What the flag DOES drive is
#: `_interior`: it decides whether the second pass runs at all.


def _with_score(name, item, page_shape=None):
    scored = item if "score" in item else _score(item["points"], item.get("producer") or name, page_shape)
    fraction = _fraction_of(scored, item["points"], page_shape)
    frame = _frame_of(scored, item["points"], page_shape)
    return {
        **scored,
        "page_fraction": fraction,
        "sheet_frame": frame,
        "ruled_levels": item.get("ruled_levels", scored.get("ruled_levels", 0)),
        "plausibility": _plausible(fraction),
        "score": scored["score"] * _plausible(fraction)
        * _ruled_weight(item.get("ruled_levels", scored.get("ruled_levels", 0))),
        "shape_score": scored["score"],
        "source": item.get("producer") or item.get("source") or name,
    }


def _best(rings):
    return max(rings, key=lambda item: item["score"])


_PICK = {True: _best, False: lambda _rings: None}


#: A RING THAT HOLDS ANOTHER PART-SIZED THICK RING IS NOT A PART.
#:
#: MEASURED on 143-260302-5738-NGN-HX page 2, a two-up sheet: its two
#: half-page borders arrive as thick rings at page fraction 0.414 and
#: 0.409. Both sit INSIDE `PART_FRACTION`'s band and far below
#: `SHEET_FRAME_MIN_FRACTION`, so neither existing prior can see them, and
#: they are the two LARGEST thick rings on the page — so "the biggest
#: thick ring is the part" would answer a sheet of six parts with a page
#: border.
#:
#: What separates them from a part is what they hold: one border holds
#: three part-sized rings and the other five, while every real part on that
#: sheet holds none. A part outline encloses its own HOLES, and a hole is
#: not part-sized: the 80x80 plate on easy_drawing_1 page 1 holds a 71x77
#: tapped circle at page fraction 0.0014, under `PART_FRACTION`'s floor,
#: so it is not counted and the plate stays a part.
#: A PART IS DRAWN WITH ROOM AROUND IT FOR THE NUMBERS THAT DESCRIBE IT.
#:
#: `PART_FRACTION`'s ceiling of 0.60 is the one a BLOB has to clear, and it
#: is far too generous for a ring the thick lane offers, because the things
#: that outsize a part in thick ink are page furniture: a two-up border, a
#: scan band, a frame that falls just under `SHEET_FRAME_MIN_FRACTION`.
#:
#: MEASURED across every page held, on the candidates whose identity was
#: confirmed by eye:
#:     PARTS      0.0761 0.0431 0.0234 0.0232 0.0226 0.0204 0.0155 0.0146
#:     NOT PARTS  0.5459 (a full-height band at the page origin)
#:                0.4137 0.4087 (the two halves of a two-up sheet)
#: The gap is 0.076 to 0.409 with nothing in it, so this sits in the middle
#: of a void rather than on a boundary -- and it is a CEILING only. No
#: floor is set here: nothing measured justifies one.
PART_OF_SHEET_MAX = 0.25


def _corners(points):
    import numpy as np

    pts = np.asarray(points, dtype=float)
    return (float(pts[:, 0].min()), float(pts[:, 1].min()),
            float(pts[:, 0].max()), float(pts[:, 1].max()))


def _holds(outer, inner):
    """Strictly larger, so two producers' copies of one ring never hold
    each other and neither is disqualified by its own twin."""
    ox0, oy0, ox1, oy1 = outer
    ix0, iy0, ix1, iy1 = inner
    return bool(
        ox0 <= ix0 and oy0 <= iy0 and ox1 >= ix1 and oy1 >= iy1
        and (ix1 - ix0) * (iy1 - iy0) < (ox1 - ox0) * (oy1 - oy0)
    )


def _holds_a_part(ring, thick):
    box = _corners(ring["points"])
    return any(
        _holds(box, _corners(other["points"]))
        for other in thick
        if other is not ring and _plausible(other.get("page_fraction")) == 1.0
    )


#: A PART IS A LARGE SHARE OF THE REGION THE INK OCCUPIES, NOT A SPECK IN IT.
#:
#: The thick lane is allowed to overrule the old ranking outright, so it has
#: to be corroborated by it. The old ranking's ring is the region the
#: drawing's ink fills; a part outline is a big fraction of that, because
#: the rest of the region is the dimensions describing the part.
#:
#: MEASURED as the new pick's box over the old pick's box, on every page
#: where the two differ and I confirmed the answer by eye:
#:     RIGHT  0.31 0.29 0.27 (the plates) 0.32 0.14 (a view, a sketch)
#:     WRONG  0.029 (a line of HANDWRITING on 590-MH, thick because a pen
#:                   stroke is thick, and the thick lane reads the ink
#:                   BEFORE the text mask so nothing else removes it)
#:            0.021 (a crumb on 900-TN-YO p1, a dense CAD sheet where
#:                   `_is_sheet_frame` already records what happens:
#:                   "RETR_EXTERNAL traces the border and everything its
#:                   ink touches as ONE contour -- refuse it and only
#:                   crumbs remain")
#: The gap is 0.029 to 0.14. This sits inside it, nearer the top, because
#: the cost is asymmetric: too low admits a crumb as the part, too high
#: only falls back to the ranking that was there before.
MIN_SHARE_OF_INK_REGION = 0.08


#: A DRAWN VIEW IS NOT A STRIP.
#:
#: The last prior, and the one to distrust first, because a real part CAN be
#: long and thin -- this corpus has a bend at l=2582. It earns its place on
#: the asymmetry: refusing a long part only falls back to the ranking that
#: was already there, while admitting a strip replaces a whole view with a
#: rule.
#:
#: MEASURED as the long side over the short side, on candidates confirmed
#: by eye:
#:     PARTS      1.06 1.14 1.33 1.40 1.48 3.05 4.39 4.69
#:     NOT PARTS  6.75 (a line of handwriting on 590-MH)
#:                8.08 (the printed 現場名 / NO. / 納期 table on 669-KS,
#:                      a form rule the ruled-levels test cannot see
#:                      because a skewed scan fragments its rows: measured
#:                      1 level where three are drawn, and no span
#:                      fraction and no vertical dilation recovers them
#:                      without flagging a real part instead)
MAX_VIEW_ASPECT = 5.5


def _proportionate(box):
    wide, tall = box[2] - box[0], box[3] - box[1]
    return bool(max(wide, tall) <= MAX_VIEW_ASPECT * max(min(wide, tall), 1e-9))


def _box_area(box):
    return max(box[2] - box[0], 0.0) * max(box[3] - box[1], 0.0)


def _corroborated(ring, reference):
    return _SHARE[reference is None](ring, reference)


_SHARE = {
    # Nothing to be corroborated BY. Every ring on the page came from the
    # thick lane, so there is no second opinion to ask and refusing here
    # would leave the page with no outline at all.
    True: lambda _ring, _reference: True,
    False: lambda ring, reference: (
        _box_area(_corners(ring["points"]))
        >= MIN_SHARE_OF_INK_REGION * _box_area(_corners(reference["points"]))
    ),
}


def _is_part_outline(ring, thick, reference):
    """Drawn in part-outline ink, a plausible share of the sheet, not a
    ruled form, holding no other part, and large enough against what the
    old ranking found. Every clause is a prior measured on real pages; none
    of them asks about ink fill, which is the measure a hollow outline
    defeats."""
    return bool(
        ring.get("sheet_frame") is not True
        and _plausible(ring.get("page_fraction")) == 1.0
        and (ring.get("page_fraction") or 0.0) <= PART_OF_SHEET_MAX
        and _ruled_weight(ring.get("ruled_levels") or 0) == 1.0
        and _proportionate(_corners(ring["points"]))
        and _corroborated(ring, reference)
        and not _holds_a_part(ring, thick)
    )


def _part_outlines(rings):
    thick = tuple(item for item in rings if item.get("source") == "weight")
    others = tuple(item for item in rings if item.get("source") != "weight")
    reference = _PICK[len(others) > 0](others)
    return tuple(item for item in thick if _is_part_outline(item, thick, reference))


def _largest_part(parts):
    """Among the rings that ARE part outlines, the part is the largest.

    Safe only because the disqualifiers run first: the competitors that
    outsize a part on these sheets are the sheet frame, a two-up page
    border and a ruled title block, and each is refused by name above."""
    return max(parts, key=lambda item: item.get("page_fraction") or 0.0)


_PICK_PART = {
    True: lambda parts, _rings: _largest_part(parts),
    False: lambda _parts, rings: _PICK[len(rings) > 0](rings),
}


def pick(pools, page_shape=None):
    """The part outline. `page_shape` lets the ranking know how big a sheet is;
    without it the prior cannot fire and this is the ranking it always was.

    A ring drawn in part-outline ink wins CATEGORICALLY, not by a bigger
    score, and that is deliberate: `_score` measures ink fill, so on this
    evidence it cannot rank a hollow part against a solid blob at all.
    When the thick lane offers nothing that survives its priors -- a page
    with no line-weight hierarchy, a fax, a sheet whose only thick ring is
    the border -- this falls back to exactly the ranking it always was."""
    rings = tuple(
        _with_score(name, item, page_shape)
        for name, items in pools.items()
        for item in items
        if _is_ring(item)
    )
    parts = _part_outlines(rings)
    return _PICK_PART[len(parts) > 0](parts, rings)
