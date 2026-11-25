"""Where is the part on the page, in millimetres? Found from the holes themselves.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Every lane that judges a drawn SYMBOL -- a slot against a circle, a hole's drawn size, a
rounded corner -- needs the page-to-millimetre mapping, and the only source was the part's
contour (`detect_part_outline`). On a thin strip that contour is lost: the strip's outline merges
with the dimension lines around it and the detector's "too long and thin" filter drops it
(on a long thin strip the contours found were clusters of the wrong proportions).
Hough circles are no better on a fax -- hundreds of candidates from text and arrowheads.

WHAT WORKS is to match the WHOLE hole pattern at once. The pattern is already known in
millimetres (the chains and callouts placed it), it is highly structured (a handful of equal rings
on a regular layout), and a ring's interior is empty between its centre lines -- which an arrowhead
is not. So: lay the pattern on the page as a template (rings positive, ring interiors negative),
correlate it over a range of scales, refine the best few placements at full resolution hole by
hole, and take the one where the MOST holes sit on their rings. The result is `(scale, tx, ty)`.

PERIODIC PATTERNS ARE AMBIGUOUS BY ONE STEP: shifting a column of equal holes by one pitch aligns
all but one of them. That is why the refinement scores every hole separately and the choice is made
on the share of holes that fit, never on the correlation peak alone.

TRUST. This owns a MAPPING, nothing else: it reads no number and places no hole. It returns
``None`` -- and every caller then changes nothing -- unless a clear majority of the holes sit on
rings at the fitted scale.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path

try:
    import cv2
    import numpy as np
except ImportError:  # pragma: no cover — additive; callers degrade
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


#: At least this many holes are needed to fix a scale and a position: fewer cannot tell a
#: pattern from a coincidence.
MIN_HOLES = int(_num("FACTORY_INK_FRAME_MIN_HOLES", 4))
#: The pattern may not be more than this many holes: a perforated sheet is not a pattern match.
MAX_HOLES = int(_num("FACTORY_INK_FRAME_MAX_HOLES", 48))
#: The mean ring fit a frame must reach. Low on purpose: the pattern's diameters are only the
#: current guesses, and a slot drawn against a circle template fits poorly. What makes a frame
#: believable is the INDEPENDENT confirmation below, not this number.
MIN_FIT = _num("FACTORY_INK_FRAME_MIN_FIT", 0.40)
#: The plate's own rectangle, predicted by a candidate mapping, must be drawn on the page: at least
#: this many of its four edges must sit on ink. Observed: the true mappings had 2-3
#: edges at 0.84-1.00, every false lock (text, arrowheads) none above 0.49 -- it is the one cue
#: a lock onto clutter cannot fake, because it needs a long straight line exactly where the
#: part's edge should be.
MIN_EDGES_OK = int(_num("FACTORY_INK_FRAME_MIN_EDGES", 2))
EDGE_OK = _num("FACTORY_INK_FRAME_EDGE_OK", 0.75)
EDGE_TOL_PX = _num("FACTORY_INK_FRAME_EDGE_TOL_PX", 2.0)
#: A scanned sheet is a little skewed, so a LONG edge drifts from a straight prediction by a few
#: pixels (3 px over 1500 on a measured sheet): its tolerance grows with its length.
EDGE_TILT_FRAC = _num("FACTORY_INK_FRAME_EDGE_TILT", 0.003)
#: Pixels a ring point may sit from ink and still count as on it.
TOL_PX = _num("FACTORY_INK_FRAME_TOL_PX", 1.5)
#: How much the fit must COLLAPSE when the whole pattern is shifted by about two ring radii.
#: A real pattern is a sharp peak; a lock onto clutter (text, arrowheads) stays high everywhere.
#: Observed: a false lock scored higher than the true placement on the
#: same page, and only this separated them.
MIN_CONTRAST = _num("FACTORY_INK_FRAME_MIN_CONTRAST", 0.20)
#: A hole's ring must be at least this many pixels in radius to be matched at all.
MIN_RING_PX = _num("FACTORY_INK_FRAME_MIN_RING_PX", 4.0)
#: The longest side the coarse scale search runs at (the refinement runs at full resolution).
SEARCH_SIDE = int(_num("FACTORY_INK_FRAME_SEARCH_SIDE", 1400))
#: Coarse peaks refined at full resolution, per scale band (so no band is crowded out) ...
PEAKS_PER_BAND = int(_num("FACTORY_INK_FRAME_PEAKS_PER_BAND", 6))
#: ... and in all.
TOP_PEAKS = int(_num("FACTORY_INK_FRAME_TOP_PEAKS", 40))
#: Candidates polished (and then judged by the plate's edges).
POLISH_CANDIDATES = int(_num("FACTORY_INK_FRAME_POLISH_CANDIDATES", 6))
#: Local maxima kept from each scale's correlation map.
PEAKS_PER_SCALE = int(_num("FACTORY_INK_FRAME_PEAKS_PER_SCALE", 3))
#: Width of a scale band in the coarse search (a ratio).
SCALE_BAND = _num("FACTORY_INK_FRAME_SCALE_BAND", 1.25)
#: Ratio between successive coarse scales (a 2 % step).
SCALE_STEP = _num("FACTORY_INK_FRAME_SCALE_STEP", 1.02)
#: Points on each ring when scoring.
RING_POINTS = 48


@dataclass(frozen=True)
class InkFrame:
    """The page-to-millimetre mapping: ``px = tx + scale * x_mm``, ``py = ty - scale * y_mm``.

    The part's frame has its origin bottom-left with y UP (the IR's), the page's has y DOWN.
    """

    scale: float        # pixels per millimetre
    tx: float
    ty: float
    fit: float          # mean ring fit over the holes at this mapping
    source: str = "holes"
    edges: tuple[float, ...] = ()   # ink support of the plate's four edges (bottom, right, top, left)
    scale_y: float = 0.0            # pixels per mm up the page when it differs from ``scale`` (0 = same)

    @property
    def sy(self) -> float:
        return self.scale_y or self.scale

    def px(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        return self.tx + self.scale * x_mm, self.ty - self.sy * y_mm


class InkPage:
    """One page's ink and its distance-to-ink field, computed once and shared by every lane."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.ink = None
        self.dt = None
        self.height = self.width = 0
        if cv2 is None or np is None:
            return
        gray = cv2.imread(str(self.path), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            return
        self.height, self.width = gray.shape[:2]
        _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        self.ink = ink
        self.dt = cv2.distanceTransform(cv2.bitwise_not(ink), cv2.DIST_L2, 3)

    @property
    def ok(self) -> bool:
        return self.dt is not None


_CACHE: dict[tuple[str, int], InkPage] = {}


def load_page(path: Path) -> InkPage:
    """The page's ink field, cached per (path, mtime) -- several lanes ask for the same page."""
    try:
        key = (str(path), Path(path).stat().st_mtime_ns)
    except OSError:
        return InkPage(Path(path))
    page = _CACHE.get(key)
    if page is None:
        if len(_CACHE) >= 8:
            _CACHE.pop(next(iter(_CACHE)))
        page = _CACHE[key] = InkPage(Path(path))
    return page


def ring_points(cx: float, cy: float, radius: float, n: int = RING_POINTS):
    a = np.linspace(0.0, 2.0 * math.pi, n, endpoint=False)
    return cx + radius * np.cos(a), cy - radius * np.sin(a)


def on_ink_share(dt, xs, ys, tol: float = TOL_PX) -> float:
    """The share of points within ``tol`` pixels of ink."""
    h, w = dt.shape
    xi = np.clip(np.rint(xs).astype(np.int64), 0, w - 1)
    yi = np.clip(np.rint(ys).astype(np.int64), 0, h - 1)
    inside = (xs >= 0) & (xs <= w - 1) & (ys >= 0) & (ys <= h - 1)
    return float(((dt[yi, xi] <= tol) & inside).mean())


def _coarse_peaks(page: InkPage, holes, plate_mm):
    """Candidate ``(correlation, scale, top-left px of the mm point (xmin, ymax))`` at full res."""
    f = min(1.0, SEARCH_SIDE / float(max(page.height, page.width)))
    small = cv2.resize(page.ink, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1.0 else page.ink
    field = cv2.GaussianBlur(small.astype(np.float32) / 255.0, (0, 0), 1.0)
    xs = [h[0] for h in holes]
    ys = [h[1] for h in holes]
    dmax = max(h[2] for h in holes)
    dmin = min(h[2] for h in holes)
    pw, ph = plate_mm
    s_max = min(page.width / max(pw, 1e-6), page.height / max(ph, 1e-6)) * 1.05
    s = s_max * 0.08
    found = []
    while s <= s_max:
        sf = s * f
        if dmin / 2.0 * s >= MIN_RING_PX and dmin / 2.0 * sf >= 2.5:
            wpx = int((max(xs) - min(xs) + dmax) * sf) + 8
            hpx = int((max(ys) - min(ys) + dmax) * sf) + 8
            if 6 < wpx < field.shape[1] and 6 < hpx < field.shape[0]:
                tpl = np.zeros((hpx, wpx), np.float32)
                pad = 4 + dmax * sf / 2.0
                for x, y, d in holes:
                    cx, cy = (x - min(xs)) * sf + pad, (max(ys) - y) * sf + pad
                    rr = max(1, int(round(d / 2.0 * sf)))
                    cv2.circle(tpl, (int(round(cx)), int(round(cy))), rr, 1.0, 1, cv2.LINE_AA)
                    for ang in (45, 135, 225, 315):          # an arrowhead is dense here; a ring is not
                        qx = int(round(cx + 0.5 * rr * math.cos(math.radians(ang))))
                        qy = int(round(cy - 0.5 * rr * math.sin(math.radians(ang))))
                        if 0 <= qx < wpx and 0 <= qy < hpx:
                            tpl[qy, qx] = -1.0
                positive = float((tpl > 0).sum())
                if positive > 0:
                    resp = cv2.matchTemplate(field, tpl, cv2.TM_CCORR) / positive
                    # THE BEST PEAK OF EACH COLUMN of the page, not the best few overall: a column of
                    # arrowheads has a strong local maximum at every station shift, and those repeats
                    # would fill every slot and crowd out a second, real, location.
                    block = max(8, wpx)
                    for c0 in range(0, resp.shape[1], block):
                        sub = resp[:, c0:c0 + block]
                        if sub.size == 0:
                            continue
                        _, peak, _, loc = cv2.minMaxLoc(sub)
                        if peak > 0:
                            found.append((float(peak), s, (c0 + loc[0] + pad) / f, (loc[1] + pad) / f))
        s *= SCALE_STEP
    # THE BEST PEAK OF EACH SCALE BAND, not the best peaks overall: the correlation favours small
    # scales (more ring pixels per unit, more text to land on), so the top of one global ranking is
    # all one band and the true scale is crowded out.
    #
    # AND SEVERAL PER BAND, because a lock onto an arrowhead column OUTSCORES the true rings on the
    # correlation: a filled arrowhead has ink all round a small ring. Which peak is real is decided
    # later, by the plate's own edges, so the true one must survive until then.
    per_band: dict[int, list[tuple[float, float, float, float]]] = {}
    for cand in sorted(found, reverse=True):
        band = int(math.log(cand[1]) / math.log(SCALE_BAND))
        kept = per_band.setdefault(band, [])
        if len(kept) < PEAKS_PER_BAND and all(abs(cand[2] - c[2]) > 20 for c in kept):    # a distinct COLUMN
            kept.append(cand)
    return sorted((c for v in per_band.values() for c in v), reverse=True)[:TOP_PEAKS]


#: Interior sample points of a ring (as a share of its radius, and angles): between the centre
#: lines, where a real ring is empty and an arrowhead or a letter is not.
_INTERIOR_R = 0.5
_INTERIOR_ANGLES = np.deg2rad([22.5, 67.5, 112.5, 157.5, 202.5, 247.5, 292.5, 337.5]) if np is not None else None
#: How much ink inside a ring costs, against the ring itself.
INTERIOR_PENALTY = _num("FACTORY_INK_FRAME_INTERIOR_PENALTY", 0.5)


def _tol_for(radius_px: float) -> float:
    """Tolerance scaled to the ring: a fixed 1.5 px on a 7 px ring is 21 % of it."""
    return max(1.0, min(TOL_PX, 0.10 * radius_px))


def _hole_fit(dt, cx, cy, radius_px: float):
    """Fit of one ring at (cx, cy) -- arrays allowed for cx, cy -- as ring-on-ink minus interior ink.

    Returns an array shaped like ``cx``. Both terms are shares in [0, 1]; the result is clipped at 0.
    """
    h, w = dt.shape
    tol = _tol_for(radius_px)
    a = np.linspace(0.0, 2.0 * math.pi, RING_POINTS, endpoint=False)
    cx = np.asarray(cx, dtype=np.float64)
    cy = np.asarray(cy, dtype=np.float64)
    px = cx[..., None] + radius_px * np.cos(a)
    py = cy[..., None] - radius_px * np.sin(a)
    xi = np.clip(np.rint(px).astype(np.int64), 0, w - 1)
    yi = np.clip(np.rint(py).astype(np.int64), 0, h - 1)
    ring = (dt[yi, xi] <= tol).mean(axis=-1)
    qx = cx[..., None] + _INTERIOR_R * radius_px * np.cos(_INTERIOR_ANGLES)
    qy = cy[..., None] - _INTERIOR_R * radius_px * np.sin(_INTERIOR_ANGLES)
    qxi = np.clip(np.rint(qx).astype(np.int64), 0, w - 1)
    qyi = np.clip(np.rint(qy).astype(np.int64), 0, h - 1)
    inside = (dt[qyi, qxi] <= tol).mean(axis=-1)
    # The interior only speaks for a ring big enough to HAVE an empty interior: at a 7 px radius
    # the stroke and the centre cross fill it, so the cue fades in between 8 and 18 px.
    weight = INTERIOR_PENALTY * min(1.0, max(0.0, (radius_px - 8.0) / 10.0))
    return np.clip(ring - weight * inside, 0.0, 1.0)


def _mean_fit(page: InkPage, holes, s: float, tx: float, ty: float) -> float:
    """The mean over holes of each ring's fit, at one mapping."""
    total = 0.0
    for x, y, d in holes:
        total += float(_hole_fit(page.dt, tx + s * x, ty - s * y, d / 2.0 * s))
    return total / len(holes)


def _contrast(page: InkPage, holes, s: float, tx: float, ty: float, fit: float) -> float:
    """How far the fit collapses when the whole pattern is moved about two ring radii away."""
    r = float(np.median([d for _, _, d in holes])) / 2.0 * s
    step = 2.0 * r
    shifts = [(step, 0), (-step, 0), (0, step), (0, -step),
              (0.7 * step, 0.7 * step), (-0.7 * step, 0.7 * step),
              (0.7 * step, -0.7 * step), (-0.7 * step, -0.7 * step)]
    around = [_mean_fit(page, holes, s, tx + dx, ty + dy) for dx, dy in shifts]
    return fit - float(np.mean(around))


def _refine(page: InkPage, holes, cand):
    """The best ``(score, fit, scale, tx, ty)`` near one coarse peak; score = fit - shifted fit."""
    _, s0, ox, oy = cand
    xmin = min(h[0] for h in holes)
    ymax = max(h[1] for h in holes)
    off = np.arange(-8, 9, 2)
    best = None
    for k in (0.97, 0.985, 1.0, 1.015, 1.03):
        s = s0 * k
        tx0 = ox - s * xmin
        ty0 = oy + s * ymax
        gx, gy = np.meshgrid(off, off)
        fits = np.zeros(gx.shape)
        for x, y, d in holes:
            fits += _hole_fit(page.dt, tx0 + s * x + gx, ty0 - s * y + gy, d / 2.0 * s)
        mean_fit = fits / len(holes)
        j = np.unravel_index(int(np.argmax(mean_fit)), mean_fit.shape)
        score = float(mean_fit[j])
        if best is None or score > best[0]:
            best = (score, s, tx0 + float(gx[j]), ty0 + float(gy[j]))
    fit, s, tx, ty = best
    return (_contrast(page, holes, s, tx, ty, fit), fit, s, tx, ty)


def edge_supports(page: InkPage, s: float, tx: float, ty: float, w_mm: float, h_mm: float,
                  samples: int = 200, sy: float | None = None) -> tuple[float, ...]:
    """The share of each of the plate's four edges (bottom, right, top, left) that sits on ink.

    ``sy`` is the pixels-per-mm up the page when the drawing is not to one scale on both axes.
    """
    sy = s if sy is None else sy
    out = []
    for x0, y0, x1, y1 in ((0, 0, w_mm, 0), (w_mm, 0, w_mm, h_mm), (w_mm, h_mm, 0, h_mm), (0, h_mm, 0, 0)):
        t = np.linspace(0.0, 1.0, samples)
        tol = max(EDGE_TOL_PX, EDGE_TILT_FRAC * s * math.hypot(x1 - x0, y1 - y0))
        out.append(on_ink_share(page.dt, tx + s * (x0 + (x1 - x0) * t), ty - sy * (y0 + (y1 - y0) * t), tol))
    return tuple(out)


def _score_grid(page: InkPage, holes, plate_mm, s: float, tx0: float, ty0: float, gx, gy, samples: int = 60):
    """Ring fit + half the mean plate-edge support at every ``(tx0 + gx, ty0 + gy)``, vectorised."""
    fits = np.zeros(gx.shape)
    for x, y, d in holes:
        fits += _hole_fit(page.dt, tx0 + gx + s * x, ty0 + gy - s * y, d / 2.0 * s)
    fits /= len(holes)
    h, w = page.dt.shape
    t = np.linspace(0.0, 1.0, samples)
    w_mm, h_mm = plate_mm
    edge_sum = np.zeros(gx.shape)
    for x0, y0, x1, y1 in ((0, 0, w_mm, 0), (w_mm, 0, w_mm, h_mm), (w_mm, h_mm, 0, h_mm), (0, h_mm, 0, 0)):
        tol = max(EDGE_TOL_PX, EDGE_TILT_FRAC * s * math.hypot(x1 - x0, y1 - y0))
        px = tx0 + gx[..., None] + s * (x0 + (x1 - x0) * t)
        py = ty0 + gy[..., None] - s * (y0 + (y1 - y0) * t)
        xi = np.clip(np.rint(px).astype(np.int64), 0, w - 1)
        yi = np.clip(np.rint(py).astype(np.int64), 0, h - 1)
        inside = (px >= 0) & (px <= w - 1) & (py >= 0) & (py <= h - 1)
        edge_sum += ((page.dt[yi, xi] <= tol) & inside).mean(axis=-1)
    return fits + 0.5 * edge_sum / 4.0


def edges_confirm(edges: tuple[float, ...], plate_mm: tuple[float, float]) -> bool:
    """Whether the plate's predicted edges are drawn: enough of them, INCLUDING a long one.

    Two short edges are not evidence -- almost any pair of vertical lines on a page satisfies them
    (a false frame at a fifth of the true scale was confirmed by its two 49 px ends). The part's
    real extent is what a coincidence cannot fake, so at least one of the long edges must be drawn.
    """
    if len(edges) != 4:
        return False
    w_mm, h_mm = plate_mm
    lengths = (w_mm, h_mm, w_mm, h_mm)                    # bottom, right, top, left
    longest = max(lengths)
    ok = [e >= EDGE_OK for e in edges]
    long_ok = any(o and ln >= 0.5 * longest for o, ln in zip(ok, lengths))
    return sum(ok) >= MIN_EDGES_OK and long_ok


def _polish(page: InkPage, holes, plate_mm, s0: float, tx0: float, ty0: float):
    """Nudge a mapping to where rings AND plate edges sit best on ink together.

    Two stages -- a wide coarse search, then a fine one around its best -- because the rings of a
    pattern that includes slots pull the first estimate a few pixels off the plate's true edges.
    """
    best = (-1.0, s0, tx0, ty0)
    for ks, offs, step in (((0.98, 1.0, 1.02), 15, 3), ((0.995, 1.0, 1.005), 3, 1)):
        _, sc, txc, tyc = best
        rng = np.arange(-offs, offs + 1, step, dtype=np.float64)
        gx, gy = np.meshgrid(rng, rng)
        for k in ks:
            grid = _score_grid(page, holes, plate_mm, sc * k, txc, tyc, gx, gy)
            j = np.unravel_index(int(np.argmax(grid)), grid.shape)
            if float(grid[j]) > best[0]:
                best = (float(grid[j]), sc * k, txc + float(gx[j]), tyc + float(gy[j]))
    return best[1], best[2], best[3]


def find_frame_from_holes(
    page: InkPage, holes: list[tuple[float, float, float]], plate_mm: tuple[float, float]
) -> InkFrame | None:
    """The mapping that puts the most holes on drawn rings, or ``None``.

    ``holes`` are ``(x mm, y mm, diameter mm)`` in the plate's frame (origin bottom-left, y up);
    ``plate_mm`` bounds the scale search (the part has to fit on the page).
    """
    if cv2 is None or np is None or not page.ok:
        return None
    if not (MIN_HOLES <= len(holes) <= MAX_HOLES):
        return None
    if plate_mm[0] <= 0 or plate_mm[1] <= 0:
        return None
    try:
        peaks = _coarse_peaks(page, holes, plate_mm)
        scored = [_refine(page, holes, c) for c in peaks]
    except Exception:  # noqa: BLE001 — a page we cannot analyse has no frame
        return None
    scored = [s for s in scored if s is not None]
    if not scored:
        return None
    # The few best candidates that clear the cheap bars are POLISHED and then judged by the
    # independent confirmation: the plate's own rectangle must be drawn where the mapping puts it.
    # THE PLATE'S OWN EDGES ARE THE FILTER. A correlation or ring fit alone cannot tell a hole
    # pattern from a column of arrowheads; a 500 mm line at exactly the right place can. Every
    # candidate worth looking at is POLISHED first (a raw peak is a few pixels off the true
    # placement, and a strict edge test would reject the truth), and the edges decide afterwards.
    # RANKED BY CONTRAST (how sharply the fit collapses off the placement), one per page column:
    # raw fit favours clutter over a pattern that includes slots, and one column cannot take every slot.
    pool = sorted((c for c in scored if c[1] >= MIN_FIT), key=lambda c: c[0], reverse=True)
    distinct = []
    for c in pool:                                      # best fit first: one candidate per page column
        if all(abs(c[3] - d[3]) > 20 for d in distinct):
            distinct.append(c)
        if len(distinct) >= POLISH_CANDIDATES:
            break
    accepted = []
    for _contrast, _fit, scale, tx, ty in distinct:
        scale, tx, ty = _polish(page, holes, plate_mm, scale, tx, ty)
        edges = edge_supports(page, scale, tx, ty, plate_mm[0], plate_mm[1])
        if edges_confirm(edges, plate_mm):
            mf = _mean_fit(page, holes, scale, tx, ty)
            if mf >= MIN_FIT:
                accepted.append((mf + 0.5 * float(np.mean(edges)), InkFrame(
                    scale=scale, tx=tx, ty=ty, fit=mf, edges=edges)))
    if not accepted:
        return None
    return max(accepted, key=lambda t: t[0])[1]


#: A part's own contour is believed only if the page is drawn to ONE scale (the two axes agree).
OUTLINE_SCALE_AGREE = _num("FACTORY_INK_FRAME_OUTLINE_AGREE", 0.10)


def ridge_mask(page: InkPage, min_half_width: float = 0.0):
    """The centre ridge of every stroke: ink pixels no nearer a background pixel than their neighbours.

    Unlike an erosion this has no half-pixel bias (a 2 px line keeps both its pixels), and a 1 px line
    keeps itself. ``min_half_width`` keeps only ridges at least that far (px) from the background, i.e.
    strokes at least twice as thick -- the way to drop extension lines and leaders drawn thinner than
    the part's outline.
    """
    inner = cv2.distanceTransform(page.ink, cv2.DIST_L2, 3)
    local_max = cv2.dilate(inner, np.ones((3, 3), np.uint8))
    return ((page.ink > 0) & (inner >= 0.85 * local_max) & (inner >= min_half_width)).astype(np.uint8) * 255


def core_dt(page: InkPage):
    """Distance to the centre ridge of every stroke, or ``None`` without OpenCV."""
    if getattr(page, "_core_done", False):
        return page._core_dt
    dt = None
    if cv2 is not None and page.ink is not None:
        dt = cv2.distanceTransform(cv2.bitwise_not(ridge_mask(page)), cv2.DIST_L2, 3)
    page._core_dt = dt
    page._core_done = True
    return dt


def edge_alignment(page: InkPage, s: float, tx: float, ty: float, w_mm: float, h_mm: float,
                   samples: int = 60, sy: float | None = None, dt=None) -> tuple[float, ...]:
    """How exactly each of the four edges lies ON a stroke, ``1`` being dead centre.

    ``edge_supports`` forgives a page that is rotated a little (the tolerance grows with the edge's
    length), which is right for deciding whether a plate is drawn there at all and wrong for finding
    its corners, which need the line to within a pixel or so. This is the smooth version: the mean of
    ``exp(-(distance / 1.5 px) ** 2)`` over the edge's points.
    """
    sy = s if sy is None else sy
    dt = page.dt if dt is None else dt
    h, w = dt.shape
    out = []
    for x0, y0, x1, y1 in ((0, 0, w_mm, 0), (w_mm, 0, w_mm, h_mm), (w_mm, h_mm, 0, h_mm), (0, h_mm, 0, 0)):
        t = np.linspace(0.05, 0.95, samples)
        xs = tx + s * (x0 + (x1 - x0) * t)
        ys = ty - sy * (y0 + (y1 - y0) * t)
        xi = np.clip(np.rint(xs).astype(np.int64), 0, w - 1)
        yi = np.clip(np.rint(ys).astype(np.int64), 0, h - 1)
        inside = (xs >= 0) & (xs <= w - 1) & (ys >= 0) & (ys <= h - 1)
        out.append(float((np.exp(-(dt[yi, xi] / 1.5) ** 2) * inside).mean()))
    return tuple(out)


#: A drawing's two axes are never further apart in scale than this (measured: a few percent).
ANISOTROPY_LIMIT = _num("FACTORY_INK_FRAME_ANISOTROPY", 0.12)


def _isotropic_enough(sx: float, sy: float) -> bool:
    return abs(sy / sx - 1.0) <= ANISOTROPY_LIMIT


def refine_to_edges(page: InkPage, frame: InkFrame, plate_mm: tuple[float, float]) -> InkFrame:
    """The same mapping nudged to where the plate's four edges sit best on the ink.

    A contour's bounding box is a stroke's width off the true outline and its scale up to a couple
    of percent off, which is several pixels at the far corner; the lanes that judge a CORNER need the
    corner. The x mapping is fitted from the vertical edges and the y mapping from the horizontal
    ones, alternately; ties go to the smallest move, so a mapping already on its edges stays put.
    """
    if cv2 is None or np is None or not page.ok:
        return frame
    w_mm, h_mm = plate_mm
    sx, sy, tx, ty = frame.scale, frame.sy, frame.tx, frame.ty

    dt = core_dt(page)
    if dt is None:
        dt = page.dt

    def support(sx_, sy_, tx_, ty_):
        return edge_alignment(page, sx_, tx_, ty_, w_mm, h_mm, samples=60, sy=sy_, dt=dt)

    # a coarse pass over scale and position, then a fine one; the ratio grids include 1 exactly so a
    # mapping that is already right is not moved by the quantisation of the search
    # (the first pass reaches +-10 %: a thin strip is a few pixels wide on the reduced page the rectangle
    # search runs on, so its coarse scale can be that far off)
    for ratios, reach in (
        (1.0 + 0.01 * np.arange(-10, 11), 10), (1.0 + 0.003 * np.arange(-5, 6), 5),
        (1.0 + 0.0007 * np.arange(-5, 6), 2),
    ):
        for _round in range(2):
            best = None
            for kx in ratios:
                if not _isotropic_enough(sx * kx, sy):
                    continue
                for dx in range(-reach, reach + 1):
                    e = support(sx * kx, sy, tx + dx, ty)
                    sc = e[1] + e[3] - 1e-3 * (abs(dx) + 100 * abs(kx - 1))
                    if best is None or sc > best[0]:
                        best = (sc, sx * kx, tx + dx)
            _, sx, tx = best
            best = None
            for ky in ratios:
                if not _isotropic_enough(sx, sy * ky):
                    continue
                for dy in range(-reach, reach + 1):
                    e = support(sx, sy * ky, tx, ty + dy)
                    sc = e[0] + e[2] - 1e-3 * (abs(dy) + 100 * abs(ky - 1))
                    if best is None or sc > best[0]:
                        best = (sc, sy * ky, ty + dy)
            _, sy, ty = best
    edges = edge_supports(page, sx, tx, ty, w_mm, h_mm, sy=sy)
    # An axis whose scale differs from the other's is believed only where BOTH its edges sit on ink.
    # A plate with a notch cut into one edge (a saddle with a round cut-out) has a broken top edge, and
    # a vertical scale fitted to the little of it that is drawn is bent by nearly ten percent
    # (MEASURED 2026-10-24 on a photographed saddle: 2.21 against a true 2.42 px/mm). Square pixels
    # are the default; the position is then fitted again.
    if abs(sy - sx) > 1e-9 and edges[1] >= EDGE_OK and edges[3] >= EDGE_OK and not (
            edges[0] >= EDGE_OK and edges[2] >= EDGE_OK):
        sy = sx
        best_y = None
        for dy in range(-12, 13):
            e = support(sx, sy, tx, ty + dy)
            sc = e[0] + e[2] - 1e-3 * abs(dy)
            if best_y is None or sc > best_y[0]:
                best_y = (sc, ty + dy)
        ty = best_y[1]
        edges = edge_supports(page, sx, tx, ty, w_mm, h_mm, sy=sy)
    # kept only if the edges are at least as well CENTRED on their strokes as they were
    if sum(support(sx, sy, tx, ty)) < sum(support(frame.scale, frame.sy, frame.tx, frame.ty)):
        return frame
    return InkFrame(scale=float(sx), tx=float(tx), ty=float(ty), fit=frame.fit, source=frame.source,
                    edges=edges, scale_y=0.0 if abs(sy - sx) < 1e-9 else float(sy))


def frame_from_outline(page: InkPage, plate_mm: tuple[float, float]) -> InkFrame | None:
    """The mapping from the part's own contour, when the contour is trustworthy.

    The cheap and usual case. It is believed only if the page is drawn to one scale and the
    plate's rectangle, predicted from the contour, has THREE edges on ink: a contour that merged
    with dimension lines (as on a thin strip) predicts an outline that is not drawn.
    """
    try:
        from engineering_parser.geometry_cv import detect_part_outline

        w, h = plate_mm
        outline, _rej, _notes = detect_part_outline(page.path, expect_aspect=w / h)
        if outline is None:
            return None
        px0, py0, px1, py1 = outline.px_bbox
        sx, sy = (px1 - px0) / w, (py1 - py0) / h
        if sx <= 0 or sy <= 0 or abs(sx - sy) / max(sx, sy) > OUTLINE_SCALE_AGREE:
            return None
        s = (sx + sy) / 2.0
        edges = edge_supports(page, s, px0, py1, w, h)
        if sum(1 for e in edges if e >= EDGE_OK) < 3 or not edges_confirm(edges, plate_mm):
            return None
        return refine_to_edges(page, InkFrame(scale=s, tx=float(px0), ty=float(py1), fit=0.0,
                                              source="outline", edges=edges), plate_mm)
    except Exception:  # noqa: BLE001 — no trustworthy contour is not an error
        return None


#: The rectangle search runs on a page this many times smaller, then is refined at full size.
RECT_FACTOR = int(_num("FACTORY_INK_FRAME_RECT_FACTOR", 6))
#: Ratio between successive scales in the rectangle search.
RECT_SCALE_STEP = _num("FACTORY_INK_FRAME_RECT_STEP", 1.03)
#: How many near-best coarse candidates are refined and compared.
RECT_CANDIDATES = int(_num("FACTORY_INK_FRAME_RECT_CANDIDATES", 6))
#: The share of a candidate rectangle's outline that must sit on ink at the coarse stage.
RECT_MIN_SCORE = _num("FACTORY_INK_FRAME_RECT_MIN_SCORE", 0.75)
#: How far the drawn height may differ from the width's scale. Drawings are not always to one
#: scale on both axes: observed: a plan view drawn a few percent short against its printed size.
RECT_ASPECTS = tuple(float(v) for v in os.environ.get(
    "FACTORY_INK_FRAME_RECT_ASPECTS", "0.90,0.94,0.97,1.0,1.03,1.06").split(","))


def frame_from_rectangle(page: InkPage, plate_mm: tuple[float, float]) -> InkFrame | None:
    judged = rectangle_candidates(page, plate_mm)
    if not judged:
        return None
    best_sum = max(j[0] for j in judged)
    winner = max((j for j in judged if j[0] >= best_sum - 0.15), key=lambda j: j[1].scale)[1]
    return refine_to_edges(page, winner, plate_mm)


def rectangle_candidates(page: InkPage, plate_mm: tuple[float, float]) -> list[tuple[float, InkFrame]]:
    """The mapping that puts a ``plate_mm`` rectangle's outline on the page's ink, or ``None``.

    For a part whose contour cannot be isolated (a plan view whose outline merges with its
    dimension lines) and that has no hole pattern to match. The page is searched for the ONE
    rectangle of the plate's proportions (the height's scale may differ a few percent from the
    width's): a template of its outline is correlated over a range of scales on a reduced copy of
    the page, and the best placement is refined at full size and believed only if the plate's
    edges are drawn where it puts them (`edges_confirm`).
    """
    if cv2 is None or np is None or not page.ok:
        return []
    w_mm, h_mm = plate_mm
    if w_mm <= 0 or h_mm <= 0:
        return []
    try:
        f = max(1, RECT_FACTOR)
        small = cv2.resize(page.ink, (max(1, page.width // f), max(1, page.height // f)),
                           interpolation=cv2.INTER_AREA)
        small = cv2.dilate((small > 0).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32)
        sh, sw = small.shape
        s_hi = min(0.97 * page.width / w_mm, 0.97 * page.height / h_mm / max(RECT_ASPECTS))
        s_lo = 0.2 * max(page.width, page.height) / max(w_mm, h_mm)
        found: list[tuple[float, float, float, float, float]] = []      # (score, s, aspect, tx, ty)
        s = s_lo
        while s <= s_hi:
            for asp in RECT_ASPECTS:
                tw, th = int(round(s * w_mm / f)), int(round(s * asp * h_mm / f))
                if not (8 <= tw < sw and 8 <= th < sh):
                    continue
                tpl = np.zeros((th + 1, tw + 1), np.float32)
                tpl[0, :] = tpl[-1, :] = 1.0
                tpl[:, 0] = tpl[:, -1] = 1.0
                score = cv2.matchTemplate(small, tpl, cv2.TM_CCORR) / float(tpl.sum())
                _mn, mx, _mnl, loc = cv2.minMaxLoc(score)
                found.append((float(mx), s, asp, float(loc[0] * f), float((loc[1] + th) * f)))
            s *= RECT_SCALE_STEP
        if not found:
            return []
        peak = max(c[0] for c in found)
        if peak < RECT_MIN_SCORE:
            return []
        # MANY SCALES CAN TIE at the reduced size (a plate's outline and a half-size rectangle of the
        # same proportions made of dimension lines both score 1.0 there), so the near-best candidates
        # are each refined at full size and judged by how well their edges sit on strokes; the bigger
        # one wins a near tie, because a part fills its view and a coincidence of lines does not.
        pool: list[tuple[float, float, float, float, float]] = []
        for c in sorted((c for c in found if c[0] >= peak - 0.03), key=lambda c: -c[1]):
            if all(abs(c[1] / d[1] - 1) > 0.08 or abs(c[3] - d[3]) > 40 or abs(c[4] - d[4]) > 40 for d in pool):
                pool.append(c)
            if len(pool) >= RECT_CANDIDATES:
                break
        judged: list[tuple[float, InkFrame]] = []
        for _sc, s0, asp0, tx0, ty0 in pool:
            top = (-1.0, s0, s0 * asp0, tx0, ty0)
            # Two stages: the coarse placement is off by up to a scale step and a reduced pixel, so a
            # wide, coarse search over scale and position first, then a narrow, fine one around its best.
            for ks, off, step in (
                ((0.97, 0.985, 1.0, 1.015, 1.03), 3 * f, 3), ((0.994, 0.997, 1.0, 1.003, 1.006), 4, 1),
            ):
                _s, bsx, bsy, btx, bty = top if top[0] >= 0 else (0.0, s0, s0 * asp0, tx0, ty0)
                for kx in ks:
                    for ky in ks:
                        for dx in range(-off, off + 1, step):
                            for dy in range(-off, off + 1, step):
                                e = edge_supports(page, bsx * kx, btx + dx, bty + dy, w_mm, h_mm,
                                                  samples=50 if step > 1 else 90, sy=bsy * ky)
                                sc = sum(e)
                                if sc > top[0]:
                                    top = (sc, bsx * kx, bsy * ky, btx + dx, bty + dy)
            _sc, sx1, sy1, tx1, ty1 = top
            edges = edge_supports(page, sx1, tx1, ty1, w_mm, h_mm, sy=sy1)
            if sum(1 for e in edges if e >= EDGE_OK) < 3 or not edges_confirm(edges, plate_mm):
                continue
            judged.append((sum(edges), InkFrame(
                scale=sx1, tx=tx1, ty=ty1, fit=0.0, source="rectangle", edges=edges,
                scale_y=0.0 if abs(sy1 - sx1) < 1e-9 else sy1)))
        return judged
    except Exception:  # noqa: BLE001 — a page we cannot analyse has no frame
        return []


#: Shortest straight stroke (px) taken as a candidate plate edge.
LINE_MIN_PX = int(_num("FACTORY_INK_FRAME_LINE_MIN_PX", 60))
#: The candidate rectangle's proportions may differ this much from the plate's.
LINE_ASPECT_TOL = _num("FACTORY_INK_FRAME_LINE_ASPECT_TOL", 0.12)
#: How many line-built rectangles are kept (best edge support first).
LINE_KEEP = int(_num("FACTORY_INK_FRAME_LINE_KEEP", 12))


def _line_segments(page: InkPage):
    """Long straight horizontal and vertical strokes: ``[(y, x0, x1)]`` and ``[(x, y0, y1)]``."""
    ink = page.ink
    hmask = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (LINE_MIN_PX, 1)))
    vmask = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, LINE_MIN_PX)))
    hs, vs = [], []
    n, _lab, stats, _c = cv2.connectedComponentsWithStats(hmask, connectivity=8)
    for i in range(1, n):
        x, y, w, h, _a = stats[i]
        if w >= LINE_MIN_PX and h <= 14:
            hs.append((y + h / 2.0, float(x), float(x + w)))
    n, _lab, stats, _c = cv2.connectedComponentsWithStats(vmask, connectivity=8)
    for i in range(1, n):
        x, y, w, h, _a = stats[i]
        if h >= LINE_MIN_PX and w <= 14:
            vs.append((x + w / 2.0, float(y), float(y + h)))
    return hs, vs


