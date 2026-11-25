"""When the model's reading of a plate is contradicted by the page, read it from the page.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. The vision model sometimes returns a confident plate that the drawing simply is not: an extent
that is printed nowhere on the sheet, holes in a column the sheet never draws. Nothing downstream
disagrees with it, because the OCR misses the rotated dimension numbers and no lane can place a hole.
The page can: the part's outline is a rectangle of the drawing's own proportions, and a hole the sheet
calls out (``2-Ø6``) is a ring of that diameter that is actually drawn.

TWO CHECKS, BOTH AGAINST THE INK.

* ``repair_extent`` -- is a plate of the model's proportions drawn on the page? The contour detector
  is selective when told the proportions to look for (it finds nothing for one the page does not
  contain), so the model's extent is tested, and if it is not supported the candidates are the sheet's
  own printed numbers swapped in for one side. The one candidate the page supports wins; none, or
  more than one, changes nothing.
* ``find_stated_holes`` -- with the plate's mapping known, each callout's count and diameter are
  looked for as drawn rings over the whole plate: the best-fitting, non-overlapping ``count``
  positions. Fewer than the stated count, or rings that do not fit, find nothing.

TRUST. Numbers still come from the sheet (printed extents, stated counts and diameters); the page only
decides WHICH of them, and WHERE a ring is. A ring position is a measurement, marked as one.
"""
from __future__ import annotations

import os
from pathlib import Path

from engineering_parser.ink_frame import InkFrame, InkPage, _hole_fit, np


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


#: The detected outline's proportions must match the hinted ones within this share.
ASPECT_TOL = _num("FACTORY_EXTENT_ASPECT_TOL", 0.04)
#: A plate's outline is at least this share of the page's area (a title-block box is smaller).
MIN_AREA_SHARE = _num("FACTORY_EXTENT_MIN_AREA_SHARE", 0.01)
#: Printed numbers outside this range (mm) are not offered as a plate side.
SIDE_MIN_MM = _num("FACTORY_EXTENT_SIDE_MIN_MM", 5.0)
SIDE_MAX_MM = _num("FACTORY_EXTENT_SIDE_MAX_MM", 3000.0)
#: A ring is DRAWN at this share of its circumference on ink.
RING_DRAWN = _num("FACTORY_STATED_HOLE_RING", 0.85)
#: Smallest ring radius (px) that is evidence at all.
MIN_RING_PX = _num("FACTORY_STATED_HOLE_MIN_RING_PX", 9.0)
#: A mapping is only believed once at least this many rings of the stated sizes are found in it.
MIN_FOUND = int(_num("FACTORY_STATED_HOLE_MIN_FOUND", 3))
#: Rings below this are not considered at all.
RING_FLOOR = _num("FACTORY_STATED_HOLE_FLOOR", 0.5)
#: A weaker ring is still believed when it is at least this good AND this many times the next best.
RING_CLEAR = _num("FACTORY_STATED_HOLE_CLEAR", 0.65)
CLEAR_RATIO = _num("FACTORY_STATED_HOLE_CLEAR_RATIO", 1.2)
#: Grid step (mm) of the ring search.
GRID_MM = _num("FACTORY_STATED_HOLE_GRID_MM", 0.5)


def extent_supported(image: Path, w_mm: float, h_mm: float) -> bool:
    """Whether the page draws an outline with the proportions ``w_mm : h_mm``."""
    if w_mm <= 0 or h_mm <= 0:
        return False
    from engineering_parser.geometry_cv import detect_part_outline

    outline, _rej, _notes = detect_part_outline(Path(image), expect_aspect=w_mm / h_mm)
    if outline is None:
        return False
    x0, y0, x1, y1 = outline.px_bbox
    bw, bh = x1 - x0, y1 - y0
    if bw <= 0 or bh <= 0:
        return False
    if abs((bw / bh) / (w_mm / h_mm) - 1.0) > ASPECT_TOL:
        return False
    import cv2

    img = cv2.imread(str(image), cv2.IMREAD_GRAYSCALE)
    return img is not None and (bw * bh) >= MIN_AREA_SHARE * img.shape[0] * img.shape[1]


