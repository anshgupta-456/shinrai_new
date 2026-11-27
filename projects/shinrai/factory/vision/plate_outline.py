"""A flat plate whose outline is NOT a rectangle -- a corner cut off, a notch -- read from its drawn view.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. MEASURED 2026-11-26 on normaldrawing_2 (a photographed hand sketch), parts ① and ③: 110 × 110 plates with a
chamfered corner (① a notch as well), their holes and corners dimensioned only by chains (`20 | 70 | 20`,
`11 | 79 | 20`). The chain lane (`plate_face`) finds an outline only as two horizontal and two vertical lines joined
at both ends, so a cut corner leaves it nothing; the model traced ①'s notch but wrote 110 × 121, and measured every
hole without listing one. The sketch is not to scale, and not even consistently: ①'s top chain puts its `20` tick
at 360 px and its bottom chain its `11` tick at 335 px -- a hole on the `20` line lies 25 px from the `11` one -- so
no reading of positions as SHARES of the outline can tell those two numbers apart.

WHAT. Each reader does what it does reliably:
  * PIXELS find the outline as the white its drawn lines enclose (`outline_faces`): a chamfer or a notch is just
    more corners. And the dimension line drawn along each side, with the ticks across it (`side_ticks`).
  * THE MODEL reads the four chains and the hole callouts with their counts (`φ7.9穴 ×3`).
  * THE STITCH: a chain whose ticks number one less than its terms gives each tick the millimetres it stands for
    (`side_anchors`); a side's ends are the outline's edges. Every corner of the outline and every hole takes the
    value of the tick it LINES UP WITH -- the way the sketch is read by a person -- only when it is clearly nearer
    that tick than any tick of another value (`snap`). A hole is a drawn ring centred where two tick lines cross;
    text is drawn beside the holes, not on that grid.

TRUST. Every millimetre is a printed number; pixels say only which number a corner or a hole stands on. Nothing is
placed by proportion. A corner that stands on no tick refuses the whole outline; a hole drawn where no printed tick
places it (③'s two Ø4.2 at mid-span) is counted from the callouts and left out, never laid out.

ONLY FOR CUT CORNERS: a face with four corners is a rectangle, and rectangles are `plate_face`'s.

A SECOND LOOK (`second_look`), only when the first is refused. MEASURED 2026-11-27 on normaldrawing_2 ②, a triangle
whose foot steps down 1.6 mm twice and whose two sharp ends are cut off by 3 mm flats: at the first look's
simplification its 1.6 mm steps are smoothed away; the photo leans 3° and the steps' two levels overlap across the
plate; its left chain `90 | 1.6` was refused for disagreeing with the right side's `1.6`, which dimensions only the
right END; and the flats' `3`s are written on little brackets the whole-plate question never lists. So the second
look simplifies finer, stands the outline upright by its own edges (`edge_shear`), lets only chains that span their
side vote on its total (`axis_total`), finds each short bracket beside an end of a side in pixels (`short_lines`) and
asks the model for the numbers of THAT bracket alone, boxed in red on the plate.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from bar_face import INK_LEVEL, _gray, _long_lines, cv2, np
from plate_face import CROP_MAX_SIDE, CROP_PAD, MATCH_MM, Box, crop_b64

#: An outline is a face of white at least this share of the image (and not touching its border).
MIN_FACE = 0.02
#: ... with between this many corners after simplification (a rectangle has 4: not this lane's).
MIN_CORNERS, MAX_CORNERS = 5, 12
#: A tick strictly inside a side by this share of it is an interior tick; nearer the ends it is an end.
EDGE_MARGIN = 0.03
#: A chain's end tick lies within this share of the side from the outline's edge.
END_TICK = 0.06
#: Ticks of one chain closer than this share of the side are one tick drawn twice.
TICK_MERGE = 0.015
#: How far a corner or a hole may sit from the tick it takes, as a share of the side.
TICK_TOL = 0.06
#: ... and how much nearer it must be than the nearest tick of another value.
TICK_CLEAR = 0.5
#: A drawn hole: a circle at least this share of whose circumference is ink ...
RING_INKED = 0.85
#: ... of radius within this share of the outline's shorter side.
RING_R = (0.01, 0.08)
#: A ring's drawn diameter may differ from its printed one by this factor before the pairing is refused.
SIZE_FACTOR = 2.5
#: The outline is simplified to within this share of its perimeter (`approxPolyDP`) ...
COARSE_EPS = 0.012
#: ... and on the second look this finely: ②'s 1.6 mm steps are drawn 25 px deep and vanish at the coarse setting
#: (6 corners), while ① at this one picks up 4 corners of hand wobble (11) -- so it is never the first look.
FINE_EPS = 0.006
#: ... with up to this many corners (② has 13, and one of wobble).
MAX_CORNERS_FINE = 16
#: A chain adding up to less than this share of the longest one on its axis dimensions a flat or a step at one end,
#: not the side (②'s right side: `3 | 1.6` against the left's `90 | 1.6`); it has no vote on the side's total.
PARTIAL = 0.5
#: Two corners that read as one point drop one only when it lies within this share of the simplification's
#: tolerance from the line through its neighbours (a hand's wobble on a straight edge); otherwise a drawn edge reads
#: as no length, and the outline is refused.
COLLAPSE = 0.5
#: The second look stands the outline upright when its edges lean by more than this (pixels per pixel).
SHEAR_MIN = 0.01
#: A short dimension line is a straight line at least this many pixels long ...
SHORT_MIN = 18
#: ... with a stroke crossing it within this share of its length of each end (at least ``SHORT_END_PX``).
SHORT_END, SHORT_END_PX = 0.2, 6


@dataclass
class Outline:
    """A plate's drawn outline: its bounding box and its corners, in page pixels, in drawing order."""

    x0: int
    y0: int
    x1: int
    y1: int
    corners: list[tuple[int, int]]
    #: how far the corners may stand from the drawn line they simplify, in pixels (0: not known)
    eps_px: float = 0.0

    @property
    def box(self) -> Box:
        return Box(self.x0, self.y0, self.x1, self.y1)


def outline_faces(gray, *, min_share: float = MIN_FACE, eps: float = COARSE_EPS) -> list[Outline]:
    """Every region of white the drawing's lines enclose, at least ``min_share`` of the image, largest first, its
    outline simplified to within ``eps`` of its perimeter.

    The ink is thickened by one pixel first, so a corner a hand left a hair open still encloses its plate.
    """
    if gray is None or cv2 is None:
        return []
    h, w = gray.shape[:2]
    ink = cv2.dilate((gray < INK_LEVEL).astype("uint8"), np.ones((3, 3), "uint8"))
    n, labels, stats, _c = cv2.connectedComponentsWithStats((1 - ink).astype("uint8"), connectivity=4)
    found: list[tuple[int, Outline]] = []
    for i in range(1, n):
        x, y, bw, bh, area = (int(v) for v in stats[i])
        if x == 0 or y == 0 or x + bw >= w or y + bh >= h or area < min_share * h * w:
            continue
        if area < 0.5 * bw * bh:
            continue                                  # a ring of white round something, not a plate
        contours, _ = cv2.findContours((labels == i).astype("uint8"), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        c = max(contours, key=cv2.contourArea)
        # MEASURED on normaldrawing_2 ① and ③: this alone gives exactly their 7 and 5 corners. A corner a wobbling
        # hand adds would stand on no tick, and the outline is refused, never built wrong.
        tol = eps * cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, tol, True).reshape(-1, 2)
        corners = _drop_wobbles([(int(p[0]), int(p[1])) for p in approx], COLLAPSE * tol)
        found.append((area, Outline(x, y, x + bw, y + bh, corners, float(tol))))
    return [o for _a, o in sorted(found, key=lambda t: -t[0])]


def _drop_wobbles(corners: list[tuple[int, int]], tol: float) -> list[tuple[int, int]]:
    """The corners without those lying within ``tol`` of the line through their neighbours: a hand's wobble on a
    straight edge, kept by the simplification because the drawn line bulged somewhere else (MEASURED on ②'s foot at
    the fine setting: a vertex 3 px off a 120 px edge, standing on no tick)."""
    pts = list(corners)
    dropped = True
    while dropped and len(pts) > 3:
        dropped = False
        for i in range(len(pts)):
            if _off_line(pts[i], pts[i - 1], pts[(i + 1) % len(pts)]) <= tol:
                del pts[i]
                dropped = True
                break
    return pts


def _runs(mask) -> list[tuple[int, int]]:
    out, start = [], None
    for i, v in enumerate(list(mask) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i))
            start = None
    return out