def line_rectangle_candidates(page: InkPage, plate_mm: tuple[float, float]) -> list[InkFrame]:
    """Rectangles of the plate's proportions built from long straight strokes on the page.

    The plate's four edges are long lines; so are dimension lines, extension lines and the sheet's
    border, and a rectangle can be made from any four of them. What constrains the choice is the
    plate's proportions: of every pair of horizontal strokes, only the vertical pairs a matching
    distance apart can close it, and each of the four strokes has to cover most of its side. The
    survivors are ranked by how much of their edges lies on ink and left for independent evidence
    (the stated holes) to choose between.
    """
    if cv2 is None or np is None or not page.ok:
        return []
    w_mm, h_mm = plate_mm
    if w_mm <= 0 or h_mm <= 0:
        return []
    try:
        hs, vs = _line_segments(page)
        hs.sort()
        vs.sort()
        want = w_mm / h_mm
        found: list[tuple[float, InkFrame]] = []
        for i, (y1, ax0, ax1) in enumerate(hs):
            for (y2, bx0, bx1) in hs[i + 1:]:
                height = y2 - y1
                if height < LINE_MIN_PX * 0.5:
                    continue
                width = want * height
                lo = max(ax0, bx0)
                hi = min(ax1, bx1)
                if hi - lo < 0.6 * width:
                    continue
                for j, (xl, ly0, ly1) in enumerate(vs):
                    if xl < lo - 0.25 * width or xl > hi:
                        continue
                    if min(ly1, y2) - max(ly0, y1) < 0.6 * height:
                        continue
                    for (xr, ry0, ry1) in vs[j + 1:]:
                        if abs((xr - xl) / width - 1.0) > LINE_ASPECT_TOL:
                            continue
                        if xr > hi + 0.25 * width or min(ry1, y2) - max(ry0, y1) < 0.6 * height:
                            continue
                        sx, sy = (xr - xl) / w_mm, height / h_mm
                        edges = edge_supports(page, sx, xl, y2, w_mm, h_mm, samples=60, sy=sy)
                        if sum(1 for e in edges if e >= EDGE_OK) < 3 or not edges_confirm(edges, plate_mm):
                            continue
                        found.append((sum(edges), InkFrame(
                            scale=sx, tx=float(xl), ty=float(y2), fit=0.0, source="lines", edges=edges,
                            scale_y=0.0 if abs(sy - sx) < 1e-9 else sy)))
        found.sort(key=lambda t: -t[0])
        out: list[InkFrame] = []
        for _sc, fr in found:
            if all(abs(fr.scale / o.scale - 1) > 0.03 or abs(fr.tx - o.tx) > 12 or abs(fr.ty - o.ty) > 12 for o in out):
                out.append(fr)
            if len(out) >= LINE_KEEP:
                break
        return out
    except Exception:  # noqa: BLE001 -- a page we cannot analyse has no candidates
        return []


