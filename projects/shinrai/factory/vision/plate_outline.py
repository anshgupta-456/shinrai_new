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
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from bar_face import INK_LEVEL, _gray, _long_lines, cv2, np
from plate_face import MATCH_MM, Box, crop_b64, side_total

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


@dataclass
class Outline:
    """A plate's drawn outline: its bounding box and its corners, in page pixels, in drawing order."""

    x0: int
    y0: int
    x1: int
    y1: int
    corners: list[tuple[int, int]]

    @property
    def box(self) -> Box:
        return Box(self.x0, self.y0, self.x1, self.y1)


def outline_faces(gray, *, min_share: float = MIN_FACE) -> list[Outline]:
    """Every region of white the drawing's lines enclose, at least ``min_share`` of the image, largest first.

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
        approx = cv2.approxPolyDP(c, 0.012 * cv2.arcLength(c, True), True).reshape(-1, 2)
        corners = [(int(p[0]), int(p[1])) for p in approx]
        found.append((area, Outline(x, y, x + bw, y + bh, corners)))
    return [o for _a, o in sorted(found, key=lambda t: -t[0])]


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


def side_anchors(ticks: list[int], chain: list[float], lo: int, hi: int) -> list[tuple[float, float]] | None:
    """``[(pixel, mm)]`` along one side: its two ends and every tick of its chain, or ``None`` when the drawn ticks
    are not exactly the chain's (one fewer than its terms between the ends)."""
    if len(chain) < 2:
        return None
    span = hi - lo
    # Drawn with both of its end ticks (each within END_TICK of an edge: a hand puts ①'s bottom-left one 20 px
    # inside the plate), or with only the ticks strictly between the ends.
    near = sorted(t for t in ticks if lo - END_TICK * span <= t <= hi + END_TICK * span)
    if len(near) == len(chain) + 1 and abs(near[0] - lo) <= END_TICK * span and abs(near[-1] - hi) <= END_TICK * span:
        inner = near[1:-1]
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
    for group in _groups(n, vert):
        own = []
        if any(abs(cs[i][1] - outline.y0) <= ON_SIDE * sy for i in group):
            own += anchors.get("top") or []
        if any(abs(cs[i][1] - outline.y1) <= ON_SIDE * sy for i in group):
            own += anchors.get("bottom") or []
        px = sum(cs[i][0] for i in group) / len(group)
        v = snap(px, (own or ax) + edges_x, sx)
        for i in group:
            mx[i] = v
    for group in _groups(n, horiz):
        own = []
        if any(abs(cs[i][0] - outline.x0) <= ON_SIDE * sx for i in group):
            own += anchors.get("left") or []
        if any(abs(cs[i][0] - outline.x1) <= ON_SIDE * sx for i in group):
            own += anchors.get("right") or []
        py = sum(cs[i][1] for i in group) / len(group)
        v = snap(py, (own or ay) + edges_y, sy)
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


def stitch(gray, outline: Outline, reading: dict | None, *, model_size: tuple[float, float] | None = None) \
        -> dict | str:
    """The outline in millimetres (corners from the bottom-left, y up) and the holes placed on its ticks, or why not."""
    if not isinstance(reading, dict):
        return "the chains around the plate could not be read"
    from plate_face import _numbers

    chains = {s: _numbers(reading.get(s)) for s in ("top", "bottom", "left", "right")}
    mw, mh = model_size if model_size else (None, None)
    width = side_total([chains["top"], chains["bottom"]], mw)
    height = side_total([chains["left"], chains["right"]], mh)
    if isinstance(width, str) or isinstance(height, str):
        return f"width: {width if isinstance(width, str) else 'ok'}; height: {height if isinstance(height, str) else 'ok'}"
    x_lo, x_hi, y_lo, y_hi = outline.x0, outline.x1, outline.y0, outline.y1
    anchors = {}
    for s in ("top", "bottom", "left", "right"):
        lo, hi = (x_lo, x_hi) if s in ("top", "bottom") else (y_lo, y_hi)
        anchors[s] = side_anchors(side_ticks(gray, outline, s), chains[s], lo, hi) if chains[s] else None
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
    for k, (cx, cy) in enumerate(outline.corners):
        mx, my = mx_of[k], my_of[k]
        if mx is None or my is None:
            return f"a corner at {cx}, {cy} px stands on no printed tick"
        pt = (round(mx, 3), round(height - my, 3))
        if not corners or pt != corners[-1]:
            corners.append(pt)
    if len(corners) > 1 and corners[0] == corners[-1]:
        corners.pop()
    if len(corners) < 3 or len(set(corners)) != len(corners):
        return "the corners do not make an outline"
    out: dict = {"width": round(float(width), 3), "height": round(float(height), 3), "corners": corners,
                 "chains": chains, "ticks": {s: bool(anchors[s]) for s in anchors}}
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


async def read_outline(png: Path, *, sheet: Path | None = None, origin: tuple[int, int] | None = None,
                       model_size: tuple[float, float] | None = None) -> dict | str:
    """The plate's cut-cornered outline and its holes, stitched from the drawn view and the chains around it."""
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
    return stitch(gray, outline, reading, model_size=model_size)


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
    if holes:
        placed = [(float(x), float(y), float(d)) for x, y, d in holes]

        def _under_a_placed_hole(f: dict) -> bool:
            try:
                fx, fy = float(f["center"][0]), float(f["center"][1])
            except (KeyError, TypeError, ValueError, IndexError):
                return False
            return any((fx - px) ** 2 + (fy - py) ** 2 <= d ** 2 for px, py, d in placed)

        kept = [f for f in ir.get("features") or []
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
    elif found.get("why_no_holes"):
        record["why_no_holes"] = found["why_no_holes"]
    meta = dict(out.get("metadata") or {})
    meta["plate_from_chains"] = record
    out["metadata"] = meta
    return out
