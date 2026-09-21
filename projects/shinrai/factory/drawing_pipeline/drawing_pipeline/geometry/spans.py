"""§6.4 — the dimension lines, measured in pixels. THE MISSING LANE.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`spans` was threaded into five consumers — `scale.read`, `links.measure`,
`ordinate.measure`, `views.measure` and `page.measure` itself — and written
by NOTHING. Both call sites read `page.get("spans") or ()` and no code ever
set that key. It was not a broken producer; there was no producer. Measured
on 596-BIN with live OCR and 39 regions bound, `scale` came back
`{px_per_mm: None}` and `links.dimension_span` came back `0` beside 35
leader lines the same module found without difficulty.

Ported by shape from `vision/engineering_parser/ink_dimensions.py` (219
lines, deleted in 97c28535), whose docstring is the design:

    A number on a drawing is not evidence about an edge until something ties
    it to the span it measures. A dimension line ties it by CONSTRUCTION:
    the thin line between two extension lines, with the number written on
    it, IS the span — in pixels. One such binding gives millimetres per
    pixel; every other span becomes a cross-check.

WHAT IT IS NOT. It reads no numbers. Binding a text region to a span, and
the scale that follows, are `scale.py`'s job. This module answers only
"where are the measured spans, and how long are they".

STATED RECALL LIMIT, never a wrong span: diagonal and angular dimensions,
broken-line (ANSI) styles, and dimensions shorter than the kernel are not
found.
"""
from __future__ import annotations

#: A dimension line shorter than this cannot be drawn legibly on the sheet.
MIN_LINE_MM = 4.0
#: An extension line must pass within this of the dimension line's end.
END_TOL_MM = 1.2
#: JIS line weight: a stroke at least this wide is part geometry, not a
#: dimension line. Used to split thin ink from thick.
THICK_MM = 0.35
#: Below this many lines from the THIN ink, look again at ALL of it.
#:
#: The thin mask is `ink - thick_ink`, and on a fax with no line-weight
#: hierarchy there is nothing left in it. MEASURED on the customer pairs:
#: normaldrawing_1's thin mask is 0.00 % of the page and complex_drawing_1's
#: is 0.19 %, so this lane was handed an empty image and correctly found
#: nothing. The same logic on the full ink finds 31-47 candidates a sheet.
#: Two is the floor because bounding a rectangle needs one line per axis.
MIN_THIN_LINES = 2


def _ink(gray):
    import cv2

    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return ink


def _thick(gray, kernel_px):
    """Ink with every stroke thinner than `kernel_px` removed.

    No blur before the threshold, deliberately: a 3x3 Gaussian turns a
    one-pixel line into a three-pixel grey band and on a page with no true
    black Otsu keeps the band as ink — measured on a one-weight sketch,
    which then produced a "thick" outline."""
    import cv2

    ink = _ink(gray)
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_px, kernel_px))
    return cv2.morphologyEx(ink, cv2.MORPH_OPEN, k)


def _runs(mask, *, horizontal, min_len):
    """Axis-aligned runs as inclusive (x0, y0, x1, y1) pixel boxes."""
    import cv2

    shape = (min_len, 1) if horizontal else (1, min_len)
    opened = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, shape))
    count, _labels, stats, _c = cv2.connectedComponentsWithStats(opened, connectivity=8)
    out = []
    for label in range(1, count):
        x, y, w, h = (int(v) for v in stats[label][:4])
        long_enough = (w if horizontal else h) >= min_len
        # Inclusive ends: a line drawn from 300 to 600 covers 301 pixels and
        # measures a span of 300 — first pixel centre to last pixel centre.
        out.extend([(x, y, x + w - 1, y + h - 1)] * int(long_enough))
    return tuple(out)


def _touches(runs, *, at, along, tol, horizontal_line):
    """Is a perpendicular run within `tol` of this end of the line?"""
    return any(_touch_one(run, at, along, tol, horizontal_line) for run in runs)


def _touch_one(run, at, along, tol, horizontal_line):
    x0, y0, x1, y1 = run
    across, lo, hi = ((x0 + x1) / 2.0, y0, y1) if horizontal_line else ((y0 + y1) / 2.0, x0, x1)
    return abs(across - at) <= tol and lo - tol <= along <= hi + tol


def _crosses(runs, *, at, along, tol, horizontal_line, margin):
    """Like `_touches`, but the perpendicular run must CROSS the line.

    This is what separates a dimension from a part edge when weight cannot,
    and it is the drafting convention rather than a heuristic: an extension
    line runs from the feature PAST the dimension line, so the dimension
    line sits INSIDE its span. A rectangle's corner is a TERMINATION — its
    sides reach the top edge and stop."""
    return any(_cross_one(run, at, along, tol, horizontal_line, margin) for run in runs)


def _cross_one(run, at, along, tol, horizontal_line, margin):
    x0, y0, x1, y1 = run
    across, lo, hi = ((x0 + x1) / 2.0, y0, y1) if horizontal_line else ((y0 + y1) / 2.0, x0, x1)
    return abs(across - at) <= tol and lo <= along - margin and hi >= along + margin


#: THE CONSUMERS DEFINE THE SHAPE, AND THEY WERE WRITTEN FIRST. A span is a
#: PAIR OF POINTS: `scale._one_span` does `p0, p1 = span[0], span[1]` and then
#: `px_per_mm = |p1 - p0| / the number nearest the midpoint` — the handshake,
#: already implemented, that only ever lacked an input. `ordinate`, `links`
#: and `views` read the same pair. A richer record would have to be adapted at
#: four call sites to say nothing more; the detail goes in `report` instead.
def _span(axis, a, b, mid):
    lo, hi = (min(a, b), max(a, b))
    return _ENDS[axis](lo, hi, mid)