def frame_candidates(path: Path, plate_mm: tuple[float, float]) -> list[InkFrame]:
    """Every plausible mapping for a plate of ``plate_mm``, not just the best-looking one.

    A page holds several rectangles of any given proportions (the sheet's border, a table, a
    cluster of dimension lines, the plate itself) and the edges alone cannot always say which is the
    plate. A caller with independent evidence -- the rings of the holes the sheet states -- takes them
    all and lets that evidence choose (`stated_holes.locate_stated_holes`).
    """
    try:
        key = (str(path), Path(path).stat().st_mtime_ns, round(plate_mm[0], 2), round(plate_mm[1], 2))
    except OSError:
        key = None
    if key is not None and key in _CANDIDATES:
        return list(_CANDIDATES[key])
    out = _frame_candidates(path, plate_mm)
    if key is not None:
        if len(_CANDIDATES) >= 16:
            _CANDIDATES.pop(next(iter(_CANDIDATES)))
        _CANDIDATES[key] = list(out)
    return out


_CANDIDATES: dict[tuple, list] = {}


def _frame_candidates(path: Path, plate_mm: tuple[float, float]) -> list[InkFrame]:
    page = load_page(path)
    out: list[InkFrame] = []
    if not page.ok or plate_mm[0] <= 0 or plate_mm[1] <= 0:
        return out
    f = frame_from_outline(page, plate_mm)
    if f is not None:
        out.append(f)
    try:
        from engineering_parser.ink_faces import part_face

        face, _notes = part_face(Path(path))
        if face is not None:
            x0, y0, x1, y1 = face.centerline_px_bbox
            sx, sy = (x1 - x0) / plate_mm[0], (y1 - y0) / plate_mm[1]
            if sx > 0 and sy > 0 and abs(sx - sy) / max(sx, sy) <= OUTLINE_SCALE_AGREE:
                s_ = (sx + sy) / 2.0
                edges = edge_supports(page, s_, x0, y1, plate_mm[0], plate_mm[1])
                out.append(refine_to_edges(page, InkFrame(scale=s_, tx=float(x0), ty=float(y1), fit=0.0,
                                                          source="face", edges=edges), plate_mm))
    except Exception:  # noqa: BLE001 -- no thick-line face: the other candidates stand
        pass
    out.extend(refine_to_edges(page, fr, plate_mm) for fr in line_rectangle_candidates(page, plate_mm))
    out.extend(refine_to_edges(page, fr, plate_mm) for _s, fr in rectangle_candidates(page, plate_mm))
    return out


def frame_for(
    path: Path, plate_mm: tuple[float, float], holes: list[tuple[float, float, float]] | None = None
) -> tuple[InkPage, InkFrame | None]:
    """``(page, frame)``: the part's contour if it can be trusted, else the hole pattern's match.

    One entry point for every lane that judges a symbol on the page, so they all see the same
    mapping and the page is analysed once.
    """
    page = load_page(path)
    if not page.ok or plate_mm[0] <= 0 or plate_mm[1] <= 0:
        return page, None
    frame = frame_from_outline(page, plate_mm)
    if frame is None and holes:
        frame = find_frame_from_holes(page, holes, plate_mm)
        # a hole pattern is matched at ONE scale; a scan drawn a few percent short on one axis leaves
        # the far edge off its line, which is where the corners are judged
        if frame is not None and frame.edges and min(frame.edges) < 0.9:
            frame = refine_to_edges(page, frame, plate_mm)
    if frame is None:
        frame = frame_from_rectangle(page, plate_mm)
    return page, frame