def repair_extent(
    image: Path, w_mm: float, h_mm: float, numbers: list[float]
) -> tuple[float, float] | None:
    """The plate extent the page supports instead of the model's, or ``None`` (supported, or no single answer)."""
    if extent_supported(image, w_mm, h_mm):
        return None
    options: dict[tuple[float, float], None] = {}
    for n in sorted({round(float(v), 3) for v in numbers if SIDE_MIN_MM <= v <= SIDE_MAX_MM}):
        for cand in ((n, h_mm), (w_mm, n)):
            if abs(cand[0] - w_mm) < 1e-6 and abs(cand[1] - h_mm) < 1e-6:
                continue
            options[cand] = None
    supported = [c for c in options if extent_supported(image, *c)]
    if len(supported) != 1:
        return None
    return supported[0]


def find_stated_holes(
    page: InkPage, frame: InkFrame, plate_mm: tuple[float, float],
    callouts: list[tuple[int, list[float]]],
) -> list[tuple[float, float, float]] | None:
    """`_search` without its score."""
    got = _search(page, frame, plate_mm, callouts)
    return got[0] if got else None


def locate_stated_holes(
    image: Path, plate_mm: tuple[float, float], callouts: list[tuple[int, list[float]]],
) -> tuple[InkFrame, list[tuple[float, float, float]]] | None:
    """The mapping AND the holes: whichever candidate mapping has every stated hole drawn in it.

    The edges of a rectangle cannot always say which one is the plate (the sheet's border, a table
    and a cluster of dimension lines are rectangles too), but the stated holes can: only the right
    mapping has a ring of each stated diameter at each of the stated count's positions. The mapping
    with the best rings wins; two that fit alike (the same holes at different scales cannot) are
    decided by the rings' total fit, and none that finds every hole returns ``None``.
    """
    from engineering_parser.ink_frame import frame_candidates, load_page

    page = load_page(Path(image))
    best: tuple[float, InkFrame, list[tuple[float, float, float]]] | None = None
    for frame in frame_candidates(Path(image), plate_mm):
        got = _search(page, frame, plate_mm, callouts)
        if got and (best is None or got[1] > best[0]):
            best = (got[1], frame, got[0])
    return (best[1], best[2]) if best else None


def _search(
    page: InkPage, frame: InkFrame, plate_mm: tuple[float, float],
    callouts: list[tuple[int, list[float]]],
) -> tuple[list[tuple[float, float, float]], float] | None:
    """``[(x mm, y mm, diameter mm)]`` for the stated holes the page shows, or ``None`` unless enough of them are found to trust the mapping.

    ``callouts`` is ``(count, candidate diameters)`` per callout (a thread's drawn ring is a little
    larger than its nominal size, so several candidates are tried and the best fitting is kept).
    """
    if np is None or not page.ok:
        return None
    w_mm, h_mm = plate_mm
    found: list[tuple[float, float, float]] = []
    total_fit = 0.0
    strongest = 0.0
    # Largest holes first: they are the most distinctive rings, and once found they are excluded from the
    # search for smaller ones (a big hole's inner circle is not a small hole).
    for count, diameters in sorted(callouts, key=lambda c: -max(c[1])):
        best: list[tuple[float, float, float]] = []                    # (fit, x, y) for the best diameter
        best_d = 0.0
        for d in diameters:
            if d / 2.0 * min(frame.scale, frame.sy) < MIN_RING_PX:
                continue                      # a ring this small is matched by any speck on a busy page
            margin = d / 2.0 + 0.5
            xs = np.arange(margin, w_mm - margin + 1e-9, GRID_MM)
            ys = np.arange(margin, h_mm - margin + 1e-9, GRID_MM)
            if len(xs) == 0 or len(ys) == 0:
                continue
            gx, gy = np.meshgrid(xs, ys)
            px = frame.tx + frame.scale * gx
            py = frame.ty - frame.sy * gy
            fit = _hole_fit(page.dt, px, py, d / 2.0 * frame.scale)
            # the mapping is a pixel or two off across the plate: a ring counts at its best nearby place
            import cv2

            fit = cv2.dilate(fit.astype(np.float32), np.ones((3, 3), np.uint8))
            order = np.dstack(np.unravel_index(np.argsort(-fit, axis=None), fit.shape))[0]
            picks: list[tuple[float, float, float]] = []
            for iy, ix in order:
                f = float(fit[iy, ix])
                if f < RING_FLOOR or len(picks) > count:
                    break
                x, y = float(gx[iy, ix]), float(gy[iy, ix])
                # rings of the same hole (a neighbouring grid point) are one hole; nor one already found
                if all((x - px_) ** 2 + (y - py_) ** 2 >= (1.2 * d) ** 2 for _f, px_, py_ in picks) and all(
                    (x - fx) ** 2 + (y - fy) ** 2 >= (0.8 * max(d, fd)) ** 2 for fx, fy, fd in found
                ):
                    picks.append((f, x, y))
            if len(picks) < count:
                continue
            weakest = picks[count - 1][0]
            runner_up = picks[count][0] if len(picks) > count else 0.0
            # drawn outright, or clearly better than anything else on the plate (a countersunk or
            # tapped hole shows a smaller ring than its callout's nominal size)
            if weakest >= RING_DRAWN or (weakest >= RING_CLEAR and weakest >= CLEAR_RATIO * runner_up):
                picks = picks[:count]
                if not best or sum(p[0] for p in picks) > sum(p[0] for p in best):
                    best, best_d = picks, d
        if not best:
            continue                         # a callout the page does not show (or the OCR garbled)
        total_fit += sum(p[0] for p in best)
        strongest = max(strongest, max(p[0] for p in best))
        for _f, x, y in best:
            found.append((*_refine(page, frame, x, y, best_d), best_d))
    # Weak rings are believed only beside a ring that is drawn outright: a countersunk or tapped hole
    # shows a weak ring, but on its own a weak ring is any circle on a page that has many.
    if strongest < RING_DRAWN or len(found) < min(MIN_FOUND, sum(c for c, _ in callouts)):
        return None
    return _relabel(page, frame, found, callouts), total_fit


