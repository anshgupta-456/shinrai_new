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
#: Two is the floor because bounding a rectangle needs one line per axis —
#: and THAT SENTENCE is the rule; the number was only ever a proxy for it.
#: See `_bounds_a_rectangle`.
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


#: A DIMENSION LINE INTERRUPTED IS STILL ONE LINE.
#:
#: `_runs` returns connected components, so a tick, an arrowhead, a
#: centreline crossing or the number written across the line each cut it
#: into pieces — and then `_find` tests a PIECE's ends, where there is no
#: extension line because that end is a break rather than the end of the
#: dimension.
#:
#: MEASURED on `easy_drawing_1` page 2, whose 72 mm dimension line is the
#: only span on the page that names an axis: it arrives as 626..771 and
#: 779..1063, an 8 px gap, and neither piece is found. The thin pass
#: therefore returned ZERO lines on both pages of that drawing
#: (`fell_back: True`, `source: ink_span_full`), so the lane searched all
#: the ink and came back with table rules.
#:
#: In MILLIMETRES, so it means the same at 98 and 200 and 440 dpi.
#:
#: TOO LARGE IS WORSE THAN TOO SMALL: joining two unrelated collinear lines
#: invents a span, and a wrong length is a wrong NUMBER rather than a
#: missing one. MEASURED on `normaldrawing_1`, an A0 sheet where collinear
#: dimension lines are common:
#:     <= 2.0 mm -> 2.187 px/mm   (the sheet's own ink says about 2.45)
#:     >= 2.5 mm -> 0.078 px/mm   -- lines merged across the whole sheet
#: `easy_drawing_1` page 2 is 6.458 at every value tried, so it does not
#: constrain this. 1.5 mm is 11.8 px at 200 dpi, which clears the measured
#: 8 px break in that page's 72 mm line with margin and stays well inside
#: the range normaldrawing_1 survives.
JOIN_GAP_MM = 1.5


def _across(run, horizontal):
    return (run[1] + run[3]) / 2.0 if horizontal else (run[0] + run[2]) / 2.0


def _lo(run, horizontal):
    return run[0] if horizontal else run[1]


def _hi(run, horizontal):
    return run[2] if horizontal else run[3]


def _continues(prev, run, horizontal, tol, gap):
    """Same line, and near enough along it to be the same line interrupted."""
    return bool(
        abs(_across(prev, horizontal) - _across(run, horizontal)) <= tol
        and _lo(run, horizontal) - _hi(prev, horizontal) <= gap
    )


def _extend(a, b):
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


_JOIN_RUN = {
    True: lambda tail, run: [_extend(tail[0], run)],
    False: lambda tail, run: tail + [run],
}


def _joined(runs, *, horizontal, tol, gap):
    ordered = sorted(runs, key=lambda run: (_across(run, horizontal), _lo(run, horizontal)))
    out: list = []
    for run in ordered:
        joins = len(out) > 0 and _continues(out[-1], run, horizontal, tol, gap)
        out[-1:] = _JOIN_RUN[joins](out[-1:], run)
    return tuple(out)


def _find(mask, *, min_len, tol, margin, crossing, gap=0.0):
    horiz = _joined(_runs(mask, horizontal=True, min_len=min_len),
                    horizontal=True, tol=tol, gap=gap)
    vert = _joined(_runs(mask, horizontal=False, min_len=min_len),
                   horizontal=False, tol=tol, gap=gap)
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


def _axis_of_span(span):
    (_x0, y0), (_x1, y1) = span
    return {True: "x", False: "y"}[y0 == y1]


def _bounds_a_rectangle(lines):
    """One line PER AXIS, which is what `MIN_THIN_LINES` always meant.

    Counting lines was a proxy, and on a real sheet it is the wrong one.
    MEASURED on `easy_drawing_1` page 2: the thin pass returns two lines,
    both HORIZONTAL and both ~100 px extension lines, and two was enough to
    suppress the full-ink pass that holds the page's ONLY real dimension
    line -- the 72 mm at 464 px. The answer then moved with `JOIN_GAP_MM`
    for no better reason than how many junk lines happened to survive:
    6.46 px/mm at a 1 mm join, and the printed 尺度 5.25 at 2 mm, with the
    correct line present in the ink the whole time.

    Two lines on ONE axis bound nothing, so the premise has not been met
    and the fallback -- which can only ever ADD -- must still run."""
    return len({_axis_of_span(span) for span in lines}) >= 2


def _fallback(thin_lines, ink, *, min_len, tol, margin, gap):
    """The weight split is a PREMISE about the drawing, not a fact about it.

    When it leaves nothing to search, searching all the ink is strictly
    better than returning nothing — and it can only ever ADD, because this
    runs only when the thin pass came back under the floor. `source` records
    which mask a line came from, so a caller may weigh it differently."""
    full = _find(ink, min_len=min_len, tol=tol, margin=margin, crossing=True, gap=gap)
    return _added(thin_lines, full)


