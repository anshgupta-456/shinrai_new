"""How round is each corner of the plate, as DRAWN? Asked of the ink, corner by corner.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. A plate read as a rectangle has four sharp corners whatever the sheet drew. On a multi-part sheet, parts drawn with rounded corners of several different radii all came out
as square-cornered rectangles, and the only trace of the radii was a number in the text that
nothing placed.

HOW. The radii the sheet can mean are a short LIST -- the ``R`` values its own text states. With
the page's mapping (`ink_frame`) each corner is judged against that list: for a candidate radius
the quarter-circle arc that would replace the corner is laid on the page and scored by how much
of it sits on ink, together with the straight edges that must run on from its ends. A corner is
rounded only when the arc is DRAWN and the sharp corner is NOT -- both halves, because a drawing
cluttered with other lines can put ink under either one alone.

TRUST. This chooses among radii the sheet already states; it never invents one. A corner whose
evidence is not decisive stays square, and a radius too small for the page's scale to tell from
a sharp corner is not judged.
"""
from __future__ import annotations

import math
import os

from engineering_parser.ink_frame import InkFrame, InkPage, TOL_PX, cv2, np, on_ink_share


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


#: The arc counts as DRAWN when at least this share of it sits on ink.
ARC_DRAWN = _num("FACTORY_CORNER_ARC_DRAWN", 0.7)
#: Only an edge run at least this long (px) beyond the arc is held to be drawn.
MIN_EDGE_RUN_PX = _num("FACTORY_CORNER_MIN_EDGE_RUN_PX", 10.0)
#: The straight edges that run on from the arc must be at least this drawn.
EDGES_DRAWN = _num("FACTORY_CORNER_EDGES_DRAWN", 0.5)
#: The arc must also sit this close to the stroke ON AVERAGE (px): a share of points within a
#: tolerance cannot tell an arc from a smaller one that touches the same two edges.
ARC_MEAN_MAX = _num("FACTORY_CORNER_ARC_MEAN_MAX", 1.35)
#: Two stated radii whose arcs sit this close (px, mean) to the stroke are not told apart.
AMBIGUOUS_MEAN_GAP = _num("FACTORY_CORNER_AMBIGUOUS_GAP", 0.25)
#: ... and the sharp corner as drawn when at least this share of its tip does.
SHARP_DRAWN = _num("FACTORY_CORNER_SHARP_DRAWN", 0.5)
#: An arc this completely drawn is believed without the sharp-corner test (see `fit_corner_radii`).
ARC_CERTAIN = _num("FACTORY_CORNER_ARC_CERTAIN", 0.97)
#: Distance (px) from a stroke CENTRE line within which a point counts as on it.
ARC_TOL_PX = _num("FACTORY_CORNER_ARC_TOL_PX", 1.5)
#: A radius is only told from a sharp corner when its arc leaves the corner by this many pixels
#: (an arc of radius R is 0.414 R from the sharp tip).
MIN_DEVIATION_PX = _num("FACTORY_CORNER_MIN_DEVIATION_PX", 2.5)
#: Pixels the corner may be searched around the mapped position (the mapping is a few px off).
SEARCH_PX = int(_num("FACTORY_CORNER_SEARCH_PX", 5))
#: How far (px) a corner whose position the edges cannot fix may sit off its mapped place.
FREE_PX = int(_num("FACTORY_CORNER_FREE_PX", 3))
#: Corner names, in the order `paths.ROUNDED_RECT_CORNERS` uses.
CORNERS = ("bottom_left", "bottom_right", "top_right", "top_left")

_SIGNS = {  # which way each edge runs from the corner, in the part's frame (x right, y up)
    "bottom_left": (1, 1), "bottom_right": (-1, 1), "top_right": (-1, -1), "top_left": (1, -1),
}


