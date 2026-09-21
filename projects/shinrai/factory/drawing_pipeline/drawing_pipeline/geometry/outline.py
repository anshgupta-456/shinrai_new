"""§6.3 — four outline producers always run; Shapely scores; argmax picks.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Missing vector ink, missing weights, missing encoder: empty tuple, never a
skipped key and never a gray-ink fallback. `pick` is geometric argmax over
scored rings. A later fit owns any number taken from the polyline.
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


def _largest(contours, producer="contour", page_shape=None):
    import cv2

    chosen = max(contours, key=cv2.contourArea)
    pts = chosen.reshape(-1, 2).astype(float)
    scored = _score(pts, producer, page_shape)
    return ({**scored, "sheet_frame": _is_sheet_frame(pts, page_shape)},)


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


def _vector(segments):
    return tuple(segments)


def _passthrough(payload):
    return tuple(payload or ())


PRODUCERS = {
    "vector": _vector,
    "heavy_ink": _heavy,
    "contour": _contour,
    "regionprops": _regionprops,
    "learned": _passthrough,
    "attention": _passthrough,
}


def measure(binary=None, segments=(), *, learned=(), attention=()):
    payloads = {
        "vector": segments,
        "heavy_ink": binary,
        "contour": binary,
        "regionprops": binary,
        "learned": learned,
        "attention": attention,
    }
    return {name: PRODUCERS[name](payloads[name]) for name in PRODUCERS}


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


def _with_score(name, item, page_shape=None):
    scored = item if "score" in item else _score(item["points"], item.get("producer") or name, page_shape)
    fraction = _fraction_of(scored, item["points"], page_shape)
    return {
        **scored,
        "page_fraction": fraction,
        "plausibility": _plausible(fraction),
        "score": scored["score"] * _plausible(fraction),
        "shape_score": scored["score"],
        "source": item.get("producer") or item.get("source") or name,
    }


def _best(rings):
    return max(rings, key=lambda item: item["score"])


_PICK = {True: _best, False: lambda _rings: None}


def pick(pools, page_shape=None):
    """The part outline. `page_shape` lets the ranking know how big a sheet is;
    without it the prior cannot fire and this is the ranking it always was."""
    rings = tuple(
        _with_score(name, item, page_shape)
        for name, items in pools.items()
        for item in items
        if _is_ring(item)
    )
    return _PICK[len(rings) > 0](rings)