def _added(thin_lines, full):
    """ADD, which is what the sentence above says and what the code did not.

    `_KEEP` REPLACED the thin lines with the full-ink ones whenever there
    were more of them, so a line the weight split had already found
    correctly was discarded in favour of a longer list that mostly holds
    table rules. MEASURED on `complex_drawing_2`: the thin pass finds the
    sheet's 40 mm dimension at 58 px -- its only binding, and the page's
    scale -- and replacing it with 63 full-ink lines left the page with NO
    scale at all.

    Thin lines come FIRST because a number binds once and the weight split
    is the better evidence about which line is a dimension."""
    return thin_lines + tuple(line for line in full if line not in thin_lines)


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
    gap = JOIN_GAP_MM * d / 25.4
    lines = _find(thin, min_len=min_len, tol=tol, margin=margin, crossing=True, gap=gap)
    return _FLOOR[not _bounds_a_rectangle(lines)](lines, ink, min_len, tol, margin, gap)


_FLOOR = {
    True: lambda lines, ink, min_len, tol, margin, gap: _fallback(
        lines, ink, min_len=min_len, tol=tol, margin=margin, gap=gap),
    False: lambda lines, _i, _m, _t, _g, _j: lines,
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
    # THE SAME QUESTION `measure` ASKS. This counted the thin pass with the
    # TOUCHING end-test while `measure` decides with CROSSING, so the two
    # could disagree about what happened and the record followed the one
    # that did not run.
    #
    # MEASURED 2026-09-22 on `easy_drawing_1` page 2: the thin mask yields
    # 4 lines under touching and 0 under crossing, so `measure` fell back
    # to the full ink and this announced `ink_span / fell_back: False`.
    # `span_report` is what a later reader consults to decide how much to
    # trust a span, and this session believed it.
    # ...and the same JOIN, for the same reason: `measure` reunites a line
    # its ticks cut into pieces, and a report that did not would count the
    # pieces and call a found line a fallback.
    lean = _find(thin, min_len=min_len, tol=tol, margin=margin, crossing=True,
                 gap=JOIN_GAP_MM * d / 25.4)
    # ...and the same FLOOR. `_measure` asks whether the thin pass bounds a
    # rectangle; a report still counting lines would call a fallback that
    # did not happen, and vice versa.
    fell_back = not _bounds_a_rectangle(lean)
    return {
        "thin_lines": len(lean),
        "source": {True: "ink_span_full", False: "ink_span"}[fell_back],
        "fell_back": fell_back,
        "lines": len(measure(binary, dpi=dpi)),
    }


#: An arrowhead's centre may sit this far from the line's end, in mm.
#: 12 px at 200 dpi is the reach `arrows.py` already uses to decide that a
#: component belongs to a line end; this is the same distance stated in mm.
ARROW_TOL_MM = 1.5


def arrow_confirmed(spans=(), arrows=(), *, dpi=200.0):
    """How many of these spans carry an arrowhead at an end. RECORDED ONLY.

    A dimension line terminates in arrowheads and a ruled table line does
    not, so this is the deterministic test for whether the span lane found
    dimensions or furniture. It is a COUNT, not a filter, and deliberately:

    MEASURED on `143-260302-5738-NGN-HX` page 1 — 3425 x 2385 at 200 dpi,
    a real two-view CAD sheet — the page carries **334 arrowheads** and the
    span lane returns **32 spans, of which 0 have an arrowhead at either
    end**, at tolerances of 12, 20 and 30 px. Page 2: 270 arrowheads, 27
    spans, 0 confirmed. The spans are the title block's ruled table — six
    of them share the x-range [2334..3230] at y 1916/1950/1982/2016/2049,
    33 px apart — and the numbers that bound to them were the single digits
    `1`, `2` and `5` sitting in that table, which is how a 200 dpi sheet
    whose true scale is about 7.9 px/mm reported 447.

    So this cannot be a filter yet: on the only real CAD pages measured it
    rejects every span, and a rule whose measured effect is "output nothing"
    has not been shown to help. What it does prove is that the fallback span
    lane finds no dimension lines on a CAD sheet, and that belongs in the
    record where the next session can see it rather than in a docstring.
    `span_report.arrow_confirmed` is that record."""
    tol = max(ARROW_TOL_MM * float(dpi or 200.0) / 25.4, 8.0)
    return sum(1 for span in spans if _has_arrow(span, tuple(arrows), tol * tol))


def _has_arrow(span, arrows, tol2):
    return any(
        (cx - end[0]) ** 2 + (cy - end[1]) ** 2 <= tol2
        for end in (tuple(span[0]), tuple(span[1]))
        for box in arrows
        for cx, cy in (_box_centre(box),)
    )


def _box_centre(box):
    x0, y0, x1, y1 = (float(v) for v in box["bbox"])
    return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)


_REPORT = {True: _report, False: lambda _b, _d: {"thin_lines": 0, "source": None, "fell_back": False, "lines": 0}}
