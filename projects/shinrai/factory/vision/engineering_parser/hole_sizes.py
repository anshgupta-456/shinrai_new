"""How big is each hole, as DRAWN? Asked of the ink, hole by hole, from a fixed list of sizes.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. A hole pattern laid out from the sheet's chains knows WHERE every hole is but not how big:
the layout copies a neighbour's diameter onto the holes it adds. Observed on a
long strip of holes at two different sizes: all seven came out the
same size, and the only thing the operator was told was that diameters had been copied.

HOW. The sizes the sheet can mean are a short LIST -- the diameters already on the model's holes
and the diameters its callouts state. Each hole is judged against that list at the page's own
scale (`ink_frame`): for each candidate a ring of that diameter is laid on the hole and scored by
how much of it sits on ink. A hole symbol is concentric -- a centre mark inside, the hole's own
outline outside -- so a SMALLER ring often fits a bigger hole too, and the hole's size is the
LARGEST candidate ring that is actually drawn. (Measured: the small holes fit only the small ring,
0.45-0.57 as the large one; the large holes fit the large ring at 0.93.)

TRUST. This chooses among sizes the sheet already offers; it never invents one. A hole whose
largest candidate does not fit well is left exactly as it was, and with fewer than two distinct
candidates, or two so close that a ring cannot tell them apart, there is nothing to choose.
"""
from __future__ import annotations

import os

from engineering_parser.ink_frame import InkFrame, InkPage, _hole_fit, _tol_for, np


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


#: A candidate ring counts as DRAWN when at least this share of it sits on ink.
RING_DRAWN = _num("FACTORY_HOLE_SIZE_RING_DRAWN", 0.85)
#: Pixels the centre may be searched around the mapped position (the mapping is a few px off).
SEARCH_PX = int(_num("FACTORY_HOLE_SIZE_SEARCH_PX", 3))
#: Two candidate sizes whose ring radii differ by less than this many tolerances cannot be told apart.
MIN_SEPARATION_TOL = _num("FACTORY_HOLE_SIZE_MIN_SEPARATION", 2.0)
#: Holes smaller than this (mm) are not judged.
MIN_DIAMETER_MM = _num("FACTORY_HOLE_SIZE_MIN_DIA_MM", 2.0)


def distinct_candidates(sizes: list[float], scale: float) -> list[float]:
    """The candidate diameters, largest first, with near-duplicates merged.

    Two sizes closer than ``MIN_SEPARATION_TOL`` ring tolerances in radius cannot be told apart at
    this scale; the larger of such a pair stands for both.
    """
    out: list[float] = []
    for d in sorted({round(float(s), 3) for s in sizes if s and s >= MIN_DIAMETER_MM}, reverse=True):
        r = d / 2.0 * scale
        if out and (out[-1] / 2.0 * scale - r) < MIN_SEPARATION_TOL * _tol_for(r):
            continue
        out.append(d)
    return out


def fit_hole_diameters(
    page: InkPage, frame: InkFrame, holes: list[tuple[str, float, float, float]], candidates: list[float]
) -> dict[str, float]:
    """``{hole id: diameter mm}`` for every hole whose size the ink settles.

    ``holes`` are ``(id, x mm, y mm, current diameter)`` in the plate's frame; ``candidates`` the
    sizes the sheet offers. Holes the ink cannot settle are absent -- the caller leaves them alone.
    """
    if np is None or not page.ok or frame is None:
        return {}
    sizes = distinct_candidates(candidates, frame.scale)
    if len(sizes) < 2:
        return {}
    off = np.arange(-SEARCH_PX, SEARCH_PX + 1)
    gx, gy = np.meshgrid(off, off)
    out: dict[str, float] = {}
    for hid, x, y, _current in holes:
        cx, cy = frame.px(x, y)
        for d in sizes:                                   # largest first: the outermost ring drawn
            fit = float(_hole_fit(page.dt, cx + gx, cy + gy, d / 2.0 * frame.scale).max())
            if fit >= RING_DRAWN:
                out[hid] = d
                break
    return out
