"""§6.1 arrowheads: small solid elongated components near a line end."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.components import measure as components_measure


def _aspect(comp):
    x0, y0, x1, y1 = comp["bbox"]
    w = max(x1 - x0, 1e-9)
    h = max(y1 - y0, 1e-9)
    return max(w, h) / min(w, h)


def _center(comp):
    x0, y0, x1, y1 = comp["bbox"]
    return np.array(((x0 + x1) / 2.0, (y0 + y1) / 2.0))


REACH_PX = 12.0


def _ends_of(segments):
    """Every segment endpoint as one (n, 2) array, built ONCE.

    MEASURED 2026-09-21: `_near_end` rebuilt this whole list for EVERY
    candidate component — 3926 segments re-walked per component — and
    `arrows` cost 39.8 s of a 126 s MEASURE, the largest item left after the
    annotations and links repairs."""
    rows = tuple(
        np.asarray(seg["points"], dtype=float).reshape(-1, 2)
        for seg in segments
        if "points" in seg
    )
    return _STACK[len(rows) > 0](rows)


_STACK = {True: lambda rows: np.vstack(rows), False: lambda _rows: np.zeros((0, 2), dtype=float)}


def _near_end(comp, ends):
    """Squared distance: `min(d) < r` is `min(d^2) < r^2`, without the root."""
    return _NEAR[len(ends) > 0](comp, ends)


_NEAR = {
    True: lambda comp, ends: bool(
        ((ends - _center(comp)) ** 2).sum(axis=1).min() < REACH_PX * REACH_PX
    ),
    False: lambda _c, _e: False,
}


def _is_arrow(comp, ends):
    small = comp["area"] < 80.0
    elongated = _aspect(comp) > 1.3
    solid = comp["solidity"] > 0.7
    return small and elongated and solid and _near_end(comp, ends)


def measure(binary=None, segments=(), components=None):
    """`components` lets a caller hand over the pass it already paid for.

    `page.measure` computes the connected components for the text mask and
    then this recomputed them on the same pixels — 18.6 s of the 39.8 s."""
    comps = _COMPS[components is not None](components, binary)
    ends = _ends_of(segments)
    return tuple(comp for comp in comps if _is_arrow(comp, ends))


_COMPS = {True: lambda given, _b: given, False: lambda _g, binary: components_measure(binary)}