def _course(ink, lo: int, hi: int, near: int, far: int) -> tuple[float, float, int, int] | None:
    """The dimension line drawn over ``[lo, hi]`` in the rows ``[far, near)`` of ``ink`` (``far < near``, so the
    rows above the side): ``(slope, intercept, start, end)`` of its course, or ``None``.

    A hand-ruled dimension line drifts, so it comes back as pieces; the line is the run of pieces on one straight
    course nearest the side that spans most of it."""
    span = hi - lo
    band = ink[max(0, far):max(0, near), :]
    if band.size == 0:
        return None
    piece = max(20, int(0.06 * span))
    lines = _long_lines(band, horizontal=True, min_len=piece)
    n, _labels, stats, cen = cv2.connectedComponentsWithStats(lines.astype("uint8"), connectivity=8)
    pieces = [(float(cen[i][0]), float(cen[i][1]) + max(0, far), int(stats[i][0]), int(stats[i][0] + stats[i][2]))
              for i in range(1, n) if stats[i][2] >= piece]
    best = None
    for _cx, cy, _a, _b in sorted(pieces, key=lambda p: -p[1]):
        course = [(px, py, pa, pb) for px, py, pa, pb in pieces if abs(py - cy) <= 0.04 * span + 6]
        xs = [px for px, *_ in course]
        ys = [py for _px, py, *_ in course]
        start, end = min(p[2] for p in course), max(p[3] for p in course)
        # COVERED BY DRAWN LINE, not by the extent of the pieces: MEASURED on normaldrawing_2 ①, two 40 px extension
        # stubs 900 px apart beside the plate were taken for its right dimension line and the real one lost.
        covered, reach_to = 0, lo
        for _px, _py, pa, pb in sorted(course, key=lambda p: p[2]):
            a, b = max(pa, reach_to, lo), min(pb, hi)
            if b > a:
                covered += b - a
                reach_to = b
        if covered < 0.6 * span:
            continue
        slope, icept = (np.polyfit(xs, ys, 1) if len(set(xs)) > 1 else (0.0, ys[0]))
        if best is None or abs(np.mean(ys) - near) < abs(best[0] - near):
            best = (float(np.mean(ys)), float(slope), float(icept), start, end)
    return None if best is None else best[1:]