def _relabel(
    page: InkPage, frame: InkFrame, found: list[tuple[float, float, float]],
    callouts: list[tuple[int, list[float]]],
) -> list[tuple[float, float, float]]:
    """Each ring takes the stated diameter that fits it best, and one hole is listed once.

    A hole is drawn with concentric circles (the hole, a counterbore, a thread's minor circle), so a
    ring of one stated size can be found on a hole that another callout names. The diameter that
    fits that centre best is the hole's.
    """
    sizes = sorted({round(d, 3) for _c, ds in callouts for d in ds})
    out: list[tuple[float, float, float]] = []
    for x, y, d in found:
        best_d, best_fit = d, -1.0
        for cand in sizes:
            if cand / 2.0 * min(frame.scale, frame.sy) < MIN_RING_PX:
                continue
            fit = float(_ring_at(page, frame, x, y, cand))
            # only a clearly different size can take the label: a neighbouring stated size fits any ring
            different = cand == d or abs(cand - d) >= 0.25 * max(cand, d)
            if different and fit > best_fit + (0.0 if cand == d else 0.08) and (cand == d or fit >= RING_DRAWN):
                best_d, best_fit = cand, fit
        if any((x - ox) ** 2 + (y - oy) ** 2 < (0.5 * max(best_d, od)) ** 2 for ox, oy, od in out):
            continue
        out.append((x, y, best_d))
    return out


def _ring_at(page: InkPage, frame: InkFrame, x: float, y: float, d: float) -> float:
    """The best ring fit of diameter ``d`` within half a millimetre of ``(x, y)``."""
    off = np.arange(-0.5, 0.5 + 1e-9, 0.1)
    gx, gy = np.meshgrid(x + off, y + off)
    return float(_hole_fit(page.dt, frame.tx + frame.scale * gx, frame.ty - frame.sy * gy,
                           d / 2.0 * frame.scale).max())


def _refine(page: InkPage, frame: InkFrame, x: float, y: float, d: float) -> tuple[float, float]:
    """The ring's centre to a tenth of a millimetre, searched around the grid point."""
    off = np.arange(-GRID_MM, GRID_MM + 1e-9, 0.1)
    gx, gy = np.meshgrid(x + off, y + off)
    fit = _hole_fit(page.dt, frame.tx + frame.scale * gx, frame.ty - frame.sy * gy, d / 2.0 * frame.scale)
    # the centre of the plateau of near-best fits, not its first member: a ring a pixel off still fits
    top = fit >= float(fit.max()) - 0.02
    return round(float(gx[top].mean()), 1), round(float(gy[top].mean()), 1)