def distinct_radii(radii: list[float], scale: float, short_side_mm: float, cap: float = 0.5) -> list[float]:
    """Candidate radii, largest first: drawable on this plate, resolvable at this scale, distinct.

    ``cap`` is the share of the short side a radius may take: half for a plate whose corners may
    all be rounded (adjacent arcs would meet), the whole side for a leg whose free edge alone is.
    """
    out: list[float] = []
    for r in sorted({round(float(v), 3) for v in radii if v and v > 0}, reverse=True):
        if r > short_side_mm * cap + 1e-6:
            continue                                    # a radius that cannot fit is not a corner
        if 0.414 * r * scale < MIN_DEVIATION_PX:
            continue                                    # too small for this page to tell from sharp
        if out and abs(out[-1] - r) * scale < 2 * TOL_PX:
            continue
        out.append(r)
    return out


def outline_width_px(page: InkPage, frame: InkFrame, plate_mm: tuple[float, float]) -> float:
    """How thick the part's own outline is drawn, measured across its straight edges.

    A drawing has line weights: the part's outline is the thick one, and the extension lines and
    leaders that run through its corners are thin. The median over a handful of points on the four
    edges (away from the corners) is robust to the odd crossing line.
    """
    ink = page.ink
    if ink is None:
        return 0.0
    w, h = plate_mm
    probes = []
    for fx in (0.3, 0.5, 0.7):
        probes.append((frame.px(w * fx, 0.0), "v"))
        probes.append((frame.px(w * fx, h), "v"))
    for fy in (0.3, 0.5, 0.7):
        probes.append((frame.px(0.0, h * fy), "h"))
        probes.append((frame.px(w, h * fy), "h"))
    widths = []
    reach = 10
    for (px, py), axis in probes:
        x, y = int(round(px)), int(round(py))
        if not (reach <= x < page.width - reach and reach <= y < page.height - reach):
            continue
        strip = ink[y - reach:y + reach + 1, x] if axis == "v" else ink[y, x - reach:x + reach + 1]
        # the run of ink through the centre of the probe
        c = len(strip) // 2
        if not strip[c]:
            nearest = [i for i in range(len(strip)) if strip[i]]
            if not nearest:
                continue
            c = min(nearest, key=lambda i: abs(i - c))
        lo = hi = c
        while lo > 0 and strip[lo - 1]:
            lo -= 1
        while hi < len(strip) - 1 and strip[hi + 1]:
            hi += 1
        widths.append(hi - lo + 1)
    return float(np.median(widths)) if widths else 0.0


_STROKE_DT: dict[tuple[str, int], object] = {}


def stroke_dt(page: InkPage, width_px: float = 0.0):
    """Distance to the centre ridge of every stroke (a one-pixel line), cached per page.

    The arcs are compared against the strokes' CENTRES, so a drawn line's own width cannot make two
    neighbouring radii look like the same arc. Strokes are not filtered by weight: a part's outline
    is not uniformly thick (the same rectangle measured 2 px on one side and 4 px on another), and a
    filter set from the median removed real edges.
    """
    if cv2 is None:
        return page.dt
    key = (str(page.path), id(page))
    dt = _STROKE_DT.get(key)
    if dt is None:
        from engineering_parser.ink_frame import ridge_mask

        dt = cv2.distanceTransform(cv2.bitwise_not(ridge_mask(page)), cv2.DIST_L2, 3)
        if len(_STROKE_DT) >= 6:
            _STROKE_DT.pop(next(iter(_STROKE_DT)))
        _STROKE_DT[key] = dt
    return dt


def _corner_geometry(frame: InkFrame, plate_mm: tuple[float, float], corner: str):
    w, h = plate_mm
    sx, sy = _SIGNS[corner]
    cx_mm = 0.0 if sx > 0 else w
    cy_mm = 0.0 if sy > 0 else h
    cx, cy = frame.px(cx_mm, cy_mm)
    # unit vectors in PAGE pixels: along the x edge into the plate, along the y edge into the plate
    return cx, cy, (float(sx), 0.0), (0.0, -float(sy))