_ENDS = {
    "x": lambda lo, hi, mid: ((float(lo), float(mid)), (float(hi), float(mid))),
    "y": lambda lo, hi, mid: ((float(mid), float(lo)), (float(mid), float(hi))),
}


def _find(mask, *, min_len, tol, margin, crossing):
    horiz = _runs(mask, horizontal=True, min_len=min_len)
    vert = _runs(mask, horizontal=False, min_len=min_len)
    test = _TEST[crossing]
    across = tuple(
        _span("x", x0, x1, (y0 + y1) / 2.0)
        for x0, y0, x1, y1 in horiz
        if test(vert, x0, (y0 + y1) / 2.0, True, tol, margin)
        and test(vert, x1, (y0 + y1) / 2.0, True, tol, margin)
    )
    down = tuple(
        _span("y", y0, y1, (x0 + x1) / 2.0)
        for x0, y0, x1, y1 in vert
        if test(horiz, y0, (x0 + x1) / 2.0, False, tol, margin)
        and test(horiz, y1, (x0 + x1) / 2.0, False, tol, margin)
    )
    return across + down


_TEST = {
    False: lambda runs, at, along, hz, tol, _m: _touches(runs, at=at, along=along, tol=tol, horizontal_line=hz),
    True: lambda runs, at, along, hz, tol, m: _crosses(runs, at=at, along=along, tol=tol, horizontal_line=hz, margin=m),
}


def _fallback(thin_lines, ink, *, min_len, tol, margin):
    """The weight split is a PREMISE about the drawing, not a fact about it.

    When it leaves nothing to search, searching all the ink is strictly
    better than returning nothing — and it can only ever ADD, because this
    runs only when the thin pass came back under the floor. `source` records
    which mask a line came from, so a caller may weigh it differently."""
    full = _find(ink, min_len=min_len, tol=tol, margin=margin, crossing=True)
    return _KEEP[len(full) > len(thin_lines)](thin_lines, full)


_KEEP = {True: lambda _thin, full: full, False: lambda thin, _full: thin}


def _measure(binary, dpi):
    import cv2

    d = float(dpi) if dpi and dpi > 0 else 200.0
    min_len = max(8, int(round(MIN_LINE_MM * d / 25.4)))
    tol = max(3.0, END_TOL_MM * d / 25.4)
    margin = max(2.0, tol * 0.5)
    gray = binary
    ink = _ink(gray)
    thick = _thick(gray, max(2, int(round(THICK_MM * d / 25.4))))
    thin = cv2.bitwise_and(ink, cv2.bitwise_not(thick))
    # CROSSING ON BOTH PASSES, which is a deliberate departure from the
    # module this is ported from. There the thin pass used the weaker
    # `_touches` and relied on LINE WEIGHT to have already removed the part:
    # a thick edge is not in the thin mask, so touching it was safe.
    #
    # A hand-drawn fax has no weight hierarchy, so the part IS in the thin
    # mask, and at a corner one side touches the end of the other — measured
    # here, a plain 1-px rectangle produced four "dimension lines", its own
    # edges. Crossing is the drafting convention and the source says so
    # itself: "this is what separates a dimension from a part edge when
    # weight cannot". Applying it always is strictly the stronger test.
    lines = _find(thin, min_len=min_len, tol=tol, margin=margin, crossing=True)
    return _FLOOR[len(lines) < MIN_THIN_LINES](lines, ink, min_len, tol, margin)


_FLOOR = {
    True: lambda lines, ink, min_len, tol, margin: _fallback(lines, ink, min_len=min_len, tol=tol, margin=margin),
    False: lambda lines, _i, _m, _t, _g: lines,
}


def _safe(binary, dpi):
    try:
        return _measure(binary, dpi)
    except Exception:  # a producer that cannot run contributes nothing, never a failure
        return ()


def measure(binary=None, *, dpi=200.0):
    """Every axis-aligned line with an extension line at both ends."""
    return _HAVE[binary is not None](binary, dpi)


_HAVE = {True: _safe, False: lambda _b, _d: ()}


def report(binary=None, *, dpi=200.0):
    """Which mask the spans came from. The weight split is a premise about
    the drawing, and when it is wrong the fallback must be visible."""
    return _REPORT[binary is not None](binary, dpi)


def _report(binary, dpi):
    import cv2

    d = float(dpi) if dpi and dpi > 0 else 200.0
    min_len = max(8, int(round(MIN_LINE_MM * d / 25.4)))
    tol = max(3.0, END_TOL_MM * d / 25.4)
    margin = max(2.0, tol * 0.5)
    ink = _ink(binary)
    thin = cv2.bitwise_and(ink, cv2.bitwise_not(_thick(binary, max(2, int(round(THICK_MM * d / 25.4))))))
    lean = _find(thin, min_len=min_len, tol=tol, margin=margin, crossing=False)
    fell_back = len(lean) < MIN_THIN_LINES
    return {
        "thin_lines": len(lean),
        "source": {True: "ink_span_full", False: "ink_span"}[fell_back],
        "fell_back": fell_back,
        "lines": len(measure(binary, dpi=dpi)),
    }


_REPORT = {True: _report, False: lambda _b, _d: {"thin_lines": 0, "source": None, "fell_back": False, "lines": 0}}