def _ticks_above(ink, lo: int, hi: int, near: int, far: int) -> list[int]:
    """Ticks across the dimension line drawn over ``[lo, hi]`` above the side (`_course`); positions along it."""
    h, w = ink.shape[:2]
    span = hi - lo
    course = _course(ink, lo, hi, near, far)
    if course is None:
        return []
    slope, icept, start, end = course
    reach = 14
    cols = []
    for x in range(max(0, start - 10), min(w, end + 11)):
        # the line's own row here: the ink nearest the fitted course (a hand-ruled line bows)
        fit = int(round(slope * x + icept))
        rows = np.nonzero(ink[max(0, fit - 5):fit + 6, x])[0]
        yl = fit if rows.size == 0 else max(0, fit - 5) + int(rows[np.argmin(np.abs(rows + max(0, fit - 5) - fit))])
        up = int(ink[max(0, yl - reach):max(0, yl - 4), x].sum())
        down = int(ink[min(h, yl + 5):min(h, yl + reach + 1), x].sum())
        cols.append(up >= 5 or down >= 5)
    ticks = [max(0, start - 10) + (s + e) // 2 for s, e in _runs(cols)]
    merged: list[int] = []
    for t in ticks:
        if merged and t - merged[-1] <= TICK_MERGE * span:
            merged[-1] = (merged[-1] + t) // 2
        else:
            merged.append(t)
    return merged


def side_ticks(gray, outline: Outline, side: str) -> list[int]:
    """The ticks across the dimension line drawn along one side of the outline (x for top/bottom, y for left/right)."""
    if gray is None or cv2 is None:
        return []
    ink = (gray < INK_LEVEL).astype("uint8")
    x0, y0, x1, y1 = outline.x0, outline.y0, outline.x1, outline.y1
    if side in ("left", "right"):
        ink = np.ascontiguousarray(ink.T)
        x0, y0, x1, y1 = y0, x0, y1, x1
        side = "top" if side == "left" else "bottom"
    h = y1 - y0
    if side == "bottom":
        ink = np.ascontiguousarray(ink[::-1, :])
        y0 = ink.shape[0] - y1
    return _ticks_above(ink, x0, x1, near=y0 - 6, far=int(y0 - 0.6 * h))


def spans_edges(ticks: list[int], chain: list[float], lo: int, hi: int) -> bool:
    """Whether the chain is drawn from one edge of the outline to the other: one tick more than its terms, the first
    and the last within ``END_TICK`` of the edges."""
    span = hi - lo
    near = sorted(t for t in ticks if lo - END_TICK * span <= t <= hi + END_TICK * span)
    return (bool(chain) and len(near) == len(chain) + 1 and abs(near[0] - lo) <= END_TICK * span
            and abs(near[-1] - hi) <= END_TICK * span)


def axis_total(chains: list[list[float]], model: float | None = None, *,
               spanning: list[float] | tuple[float, ...] = ()) -> float | str:
    """The one total the chains along one axis add up to, or why there is none.

    A chain far shorter than the longest (``PARTIAL``) dimensions a flat or a step at one end of a side and has no
    vote. Of the rest, two that agree settle it; a lone one is believed when the side the model read agrees, or when
    its own ticks were found running from edge to edge (``spanning``: the sums of such chains) -- a lone chain whose
    ends were not seen may run between holes (`4586-HT`'s `90`), and its total is not the plate's.
    """
    sums = [sum(c) for c in chains if c]
    if not sums:
        return "no chain printed along it"
    full = [s for s in sums if s >= PARTIAL * max(sums)]
    if max(full) - min(full) > MATCH_MM:
        return f"its chains add up to different totals {sorted(round(s, 3) for s in full)}"
    if len(full) >= 2:
        return full[0]
    if model is not None and abs(full[0] - model) <= MATCH_MM:
        return full[0]
    if any(abs(full[0] - s) <= MATCH_MM for s in spanning):
        return full[0]
    return f"one chain ({full[0]:g}) and nothing that agrees with it"


def partial_anchors(ticks: list[float], chain: list[float], anchored: str, lo: float, hi: float,
                    total: float) -> list[tuple[float, float]] | None:
    """``[(pixel, mm)]`` of a short chain drawn from one END of a side (``anchored``: "start" or "end"): that end is
    the outline's edge, each other tick the millimetres counted from it. ``None`` unless it has one tick more than
    its terms and adds up to well under the side (``PARTIAL``)."""
    ticks = sorted(float(t) for t in ticks)
    if not chain or len(ticks) != len(chain) + 1 or sum(chain) >= PARTIAL * total:
        return None
    if anchored == "start":
        out, at = [(float(lo), 0.0)], 0.0
        for t, v in zip(ticks[1:], chain):
            at += v
            out.append((t, round(at, 3)))
        return out
    if anchored == "end":
        out, at = [(float(hi), round(float(total), 3))], float(total)
        for t, v in zip(reversed(ticks[:-1]), reversed(chain)):
            at -= v
            out.append((t, round(at, 3)))
        return sorted(out)
    return None


def side_anchors(ticks: list[int], chain: list[float], lo: int, hi: int) -> list[tuple[float, float]] | None:
    """``[(pixel, mm)]`` along one side: its two ends and every tick of its chain, or ``None`` when the drawn ticks
    are not exactly the chain's (one fewer than its terms between the ends)."""
    if len(chain) < 2:
        return None
    span = hi - lo
    # Drawn with both of its end ticks (each within END_TICK of an edge: a hand puts ①'s bottom-left one 20 px
    # inside the plate), or with only the ticks strictly between the ends.
    if spans_edges(ticks, chain, lo, hi):
        inner = sorted(t for t in ticks if lo - END_TICK * span <= t <= hi + END_TICK * span)[1:-1]
    else:
        inner = sorted(t for t in ticks if lo + EDGE_MARGIN * span < t < hi - EDGE_MARGIN * span)
    if len(inner) != len(chain) - 1:
        return None
    out, at = [(float(lo), 0.0)], 0.0
    for t, v in zip(inner, chain[:-1]):
        at += v
        out.append((float(t), round(at, 3)))
    out.append((float(hi), round(sum(chain), 3)))
    return out


def snap(px: float, anchors: list[tuple[float, float]], span: float) -> float | None:
    """The millimetres of the anchor ``px`` lines up with: within ``TICK_TOL`` of the side, and clearly nearer than
    any anchor of another value (two chains may both have a tick at 90 -- that is agreement, not ambiguity)."""
    if not anchors:
        return None
    ranked = sorted((abs(px - p), mm) for p, mm in anchors)
    d, mm = ranked[0]
    if d > TICK_TOL * span:
        return None
    others = [e for e, v in ranked if abs(v - mm) > MATCH_MM]
    if others and d > TICK_CLEAR * others[0]:
        return None
    return mm


#: An edge of the outline is vertical (or horizontal) when it runs at most this share sideways per unit along it.
EDGE_SLANT = 0.25
#: A corner lies on a side of the outline when within this share of the side's length from it.
ON_SIDE = 0.04


def _groups(n: int, pairs: list[tuple[int, int]]) -> list[list[int]]:
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in pairs:
        parent[find(a)] = find(b)
    out: dict[int, list[int]] = {}
    for i in range(n):
        out.setdefault(find(i), []).append(i)
    return list(out.values())


def _corner_values(outline: Outline, anchors: dict, ax: list, ay: list, edges_x: list, edges_y: list) \
        -> tuple[list[float | None], list[float | None]]:
    """Each corner's millimetres across and down, read off the chain that DIMENSIONS it.

    Corners joined by a vertical edge share their x, by a horizontal edge their y (a notch's inner corner takes its x
    from the corner on the bottom edge below it). A group that reaches the top or bottom side is read against THAT
    side's chain: MEASURED on normaldrawing_2 ①, the notch is `11` on the bottom chain at 335 px while the top chain's
    `20` is at 360 px, and the notch's corner at 346 px is not clearly nearer either until the top chain is set aside.

    THE EDGES ARE DECIDED BY WHERE A GROUP IS DRAWN, not by ticks: a group with a corner ON a side of the outline
    (within ``ON_SIDE``) is that side, and a group on no side takes no edge's value. MEASURED on normaldrawing_2 ②: the
    left chain's `90` tick is drawn 15 px below the foot's upper level, between its two levels -- the lower level's
    corners stood as near that tick as the edge, the upper level's within a pixel of being as near the edge as it.
    """
    cs = outline.corners
    n = len(cs)
    vert, horiz = [], []
    for i in range(n):
        (x1, y1), (x2, y2) = cs[i], cs[(i + 1) % n]
        dx, dy = abs(x2 - x1), abs(y2 - y1)
        if dx <= EDGE_SLANT * dy:
            vert.append((i, (i + 1) % n))
        elif dy <= EDGE_SLANT * dx:
            horiz.append((i, (i + 1) % n))
    sx, sy = outline.x1 - outline.x0, outline.y1 - outline.y0
    mx: list[float | None] = [None] * n
    my: list[float | None] = [None] * n
    def inner(cands: list, edges: list) -> list:
        """The candidates that are not an edge's value."""
        return [(p, v) for p, v in cands if all(abs(v - e) > MATCH_MM for _q, e in edges)]

    for group in _groups(n, vert):
        on_lo = any(abs(cs[i][0] - outline.x0) <= ON_SIDE * sx for i in group)
        on_hi = any(abs(cs[i][0] - outline.x1) <= ON_SIDE * sx for i in group)
        if on_lo != on_hi:
            v = edges_x[0][1] if on_lo else edges_x[-1][1]
        else:
            own = []
            if any(abs(cs[i][1] - outline.y0) <= ON_SIDE * sy for i in group):
                own += anchors.get("top") or []
            if any(abs(cs[i][1] - outline.y1) <= ON_SIDE * sy for i in group):
                own += anchors.get("bottom") or []
            px = sum(cs[i][0] for i in group) / len(group)
            v = snap(px, inner(own or ax, edges_x), sx)
        for i in group:
            mx[i] = v
    for group in _groups(n, horiz):
        on_lo = any(abs(cs[i][1] - outline.y0) <= ON_SIDE * sy for i in group)
        on_hi = any(abs(cs[i][1] - outline.y1) <= ON_SIDE * sy for i in group)
        if on_lo != on_hi:
            v = edges_y[0][1] if on_lo else edges_y[-1][1]
        else:
            own = []
            if any(abs(cs[i][0] - outline.x0) <= ON_SIDE * sx for i in group):
                own += anchors.get("left") or []
            if any(abs(cs[i][0] - outline.x1) <= ON_SIDE * sx for i in group):
                own += anchors.get("right") or []
            py = sum(cs[i][1] for i in group) / len(group)
            v = snap(py, inner(own or ay, edges_y), sy)
        for i in group:
            my[i] = v
    return mx, my


def _ring_share(ink, x: float, y: float, r: float, n: int = 72) -> float:
    hits = 0
    for k in range(n):
        t = 2.0 * np.pi * k / n
        px, py = int(round(x + r * np.cos(t))), int(round(y + r * np.sin(t)))
        hits += bool(ink[max(0, py - 2):py + 3, max(0, px - 2):px + 3].any())
    return hits / n


#: A circle the transform proposes is refined only when this share of it is ink already.
REFINE_FROM = 0.6


def _refine(ink, x: float, y: float, r: float) -> tuple[float, float, float, float]:
    """``(share, x, y, r)``: the circle within 3 px of the proposed one that lies most on ink (a hand does not draw
    the circle the transform fits: ③'s lower Ø7.9 was proposed at 0.82 and is a 1.0 ring 4 px away)."""
    best = (_ring_share(ink, x, y, r), x, y, r)
    steps = (-3.0, -1.5, 0.0, 1.5, 3.0)
    for dx in steps:
        for dy in steps:
            for dr in steps:
                if r + dr < 3:
                    continue
                s = _ring_share(ink, x + dx, y + dy, r + dr)
                if s > best[0] + 1e-9:
                    best = (s, x + dx, y + dy, r + dr)
    return best


def rings_near(gray, points: list[tuple[float, float]], outline: Outline) -> list[tuple[float, float, float]]:
    """``[(x, y, r)]``: drawn circles centred within ``TICK_TOL`` of the given points, at most one per point."""
    if gray is None or cv2 is None or not points:
        return []
    ink = (gray < INK_LEVEL).astype("uint8")
    short = min(outline.x1 - outline.x0, outline.y1 - outline.y0)
    rmin, rmax = max(4, int(RING_R[0] * short)), max(6, int(RING_R[1] * short))
    tol = TICK_TOL * short
    blur = cv2.GaussianBlur(gray, (5, 5), 1.2)
    out: list[tuple[float, float, float]] = []
    for px, py in points:
        half = int(tol + rmax + 4)
        x0, y0 = max(0, int(px) - half), max(0, int(py) - half)
        win = blur[y0:int(py) + half, x0:int(px) + half]
        if win.size == 0:
            continue
        found = cv2.HoughCircles(win, cv2.HOUGH_GRADIENT, dp=1, minDist=max(4, rmin), param1=120, param2=10,
                                 minRadius=rmin, maxRadius=rmax)
        best = None
        for cx, cy, r in ([] if found is None else found[0]):
            X, Y = float(cx) + x0, float(cy) + y0
            if (X - px) ** 2 + (Y - py) ** 2 > tol ** 2 or _ring_share(ink, X, Y, float(r)) < REFINE_FROM:
                continue
            share, X, Y, r = _refine(ink, X, Y, float(r))
            if share < RING_INKED or (X - px) ** 2 + (Y - py) ** 2 > tol ** 2:
                continue
            # THE OUTERMOST RING. MEASURED on normaldrawing_2 ③: the hole drawn with crossed centre lines (⊕) also
            # holds a false circle of half its size, made of its own arcs and the lines -- inked 1.0 of the way round.
            key = (round(r, 1), -((X - px) ** 2 + (Y - py) ** 2))
            if best is None or key > best[0]:
                best = (key, (X, Y, r))
        if best is not None and all((best[1][0] - x) ** 2 + (best[1][1] - y) ** 2 > (0.7 * r) ** 2 for x, y, r in out):
            out.append(best[1])
    return out


#: Rings whose drawn radii differ by more than this factor are different hole sizes; within it, one size drawn
#: by hand (③'s three Ø7.9 rings: 23-27 px; its Ø4.2: 13 px).
SIZE_STEP = 1.4


def hole_groups(reading: dict | None) -> list[tuple[float, int]]:
    """``[(diameter, count)]`` the plate's callouts print, largest first.

    A diameter written again beside each of its holes is the same holes labelled again, not more of them: MEASURED
    on normaldrawing_2 ③, the model listed `φ4.2 ×3` AND the lone `φ4.2` beside one of those three. So a diameter
    counts as many holes as its LARGEST callout says.
    """
    out: dict[float, int] = {}
    for g in (reading or {}).get("holes") or []:
        try:
            d, n = float(g.get("diameter")), int(g.get("count") or 1)
        except (TypeError, ValueError, AttributeError):
            continue
        if 0.5 <= d <= 200 and 1 <= n <= 100:
            out[round(d, 3)] = max(out.get(round(d, 3), 0), n)
    return sorted(out.items(), key=lambda t: -t[0])


def _size_clusters(radii: list[float]) -> list[list[int]]:
    """Indices of ``radii`` grouped into drawn sizes, largest first (a step of more than ``SIZE_STEP``)."""
    order = sorted(range(len(radii)), key=lambda i: -radii[i])
    clusters: list[list[int]] = []
    for i in order:
        if clusters and radii[clusters[-1][-1]] <= SIZE_STEP * radii[i]:
            clusters[-1].append(i)
        else:
            clusters.append([i])
    return clusters


def sized(placed: list[tuple[float, float, float]], groups: list[tuple[float, int]], mm_per_px: float) -> \
        tuple[list[float], list[float]] | str:
    """``(the printed diameter of each placed ring, the printed diameters given to them)``, or why not.

    The rings fall into the sizes they are DRAWN at, and each size takes a printed diameter: larger rings a larger
    one, every size at about the same drawing scale as the others, each within ``SIZE_FACTOR`` of what it is drawn
    at. A size with more rings placed than its diameter's callout counts is refused, and so is a pairing no printed
    diameter fits. MEASURED on normaldrawing_2 ③: the model's list held `φ7.9 ×3`, `φ4.2 ×3` and two `φ2.9` (the
    7.9 beside a hole, misread); the rings are drawn at two sizes, and 7.9 / 4.2 is the pair drawn at one scale.
    """
    if not placed:
        return [], []
    if not groups:
        return "no hole size is printed for this plate"
    radii = [r for *_xy, r in placed]
    clusters = _size_clusters(radii)
    from itertools import combinations

    best = None
    for pick in combinations(range(len(groups)), len(clusters)):      # largest-first both ways: order kept
        scales, ok = [], True
        for members, g in zip(clusters, pick):
            dia, count = groups[g]
            drawn = 2.0 * (sum(radii[i] for i in members) / len(members)) * mm_per_px
            if len(members) > count or not (dia / SIZE_FACTOR <= drawn <= dia * SIZE_FACTOR):
                ok = False
                break
            scales.append(dia / drawn)
        if not ok:
            continue
        logs = [float(np.log(s)) for s in scales]
        key = (round(max(logs) - min(logs), 6), sum(abs(v) for v in logs) / len(logs))
        if best is None or key < best[0]:
            best = (key, pick)
    if best is None:
        return "no printed hole diameter fits the rings as drawn"
    out = [0.0] * len(placed)
    for members, g in zip(clusters, best[1]):
        for i in members:
            out[i] = groups[g][0]
    return out, [groups[g][0] for g in best[1]]


def _off_line(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    """How far ``p`` stands from the line through ``a`` and ``b``, in pixels."""
    (px, py), (ax_, ay_), (bx, by) = p, a, b
    length = ((bx - ax_) ** 2 + (by - ay_) ** 2) ** 0.5
    if length == 0:
        return ((px - ax_) ** 2 + (py - ay_) ** 2) ** 0.5
    return abs((bx - ax_) * (py - ay_) - (by - ay_) * (px - ax_)) / length


def _a_wobble(outline: Outline, k: int) -> bool:
    """Whether corner ``k`` or the one before it is a hand's wobble on a straight edge (`COLLAPSE`)."""
    cs, n = outline.corners, len(outline.corners)
    limit = COLLAPSE * outline.eps_px
    return (_off_line(cs[(k - 1) % n], cs[(k - 2) % n], cs[k % n]) <= limit
            or _off_line(cs[k % n], cs[(k - 1) % n], cs[(k + 1) % n]) <= limit)


def stitch(gray, outline: Outline, reading: dict | None, *, model_size: tuple[float, float] | None = None,
           partial: list[dict] | None = None) -> dict | str:
    """The outline in millimetres (corners from the bottom-left, y up) and the holes placed on its ticks, or why not.

    ``partial``: short dimension lines drawn from one end of a side, each ``{side, numbers, ticks, anchored}``
    (`short_lines` with the numbers the model read for it); their ticks place the corners they line up with.
    """
    if not isinstance(reading, dict):
        return "the chains around the plate could not be read"
    from plate_face import _numbers

    chains = {s: _numbers(reading.get(s)) for s in ("top", "bottom", "left", "right")}
    mw, mh = model_size if model_size else (None, None)
    x_lo, x_hi, y_lo, y_hi = outline.x0, outline.x1, outline.y0, outline.y1
    ext = {s: ((x_lo, x_hi) if s in ("top", "bottom") else (y_lo, y_hi)) for s in chains}
    ticks = {s: (side_ticks(gray, outline, s) if chains[s] else []) for s in chains}
    spanning = {s: sum(chains[s]) for s in chains if chains[s] and spans_edges(ticks[s], chains[s], *ext[s])}
    width = axis_total([chains["top"], chains["bottom"]], mw,
                       spanning=[v for s, v in spanning.items() if s in ("top", "bottom")])
    height = axis_total([chains["left"], chains["right"]], mh,
                        spanning=[v for s, v in spanning.items() if s in ("left", "right")])
    if isinstance(width, str) or isinstance(height, str):
        return f"width: {width if isinstance(width, str) else 'ok'}; height: {height if isinstance(height, str) else 'ok'}"
    anchors = {}
    for s in ("top", "bottom", "left", "right"):
        total = width if s in ("top", "bottom") else height
        # a chain that dimensions only one end of the side would be read as if it began at the side's start
        full = chains[s] and sum(chains[s]) >= PARTIAL * total
        anchors[s] = side_anchors(ticks[s], chains[s], *ext[s]) if full else None
    used_partial = []
    for p in partial or []:
        s = p.get("side")
        if s not in anchors:
            continue
        total = width if s in ("top", "bottom") else height
        got = partial_anchors(p.get("ticks") or [], _numbers(p.get("numbers")), str(p.get("anchored")),
                              *ext[s], total)
        if got:
            anchors[s] = (anchors[s] or []) + got
            used_partial.append({"side": s, "numbers": _numbers(p.get("numbers")), "anchored": p.get("anchored")})
    edges_x = [(float(x_lo), 0.0), (float(x_hi), float(width))]
    edges_y = [(float(y_lo), 0.0), (float(y_hi), float(height))]
    ax = [a for s in ("top", "bottom") for a in (anchors[s] or [])]
    ay = [a for s in ("left", "right") for a in (anchors[s] or [])]
    if not any(anchors[s] for s in ("top", "bottom")) or not any(anchors[s] for s in ("left", "right")):
        return ("no chain's ticks found on both axes ("
                + ", ".join(f"{s}: {'ok' if anchors[s] else 'no'}" for s in anchors) + ")")
    sx, sy = x_hi - x_lo, y_hi - y_lo
    mx_of, my_of = _corner_values(outline, anchors, ax, ay, edges_x, edges_y)
    corners = []
    n_cs = len(outline.corners)
    for k, (cx, cy) in enumerate(outline.corners):
        mx, my = mx_of[k], my_of[k]
        if mx is None or my is None:
            return f"a corner at {cx}, {cy} px stands on no printed tick"
        pt = (round(mx, 3), round(height - my, 3))
        if corners and pt == corners[-1]:
            if not _a_wobble(outline, k):
                return f"a drawn edge ending at {cx}, {cy} px reads as no length"
            continue
        corners.append(pt)
    if len(corners) > 1 and corners[0] == corners[-1]:
        if not _a_wobble(outline, n_cs):
            return "a drawn edge at the outline's first corner reads as no length"
        corners.pop()
    if len(corners) < 3 or len(set(corners)) != len(corners):
        return "the corners do not make an outline"
    out: dict = {"width": round(float(width), 3), "height": round(float(height), 3), "corners": corners,
                 "chains": chains, "ticks": {s: bool(anchors[s]) for s in anchors},
                 # every drawn point whose millimetres are now known, `(x px, y px, x mm, y mm)`: what a feature
                 # dimensioned FROM one of them is placed by (`slots_along_a_chain`)
                 "known": [(float(cx), float(cy), round(mx_of[k], 3), round(height - my_of[k], 3))
                           for k, (cx, cy) in enumerate(outline.corners)]}
    if used_partial:
        out["short_lines"] = used_partial
    inner_x = [a for a in ax if 0.0 < a[1] < width]
    inner_y = [a for a in ay if 0.0 < a[1] < height]
    crossings = [(px, py) for px, _ in inner_x for py, _ in inner_y]
    found = rings_near(gray, crossings, outline)
    placed, cells = [], set()
    for x, y, r in found:
        mx, my = snap(x, inner_x, sx), snap(y, inner_y, sy)
        if mx is None or my is None or (mx, my) in cells:
            continue
        cells.add((mx, my))
        placed.append((mx, height - my, r))
        out["known"].append((float(x), float(y), round(mx, 3), round(height - my, 3)))
    groups = hole_groups(reading)
    mm_per_px = (float(width) / max(1, sx) + float(height) / max(1, sy)) / 2.0
    got = sized(placed, groups, mm_per_px)
    if isinstance(got, str):
        out["holes"], out["why_no_holes"] = [], got
    else:
        sizes, used = got
        out["holes"] = sorted([[round(x, 3), round(y, 3), d] for (x, y, _r), d in zip(placed, sizes)])
        # what the callouts of the sizes placed count beyond the holes placed: drawn where no tick places them
        out["unplaced"] = sum(max(0, n - sizes.count(d)) for d, n in groups if d in used)
        out["printed_holes"] = sum(n for d, n in groups if d in used)
        others = [d for d, _n in groups if d not in used]
        if others:
            out["callouts_not_matched"] = others
    return out


_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["top", "bottom", "left", "right", "holes"],
    "properties": {
        "top": {"type": "array", "maxItems": 12, "items": {"type": "number"}},
        "bottom": {"type": "array", "maxItems": 12, "items": {"type": "number"}},
        "left": {"type": "array", "maxItems": 12, "items": {"type": "number"}},
        "right": {"type": "array", "maxItems": 12, "items": {"type": "number"}},
        "holes": {"type": "array", "maxItems": 8, "items": {
            "type": "object", "additionalProperties": False, "required": ["diameter", "count"],
            "properties": {"diameter": {"type": "number"}, "count": {"type": "integer"}}}},
    },
}
_PROMPT = (
    "This is a crop of an engineering drawing: one flat plate (its outline in the middle may have a corner cut off "
    "or a notch), with holes inside it and dimension numbers printed around it. Read only PRINTED numbers.\n"
    "top: the numbers of the dimension line printed ABOVE the plate, from left to right ([] if none).\n"
    "bottom: the numbers printed BELOW it, from left to right.\n"
    "left: the numbers printed to the LEFT of it, from top to bottom.\n"
    "right: the numbers printed to the RIGHT of it, from top to bottom.\n"
    "holes: every hole callout printed for this plate: the diameter (the number written with φ or Ø, exactly as "
    "written with its decimals: φ6.5 is 6.5) and how many holes the callout says (×3 means 3; no count written "
    "means 1). [] if no hole size is printed."
)


def edge_shear(corners: list[tuple[int, int]]) -> tuple[float, float]:
    """``(fall, lean)``: how far the outline's near-horizontal edges fall per pixel across, and how far its
    near-vertical edges lean per pixel down -- each the median over those edges, weighted by their length. A photo
    taken at an angle leans the whole sketch; a hand's ruling leans each line its own way, so the two are kept
    apart (② 's foot falls 0.058, its upright side leans 0.043)."""
    flat, upright = [], []
    n = len(corners)
    for i in range(n):
        (x1, y1), (x2, y2) = corners[i], corners[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        length = (dx * dx + dy * dy) ** 0.5
        if dx and abs(dy) <= EDGE_SLANT * abs(dx):
            flat.append((dy / dx, length))
        elif dy and abs(dx) <= EDGE_SLANT * abs(dy):
            upright.append((dx / dy, length))

    def median(vals: list[tuple[float, float]]) -> float:
        if not vals:
            return 0.0
        vals = sorted(vals)
        half, acc = sum(w for _v, w in vals) / 2.0, 0.0
        for v, w in vals:
            acc += w
            if acc >= half:
                return float(v)
        return float(vals[-1][0])

    return median(flat), median(upright)


def deshear(gray, fall: float, lean: float):
    """``gray`` with its near-horizontal lines made level and its near-vertical ones upright (about its centre)."""
    if gray is None or cv2 is None:
        return gray
    h, w = gray.shape[:2]
    m = np.float32([[1.0, -lean, lean * h / 2.0], [-fall, 1.0, fall * w / 2.0]])
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)


def _crossings(ink, row: int, a: int, b: int, reach: int = 14) -> list[int]:
    """Columns of ``ink`` between ``a`` and ``b`` where a stroke CROSSES the line drawn along ``row`` (ink above and
    below it); the centre of each run of such columns."""
    h, w = ink.shape[:2]
    cols = []
    for c in range(max(0, a), min(w, b + 1)):
        up = int(ink[max(0, row - reach):max(0, row - 3), c].sum())
        down = int(ink[min(h, row + 4):min(h, row + reach + 1), c].sum())
        cols.append(up >= 3 and down >= 3)
    return [max(0, a) + (s + e) // 2 for s, e in _runs(cols)]


def short_lines(gray, outline: Outline) -> list[dict]:
    """The short dimension lines drawn beside the ENDS of the outline's sides: ``[{side, ticks, anchored, box}]``.

    One dimensions a flat or a step at one end of a side (②: the `3` over its top flat, the `3 | 1.6` beside its
    right end). Pixels find it: a straight line beside the side, shorter than the side's chain would be (0.6 of it),
    with a stroke crossing it at BOTH ends -- the marks that end a dimension; a numeral's stroke, or a number written
    against a line, has none (MEASURED on ②: the `1` of `1.6` and a stroke of the title passed every other test) --
    and one of those ends at an edge of the outline (``END_TICK``). Its ticks are its crossing strokes, in order
    along the side; ``anchored`` says which end of the side it starts from; ``box`` is where it is drawn, in page
    pixels. Every such line is kept: two brackets at one end dimension two features from it.
    """
    if gray is None or cv2 is None:
        return []
    page_ink = (gray < INK_LEVEL).astype("uint8")
    found: list[dict] = []
    for side in ("top", "bottom", "left", "right"):
        ink = page_ink
        x0, y0, x1, y1 = outline.x0, outline.y0, outline.x1, outline.y1
        upright = side in ("left", "right")
        if upright:
            ink = np.ascontiguousarray(ink.T)
            x0, y0, x1, y1 = y0, x0, y1, x1
        depth = y1 - y0
        flip = side in ("bottom", "right")
        rows = ink.shape[0]
        if flip:
            ink = np.ascontiguousarray(ink[::-1, :])
            y0 = rows - y1
        lo, hi = x0, x1
        span = hi - lo
        near, far = y0 - 4, max(0, int(y0 - 0.6 * depth))
        if near - far < 4:
            continue
        lines = _long_lines(ink[far:near, :], horizontal=True, min_len=SHORT_MIN)
        n, _labels, stats, cen = cv2.connectedComponentsWithStats(lines.astype("uint8"), connectivity=8)
        for i in range(1, n):
            a, w_ = int(stats[i][0]), int(stats[i][2])
            b = a + w_
            if w_ < SHORT_MIN or w_ >= 0.6 * span:
                continue
            row = int(round(cen[i][1])) + far
            marks = _crossings(ink, row, a - 4, b + 4)
            end = max(SHORT_END_PX, SHORT_END * w_)
            if len(marks) < 2 or abs(marks[0] - a) > end or abs(marks[-1] - b) > end:
                continue
            at_lo, at_hi = abs(marks[0] - lo) <= END_TICK * span, abs(marks[-1] - hi) <= END_TICK * span
            if at_lo == at_hi:
                continue
            anchored = "start" if at_lo else "end"

            def page(along: int, across: int) -> tuple[int, int]:
                yy = (rows - 1 - across) if flip else across
                return (yy, along) if upright else (along, yy)

            (pa, pb) = page(marks[0], row), page(marks[-1], row)
            box = (min(pa[0], pb[0]), min(pa[1], pb[1]), max(pa[0], pb[0]), max(pa[1], pb[1]))
            found.append({"side": side, "ticks": [float(t) for t in marks], "anchored": anchored, "box": box,
                          "distance": int(near - row)})
    return found


_SHORT_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["numbers"],
    "properties": {"numbers": {"type": "array", "maxItems": 8, "items": {"type": "number"}}},
}
_SHORT_PROMPT = (
    "This is a hand-drawn engineering sketch of a plate. A RED box marks one short dimension line. List the dimension "
    "numbers printed for THAT line only, in order ({order}). Not radius callouts (R3), not hole sizes (φ). Read only "
    "what is printed."
)


def boxed_b64(gray, plate: Box, mark: tuple[int, int, int, int]) -> str | None:
    """The plate and the numbers around it (as `crop_b64`), one short line boxed in red, as base64 PNG.

    MEASURED on ②, three times each: shown the plate with the bracket boxed, the model read `3` and `3, 1.6`; a
    tight crop around the bracket read the same, but needs a margin that fits where the numbers are written (②'s
    `1.6` sits 100 px right of its bracket, a title line 40 px above the other)."""
    try:
        import base64
        import io

        from PIL import Image, ImageDraw

        im = Image.fromarray(gray).convert("RGB")
        x0, y0, x1, y1 = mark
        ImageDraw.Draw(im).rectangle((x0 - 14, y0 - 14, x1 + 14, y1 + 14), outline=(255, 0, 0), width=3)
        w, h = im.size
        px, py = CROP_PAD * plate.width, CROP_PAD * plate.height
        im = im.crop((max(0, int(plate.x0 - px)), max(0, int(plate.y0 - py)),
                      min(w, int(plate.x1 + px)), min(h, int(plate.y1 + py))))
        if max(im.size) > CROP_MAX_SIDE:
            im.thumbnail((CROP_MAX_SIDE, CROP_MAX_SIDE), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001
        return None


async def second_look(png: Path, gray, reading: dict | None, *,
                      model_size: tuple[float, float] | None = None) -> dict | str:
    """The outline again, simplified finer, stood upright, with its short end brackets read (see the module's
    SECOND LOOK). Every corner must still stand on a printed tick."""
    import bend_look as BL
    from plate_face import _numbers

    fine = outline_faces(gray, eps=FINE_EPS)
    if not fine:
        return "no enclosed outline found"
    fall, lean = edge_shear(fine[0].corners)
    upright = deshear(gray, fall, lean) if max(abs(fall), abs(lean)) > SHEAR_MIN else gray
    faces = outline_faces(upright, eps=FINE_EPS)
    if not faces:
        return "no enclosed outline found once stood upright"
    outline = faces[0]
    if not (MIN_CORNERS <= len(outline.corners) <= MAX_CORNERS_FINE):
        return f"the finer outline has {len(outline.corners)} corners"
    partial = []
    for line in short_lines(upright, outline):
        img = boxed_b64(upright, outline.box, line["box"])
        if img is None:
            continue
        order = "left to right" if line["side"] in ("top", "bottom") else "top to bottom"
        ans = await BL._ask_json(png, _SHORT_PROMPT.format(order=order), _SHORT_SCHEMA, "short_dimension_line", 120,
                                 image_b64=img)
        numbers = _numbers((ans or {}).get("numbers") if isinstance(ans, dict) else None)
        if numbers:                                     # `partial_anchors` takes it only with one tick per number
            partial.append({**line, "numbers": numbers})
    got = stitch(upright, outline, reading, model_size=model_size, partial=partial)
    if isinstance(got, dict):
        got["second_look"] = {"fall": round(fall, 4), "lean": round(lean, 4), "corners_drawn": len(outline.corners)}
        got = await with_slots(png, upright, outline, got)
    return got


# ---------------------------------------------------------------------------------------------------------------------
# SLOTS ALONG A PRINTED CHAIN. MEASURED 2026-11-27 on normaldrawing_2 ①: two cut-outs `切抜 1.6×20×2` drawn on the
# diagonal from the notch's corner (11, 11) to the Ø8.2 at (90, 90), dimensioned by a chain `10 | 20 | 30 | 20` drawn
# beside them -- by hand, in two strokes at 6° and 2° off their axis, so its ticks cannot be read reliably. What CAN be:
#   * PIXELS: the slots (closed, thin, parallel shapes inside the plate: 117 x 32 and 114 x 38 px), the axis through
#     them, the plate's known points lying on it (the notch corner 4 px off, the hole 9 px), and the chain beside
#     them (straight pieces within 10° of the axis, offset by more than a slot's width): it runs from 7 px before the
#     notch corner to 1 px past the far slot's end;
#   * THE MODEL, shown the chain boxed in red: its numbers and the slot callout -- `[10, 20, 30, 20]`, 1.6 × 20 × 2,
#     three times in three;
#   * THE STITCH: the chain starts at a known point, and its positions (10, 30, 60, 80) ARE the slot ends in order
#     along the axis -- accepted only when there are exactly two per slot drawn, the callout's count is the number
#     drawn, every slot spans the callout's length, and the chain ends at the last slot. The direction in millimetres
#     is the one through two known points on the axis; never the drawn angle (not to scale: 47.3° for 45°).
# ---------------------------------------------------------------------------------------------------------------------

#: A drawn slot: its long side at least this many times its short one ...
SLOT_ASPECT = 2.5
#: ... and this share of the outline's shorter side long (text inside a plate is shorter).
SLOT_LONG = (0.08, 0.4)
#: Slots on one axis, and the axis against their long sides, within this many degrees.
SLOT_PARALLEL = 8.0
#: A dimension line drawn along the slots: within this many degrees of their axis ...
CHAIN_PARALLEL = 10.0
#: ... and this share of the outline's shorter side from it at most.
CHAIN_OFFSET = 0.25


def drawn_slots(gray, outline: Outline) -> list[dict]:
    """``[{centre, length, width, dir}]`` in pixels: the closed thin shapes drawn inside the outline."""
    if gray is None or cv2 is None:
        return []
    short = min(outline.x1 - outline.x0, outline.y1 - outline.y0)
    ink = (gray < INK_LEVEL).astype("uint8")
    inside = np.zeros_like(ink)
    cv2.fillPoly(inside, [np.array(outline.corners, np.int32)], 1)
    inside = cv2.erode(inside, np.ones((9, 9), np.uint8))          # not the outline's own line
    contours, hier = cv2.findContours(ink * inside, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for i, c in enumerate(contours):
        if hier[0][i][3] != -1 or hier[0][i][2] == -1:
            continue                                                 # an inner contour, or a shape enclosing nothing
        (cx, cy), (w, h), ang = cv2.minAreaRect(c)
        length, width = max(w, h), min(w, h)
        if not (SLOT_LONG[0] * short <= length <= SLOT_LONG[1] * short) or length < SLOT_ASPECT * max(width, 1.0):
            continue
        corners = cv2.boxPoints(((cx, cy), (w, h), ang))
        e1, e2 = corners[1] - corners[0], corners[2] - corners[1]
        u = e1 if np.linalg.norm(e1) >= np.linalg.norm(e2) else e2
        u = u / np.linalg.norm(u)
        out.append({"centre": (float(cx), float(cy)), "length": float(length), "width": float(width),
                    "dir": (float(u[0]), float(u[1]))})
    return out


def _forward(v) -> tuple[float, float]:
    """``v`` pointing right (or down, when it runs up and down): one sense for an axis drawn either way."""
    x, y = float(v[0]), float(v[1])
    return (x, y) if (x > 1e-9 or (abs(x) <= 1e-9 and y > 0)) else (-x, -y)


def _degrees_between(u, v) -> float:
    return float(np.degrees(np.arccos(min(1.0, abs(float(u[0] * v[0] + u[1] * v[1]))))))


def slot_axis(slots: list[dict], short: float) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """``(a point, the unit direction)`` of the one line every slot lies along, or ``None``."""
    if not slots:
        return None
    if len(slots) == 1:
        return slots[0]["centre"], _forward(slots[0]["dir"])
    first = np.array(slots[0]["centre"])
    far = max(slots, key=lambda s: float(np.linalg.norm(np.array(s["centre"]) - first)))
    d = np.array(far["centre"]) - first
    axis = _forward(d / np.linalg.norm(d))
    normal = (-axis[1], axis[0])
    for s in slots:
        off = float(np.dot(np.array(s["centre"]) - first, normal))
        if abs(off) > AXIS_TOL * short or _degrees_between(s["dir"], axis) > SLOT_PARALLEL:
            return None
    return (float(first[0]), float(first[1])), axis


#: A known point lies on the slots' axis within this share of the outline's shorter side.
AXIS_TOL = 0.04


def chain_beside(gray, point, axis, short: float, half_width: float) -> tuple[float, float, tuple] | None:
    """``(start, end, box)``: where along the axis the dimension line drawn beside the slots runs, and its box in
    pixels -- the straight pieces within ``CHAIN_PARALLEL`` of the axis, more than a slot's width off it and at most
    ``CHAIN_OFFSET`` of the plate, all on one side."""
    if gray is None or cv2 is None:
        return None
    ink = (gray < INK_LEVEL).astype("uint8") * 255
    found = cv2.HoughLinesP(ink, 1, np.pi / 360, threshold=60, minLineLength=int(0.15 * short), maxLineGap=10)
    p0, u = np.array(point), np.array(axis)
    normal = np.array([-u[1], u[0]])
    pieces = []
    for x1, y1, x2, y2 in ([] if found is None else found[:, 0]):
        a, b = np.array([x1, y1], float), np.array([x2, y2], float)
        v = (b - a) / max(1e-9, float(np.linalg.norm(b - a)))
        off = float(np.dot((a + b) / 2.0 - p0, normal))
        if _degrees_between(v, u) <= CHAIN_PARALLEL and 2.0 * half_width <= abs(off) <= CHAIN_OFFSET * short:
            pieces.append((a, b, off))
    if not pieces or len({off > 0 for _a, _b, off in pieces}) != 1:
        return None
    pts = np.array([p for a, b, _o in pieces for p in (a, b)])
    along = (pts - p0) @ u
    x0, y0 = pts.min(axis=0)
    x1, y1 = pts.max(axis=0)
    return float(along.min()), float(along.max()), (int(x0), int(y0), int(x1), int(y1))


def place_slots(ends: list[tuple[float, float]], on_axis: list[tuple[float, float, float]],
                chain: tuple[float, float], numbers: list[float], *, along_reads_forward: bool,
                width: float | None, length: float | None, count: int | None, tol: float) -> list[dict] | str:
    """The slots in millimetres, ``[{center, length, width, angle}]``, or why not.

    ``ends``: each drawn slot's two ends, along the axis (pixels); ``on_axis``: the known points on it,
    ``(along, x mm, y mm)``; ``chain``: where the chain beside them starts and ends, along the axis; ``numbers``: its
    terms as read; ``along_reads_forward``: whether they were read in the axis's own direction."""
    if not numbers:
        return "no numbers read along the slots' chain"
    if not width or not length or width >= length:
        return f"no slot size printed (read {width} x {length})"
    if count is not None and count != len(ends):
        return f"the callout counts {count} slot(s), {len(ends)} are drawn"
    lo, hi = chain
    at_lo = [k for k in on_axis if abs(k[0] - lo) <= tol]
    at_hi = [k for k in on_axis if abs(k[0] - hi) <= tol]
    if bool(at_lo) == bool(at_hi):
        return "the chain does not start at one known point of the plate"
    origin, sense = (min(at_lo, key=lambda k: abs(k[0] - lo)), 1.0) if at_lo else \
        (min(at_hi, key=lambda k: abs(k[0] - hi)), -1.0)
    terms = list(numbers) if along_reads_forward == (sense > 0) else list(reversed(numbers))
    others = [k for k in on_axis if abs(k[0] - origin[0]) > tol and (k[1], k[2]) != (origin[1], origin[2])]
    if not others:
        return "only one known point on the slots' axis: its direction is not fixed"
    other = max(others, key=lambda k: abs(k[0] - origin[0]))
    dx, dy = other[1] - origin[1], other[2] - origin[2]
    norm = (dx * dx + dy * dy) ** 0.5
    if norm == 0:
        return "the known points on the axis are one point"
    toward = 1.0 if (other[0] - origin[0]) * sense > 0 else -1.0        # the slots lie this way from the origin
    ux, uy = toward * dx / norm, toward * dy / norm
    positions, at = [], 0.0
    for t in terms:
        at += t
        positions.append(at)
    drawn = sorted((min((e - origin[0]) * sense for e in pair), max((e - origin[0]) * sense for e in pair))
                   for pair in ends)
    if len(positions) != 2 * len(drawn):
        return f"the chain has {len(positions)} positions for {len(drawn)} slot(s) (two ends each)"
    if drawn[0][0] < -tol:
        return "a slot lies behind the chain's start"
    far = (hi if sense > 0 else lo) - origin[0]
    if abs(far * sense - drawn[-1][1]) > tol:
        return "the chain does not end at the last slot"
    out = []
    for k, (_near, _far) in enumerate(drawn):
        a, b = positions[2 * k], positions[2 * k + 1]
        if abs((b - a) - length) > MATCH_MM:
            return f"slot {k + 1} spans {b - a:g} on the chain, the callout says {length:g}"
        mid = (a + b) / 2.0
        angle = float(np.degrees(np.arctan2(uy, ux))) % 180.0
        out.append({"center": [round(origin[1] + ux * mid, 3), round(origin[2] + uy * mid, 3)],
                    "length": float(length), "width": float(width), "angle": round(angle, 3)})
    return out


_SLOT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["numbers", "slot_width", "slot_length", "slot_count"],
    "properties": {"numbers": {"type": "array", "maxItems": 12, "items": {"type": "number"}},
                   "slot_width": {"type": ["number", "null"]}, "slot_length": {"type": ["number", "null"]},
                   "slot_count": {"type": ["integer", "null"]}},
}
_SLOT_PROMPT = (
    "This is a hand-drawn engineering sketch of a plate with slots (long narrow cut-outs) in it. A RED box marks the "
    "dimension line drawn along the slots. numbers: the dimension numbers printed along THAT line, in order from its "
    "{order}. slot_width, slot_length, slot_count: the callout printed for the slots (for example 1.6×20×2 is width "
    "1.6, length 20, count 2; null if not printed). Read only what is printed."
)


async def slots_along_a_chain(png: Path, gray, outline: Outline, found: dict) -> list[dict] | str | None:
    """The slots drawn inside the outline, placed by the chain printed along them; ``None`` when none is drawn."""
    import bend_look as BL
    from plate_face import _numbers

    slots = drawn_slots(gray, outline)
    if not slots:
        return None
    short = min(outline.x1 - outline.x0, outline.y1 - outline.y0)
    axis = slot_axis(slots, short)
    if axis is None:
        return "the slots do not lie on one axis"
    p0, u = np.array(axis[0]), np.array(axis[1])
    normal = np.array([-u[1], u[0]])
    on_axis = [(float(np.dot(np.array(k[:2]) - p0, u)), float(k[2]), float(k[3])) for k in found.get("known") or []
               if abs(float(np.dot(np.array(k[:2]) - p0, normal))) <= AXIS_TOL * short]
    chain = chain_beside(gray, axis[0], axis[1], short, max(s["width"] for s in slots) / 2.0)
    if chain is None:
        return "no dimension line drawn along the slots"
    lo, hi, box = chain
    upright = abs(u[0]) < 0.3                      # read top to bottom; otherwise left to right
    img = boxed_b64(gray, outline.box, box)
    if img is None:
        return "the slots' chain could not be shown"
    ans = await BL._ask_json(png, _SLOT_PROMPT.format(order="TOP end to its BOTTOM end" if upright
                                                      else "LEFT end to its RIGHT end"),
                             _SLOT_SCHEMA, "slot_chain", 200, image_b64=img)
    ans = ans if isinstance(ans, dict) else {}

    def number(key: str) -> float | None:
        got = _numbers([ans.get(key)])
        return got[0] if got else None

    count = ans.get("slot_count")
    ends = []
    for s in slots:
        c = float(np.dot(np.array(s["centre"]) - p0, u))
        ends.append((c - s["length"] / 2.0, c + s["length"] / 2.0))
    return place_slots(ends, on_axis, (lo, hi), _numbers(ans.get("numbers")),
                       along_reads_forward=(u[1] > 0) if upright else (u[0] > 0),
                       width=number("slot_width"), length=number("slot_length"),
                       count=int(count) if isinstance(count, int) and count > 0 else None, tol=TICK_TOL * short)


async def with_slots(png: Path, gray, outline: Outline, found: dict) -> dict:
    """``found`` with the slots the plate's chains place (``slots``), or why the ones drawn are not (``why_no_slots``)."""
    try:
        got = await slots_along_a_chain(png, gray, outline, found)
    except Exception as exc:  # noqa: BLE001 -- slots we cannot place leave the outline as read
        got = f"{type(exc).__name__}: {exc}"
    if isinstance(got, list):
        found["slots"] = got
    elif isinstance(got, str):
        found["why_no_slots"] = got
    return found


async def read_outline(png: Path, *, sheet: Path | None = None, origin: tuple[int, int] | None = None,
                       model_size: tuple[float, float] | None = None) -> dict | str:
    """The plate's cut-cornered outline and its holes, stitched from the drawn view and the chains around it; when
    that is refused, a `second_look`."""
    import bend_look as BL

    gray = _gray(png)
    faces = outline_faces(gray)
    if not faces:
        return "no enclosed outline found"
    outline = faces[0]
    if not (MIN_CORNERS <= len(outline.corners) <= MAX_CORNERS):
        return f"the outline has {len(outline.corners)} corners (a cut corner gives {MIN_CORNERS}-{MAX_CORNERS})"
    box = outline.box
    if sheet is not None and origin is not None:
        ox, oy = int(origin[0]), int(origin[1])
        img = crop_b64(sheet, Box(box.x0 + ox, box.y0 + oy, box.x1 + ox, box.y1 + oy))
    else:
        img = crop_b64(png, box)
    if img is None:
        return "the plate could not be cropped"
    reading = await BL._ask_json(png, _PROMPT, _SCHEMA, "plate_outline_chains", 600, image_b64=img)
    first = stitch(gray, outline, reading, model_size=model_size)
    if isinstance(first, dict):
        return await with_slots(png, gray, outline, first)
    if not isinstance(reading, dict):
        return first
    if not any(reading.get(s) for s in ("top", "bottom")) or not any(reading.get(s) for s in ("left", "right")):
        return first                    # an axis with no chain at all: no second look can size it
    second = await second_look(png, gray, reading, model_size=model_size)
    if isinstance(second, dict):
        second["second_look"]["first_refused"] = first
        return second
    return f"{first}; second look: {second}"


#: What the checks said about an outline this lane replaces: they describe a shape that is no longer there (②: the
#: model's path held an R3 arc that cannot span its chord, `path_geometry_invalid`, hard).
REPLACED_OUTLINE_CODES = frozenset({"path_geometry_invalid", "outline_rebuilt", "outline_self_crossing"})


def without_replaced_outline_clarify(clarify: list, ir: dict) -> list:
    """``clarify`` without what was said about the outline, when this lane has replaced it in ``ir``."""
    if ((ir.get("metadata") or {}).get("plate_from_chains") or {}).get("outline") != "polygon":
        return list(clarify)
    return [c for c in clarify if not (isinstance(c, dict) and c.get("code") in REPLACED_OUTLINE_CODES)]


#: Where a hole came from when it is a guess -- replaced by the holes placed on the printed ticks.
_GUESSED = frozenset({"", "vlm_proposed", "midline_default", "pitch_centred", "callout_layout", "chain_grid",
                      "snapped"})
_OUTLINE_KINDS = ("rect", "path", "polygon")


def outline_entity(ir: dict) -> dict | None:
    """The one outline (rect, path or polygon) the part is extruded from, or ``None``."""
    ents = [e for e in ir.get("entities") or [] if isinstance(e, dict) and e.get("kind") in _OUTLINE_KINDS]
    return ents[0] if len(ents) == 1 else None


def model_extent(ent: dict) -> tuple[float, float] | None:
    """The width and height the model gave its outline."""
    try:
        if ent.get("kind") == "rect":
            return float(ent.get("width") or 0), float(ent.get("height") or 0)
        pts = [ent.get("start")] + [s.get("to") for s in ent.get("segments") or [] if isinstance(s, dict)] \
            if ent.get("kind") == "path" else list(ent.get("points") or [])
        xs = [float(p[0]) for p in pts if isinstance(p, (list, tuple)) and len(p) >= 2]
        ys = [float(p[1]) for p in pts if isinstance(p, (list, tuple)) and len(p) >= 2]
        return (max(xs) - min(xs), max(ys) - min(ys)) if xs and ys else None
    except (TypeError, ValueError):
        return None


def apply_to_ir(ir: dict, found: dict) -> dict:
    """The part in ``ir`` given the outline its chains place and the holes its ticks place.

    The model's one outline entity becomes a polygon of the placed corners (same id, so its extrude still names
    it), sized by `chain_sum` dimensions. Holes are replaced only by placed ones: the model's guessed holes go,
    holes it read stay unless a placed hole stands on them; a dimension naming a hole nobody created is parked.
    """
    ent = outline_entity(ir)
    if ent is None or not isinstance(found, dict) or not found.get("corners"):
        return ir
    eid = str(ent.get("id") or "outline")
    w, h = float(found["width"]), float(found["height"])
    was = model_extent(ent)
    poly = {"kind": "polygon", "id": eid, "points": [[float(x), float(y)] for x, y in found["corners"]]}
    out = dict(ir)
    out["entities"] = [poly if e is ent else e for e in ir.get("entities") or []]
    dims = []
    for d in ir.get("dimensions") or []:
        root, _, prop = str((d or {}).get("target") or "").partition(".") if isinstance(d, dict) else ("", "", "")
        if root == eid and prop.lower() in ("w", "h", "width", "height"):
            continue
        dims.append(dict(d) if isinstance(d, dict) else d)
    dims += [{"type": "linear", "id": f"{eid}_chain_w", "value": w, "target": f"{eid}.w", "source": "chain_sum"},
             {"type": "linear", "id": f"{eid}_chain_h", "value": h, "target": f"{eid}.h", "source": "chain_sum"}]
    out["dimensions"] = dims
    holes = found.get("holes") or []
    record = {"from": list(was) if was else None, "to": [w, h], "outline": "polygon",
              "corners": len(found["corners"]), "holes": 0, "unplaced": int(found.get("unplaced") or 0),
              "printed_holes": int(found.get("printed_holes") or 0)}
    # Rounded corners the model drew (②: its two R3) -- the chains place corners, not radii: built square, and said.
    # An arc already turned into a straight line by the arc repair was one too.
    arcs = sum(1 for s in ent.get("segments") or [] if isinstance(s, dict) and s.get("kind") == "arc") \
        if ent.get("kind") == "path" else 0
    repaired = (ir.get("metadata") or {}).get("arc_chord_repair")
    arcs += sum(1 for v in repaired if v == eid) if isinstance(repaired, list) else 0
    if arcs:
        record["rounded_corners_square"] = arcs
    if found.get("short_lines"):
        record["short_lines"] = found["short_lines"]
    if found.get("second_look"):
        record["second_look"] = {k: v for k, v in found["second_look"].items() if k != "first_refused"}
    features = list(ir.get("features") or [])
    slots = found.get("slots") or []
    if slots:
        # the slots the chain places stand for every slot the model drew; none of those was located
        features = [f for f in features if not (isinstance(f, dict) and f.get("kind") == "feature"
                                                and str(f.get("feature_type") or "").lower() in ("slot", "obround"))]
        taken = {str(f.get("id") or "") for f in features if isinstance(f, dict)}
        n = 0
        for s in slots:
            n += 1
            while f"sc{n}" in taken:
                n += 1
            features.append({"kind": "feature", "id": f"sc{n}", "feature_type": "slot", "center": list(s["center"]),
                             "params": {"length": s["length"], "width": s["width"], "angle": s["angle"]},
                             "source": "cv", "status": "proposed", "position_source": "margin_pitch_chain"})
        out["features"] = features
        record.update(slots=len(slots), slot_size=[slots[0]["width"], slots[0]["length"]])
    elif found.get("why_no_slots"):
        record["why_no_slots"] = found["why_no_slots"]
    if holes:
        placed = [(float(x), float(y), float(d)) for x, y, d in holes]

        def _under_a_placed_hole(f: dict) -> bool:
            try:
                fx, fy = float(f["center"][0]), float(f["center"][1])
            except (KeyError, TypeError, ValueError, IndexError):
                return False
            return any((fx - px) ** 2 + (fy - py) ** 2 <= d ** 2 for px, py, d in placed)

        kept = [f for f in features
                if not (isinstance(f, dict) and f.get("kind") == "hole"
                        and (str(f.get("position_source") or "") in _GUESSED or _under_a_placed_hole(f)))]
        used = {str(f.get("id") or "") for f in kept if isinstance(f, dict)}
        new, n = [], 0
        for x, y, d in placed:
            n += 1
            while f"hc{n}" in used:
                n += 1
            new.append({"kind": "hole", "id": f"hc{n}", "center": [x, y], "diameter": d,
                        "position_source": "margin_pitch_chain"})
        out["features"] = [*kept, *new]
        record.update(holes=len(new), diameters=sorted({d for *_xy, d in placed}),
                      diameter=max(d for *_xy, d in placed), diameter_from="plate")
    elif found.get("why_no_holes"):
        record["why_no_holes"] = found["why_no_holes"]
    if holes or slots:
        declared = {str(e.get("id")) for e in out["entities"] if isinstance(e, dict) and e.get("id")}
        declared |= {str(f.get("id")) for f in out["features"] if isinstance(f, dict) and f.get("id")}
        parked = 0
        for d in out["dimensions"]:
            target = str(d.get("target") or "").strip() if isinstance(d, dict) else ""
            roots = [t.strip().split(".", 1)[0] for t in target.split(",") if t.strip()]
            if roots and all(r_ not in declared and r_.lower() not in ("thickness", "t") for r_ in roots):
                d["target"], d["id"] = "", f"{d.get('id') or 'dim'}_superseded"
                parked += 1
        if parked:
            record["dims_superseded"] = parked
    meta = dict(out.get("metadata") or {})
    meta["plate_from_chains"] = record
    # A repair recorded against the outline this replaces describes a shape no longer there (verify raises
    # `outline_rebuilt` from these records).
    for key in ("outline_rebuilt_from_extent", "arc_chord_repair", "outline_rebuilt_corner_radius"):
        held = meta.get(key)
        if isinstance(held, list) and eid in held:
            held = [v for v in held if v != eid]
        elif isinstance(held, dict) and eid in held:
            held = {k: v for k, v in held.items() if k != eid}
        else:
            continue
        if held:
            meta[key] = held
        else:
            meta.pop(key)
    out["metadata"] = meta
    out["clarify"] = without_replaced_outline_clarify(ir.get("clarify") or [], out)
    return out