def _edge_room(frame: InkFrame, plate_mm: tuple[float, float]) -> tuple[float, float]:
    """Pixels available along the x edge and along the y edge before the plate ends."""
    return frame.scale * plate_mm[0], frame.sy * plate_mm[1]


def _mean_dt(dt, xs, ys) -> float:
    """The mean distance (px, capped) from points to the nearest stroke -- how far off the arc is ON AVERAGE."""
    h, w = dt.shape
    xi = np.clip(np.rint(xs).astype(np.int64), 0, w - 1)
    yi = np.clip(np.rint(ys).astype(np.int64), 0, h - 1)
    return float(np.minimum(dt[yi, xi], 4.0).mean())


def _scores(dt, cx: float, cy: float, u, v, rx: float, ry: float,
            room: tuple[float, float] = (1e9, 1e9)) -> tuple[float, float, float, float]:
    """``(arc_share, edges_share, sharp_tip_share, arc_mean_distance)`` for a corner at ``(cx, cy)``.

    ``rx`` / ``ry`` are the radius in pixels along the x edge and along the y edge (they differ when
    the drawing is not to one scale on both axes). ``room`` clips the straight edges that must run
    on from the arc to the plate's own extent. The sharp-corner test looks at the edges a little way
    in from the tip, not at the tip itself -- a radius is usually called out with a leader running
    along the corner's diagonal, which puts ink exactly on the tip of a corner that is round -- and
    needs BOTH edges drawn there: an extension line can continue ONE edge past a rounded corner.
    """
    phi = np.linspace(0.15, 0.85, 14) * (math.pi / 2.0)
    ax = cx + rx * u[0] + ry * v[0] - rx * u[0] * np.cos(phi) - ry * v[0] * np.sin(phi)
    ay = cy + rx * u[1] + ry * v[1] - rx * u[1] * np.cos(phi) - ry * v[1] * np.sin(phi)
    ex: list = []
    ey: list = []
    for vec, r_px, avail in ((u, rx, room[0]), (v, ry, room[1])):
        hi = min(2.0 * r_px, 0.98 * avail)
        if hi - 1.15 * r_px >= MIN_EDGE_RUN_PX:           # a few pixels of edge say nothing
            t = np.linspace(1.15 * r_px, hi, 8)
            ex.append(cx + t * vec[0])
            ey.append(cy + t * vec[1])
    # the arc itself, and (separately) the straight edges that must run on from it
    arc = on_ink_share(dt, ax, ay, ARC_TOL_PX)
    edges = on_ink_share(dt, np.concatenate(ex), np.concatenate(ey), ARC_TOL_PX * 1.5) if ex else 1.0
    mean_dt = _mean_dt(dt, ax, ay)
    shares = []
    for vec, r_px in ((u, rx), (v, ry)):
        t = np.linspace(0.2 * r_px, 0.35 * r_px, 4)
        shares.append(on_ink_share(dt, cx + t * vec[0], cy + t * vec[1], ARC_TOL_PX))
    return arc, edges, min(shares), mean_dt


def _edge_offset(dt, cx: float, cy: float, u, v, rx: float, ry: float,
                 room: tuple[float, float] = (1e9, 1e9)) -> tuple[int, int]:
    """Where the corner really is, from the two straight edges alone (never from the arc).

    The x edge fixes the corner's offset ACROSS it, the y edge its offset across that one. The
    arc is judged at a position the arc did not choose: let the arc pick its own offset and a
    square corner can shift until a round one fits.
    """
    best = []
    for axis in (0, 1):
        vec, r_px, avail = (u, rx, room[0]) if axis == 0 else (v, ry, room[1])
        t = np.linspace(1.15 * r_px, max(1.2 * r_px, min(2.0 * r_px, 0.98 * avail)), 8)
        scored = []
        for d in range(-SEARCH_PX, SEARCH_PX + 1):
            if axis == 0:     # the x edge runs along u: its offset is in y
                share = on_ink_share(dt, cx + t * vec[0], cy + d + t * vec[1])
            else:             # the y edge runs along v: its offset is in x
                share = on_ink_share(dt, cx + d + t * vec[0], cy + t * vec[1])
            scored.append((share, -abs(d), d))
        best.append(max(scored)[2])
    return best[1], best[0]


def fit_corner_radii(
    page: InkPage, frame: InkFrame | None, plate_mm: tuple[float, float], candidates: list[float],
    *, cap: float = 0.5,
) -> dict[str, float]:
    """``{corner: radius mm}`` for every corner the ink shows rounded; square corners are absent.

    Each candidate arc is laid on the corner, positioned by the plate's two edges (never by the arc),
    and compared with the stroke CENTRE lines (a one-pixel ridge, so a drawn line's own width does not
    make neighbouring radii look alike). The arc must be drawn, must lie close to the stroke on
    average, and the sharp corner must NOT be: the edges a little way in from the tip have to be
    missing on at least one side. Two stated radii that fit alike leave the corner square.
    """
    if np is None or frame is None or not page.ok:
        return {}
    sizes = distinct_radii(candidates, frame.scale, min(plate_mm), cap)
    if not sizes:
        return {}
    out: dict[str, float] = {}
    width = outline_width_px(page, frame, plate_mm)
    dt = stroke_dt(page, width)
    room = _edge_room(frame, plate_mm)
    # How far an arc must sit from the plate's straight edges before it can be told from the sharp
    # corner: its mid-point is 0.293 R in from both edges, and a drawn line is `width` thick.
    need_px = ARC_TOL_PX + 0.5 * width + 1.0
    for corner in CORNERS:
        cx0, cy0, u, v = _corner_geometry(frame, plate_mm, corner)
        # the position comes from the edges BEYOND the largest candidate arc: nearer the corner the
        # edges of a bigger round do not exist, and a position taken from them would be noise
        dx, dy = _edge_offset(dt, cx0, cy0, u, v, sizes[0] * frame.scale, sizes[0] * frame.sy, room)
        passing: list[tuple[float, float]] = []                       # (mean distance, radius)
        for r in sizes:
            # An edge too short beyond the arc (a radius nearly as big as the plate's own side) cannot
            # fix the corner's position across it: that offset is left free, a few pixels either way.
            free_x = room[1] - 1.15 * r * frame.sy < MIN_EDGE_RUN_PX
            free_y = room[0] - 1.15 * r * frame.scale < MIN_EDGE_RUN_PX
            arc, edges, tip, mean_dt = max(
                (_scores(dt, cx0 + dx + ox, cy0 + dy + oy, u, v, r * frame.scale, r * frame.sy, room)
                 for ox in (range(-FREE_PX, FREE_PX + 1) if free_x else (0,))
                 for oy in (range(-FREE_PX, FREE_PX + 1) if free_y else (0,))),
                key=lambda sc: (sc[0] >= ARC_DRAWN, -sc[3]),
            )
            # An arc drawn all the way round needs no second opinion -- extension lines can run through
            # a rounded corner's tip along BOTH of its edges -- but only when it can be told from the
            # sharp corner at all: a small arc lies within a thick line's own width of the two edges
            # it replaces, and then only the tip can decide.
            sure = arc >= ARC_CERTAIN and 0.293 * r * min(frame.scale, frame.sy) >= need_px
            if arc >= ARC_DRAWN and mean_dt <= ARC_MEAN_MAX and edges >= EDGES_DRAWN and (tip <= SHARP_DRAWN or sure):
                passing.append((mean_dt, r))
        if not passing:
            continue
        passing.sort()
        # Two STATED radii that fit as well as each other are not told apart by this page: a corner is
        # left alone rather than given one of them by the order of the list.
        if len(passing) > 1 and passing[1][0] - passing[0][0] < AMBIGUOUS_MEAN_GAP:
            continue
        out[corner] = passing[0][1]
    return out
