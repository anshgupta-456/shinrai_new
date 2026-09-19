"""§6.5 — an edge scallop is a cut ON the outline, not a hole IN the face.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every producer in `holes.py` looks for a void INSIDE the face: a closed
ring of ink with material all around it. A scallop is the opposite — a
bite taken out of the outline itself — so it is never a closed ring and
no hole producer will ever see one. It is found here, walking the picked
outline's own boundary points.

Two devices, both from §3, and no tuned threshold between a notch and a
rounded corner:

  * a FIXED GRID of window sizes. Every scale always runs, so a scallop
    of any radius is caught by whichever window matches its arc and
    nothing has to search for the right scale.
  * a REDUCTION per window — fit both a line and a circle to the same
    points and keep the lower residual (§6.1's arc rule). A boundary run
    that is really straight loses to the line fit and never reaches the
    concavity test.

CONCAVITY is what separates a notch from a fillet, and it is geometric,
not tuned. A scallop's arc bulges INTO the material, so its fitted
centre sits farther from the part's centroid than the arc midpoint does.
A rounded corner bulges away and fails that comparison. The centroid
stands in for "the interior" — exact for a convex plate, approximate for
a deeply re-entrant one. That limit is recorded here rather than hidden.

`windows` counts how many independent window scales and offsets landed
on the same notch: the same corroboration signal `producers` carries on
a hole, for the same reason.
"""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.fitting import circle as fit_circle
from drawing_pipeline.geometry.fitting import line as fit_line

WINDOWS = (16, 32, 64, 128)
STEP_FRACTION = 4
MIN_ARC_DEGREES = 40.0
MAX_ARC_DEGREES = 350.0
RESIDUAL_RADIUS_RATIO = 0.1
MAX_DEVIATION_PX = 1.5


def _points_of(outline):
    pts = outline.get("points") if isinstance(outline, dict) else outline
    return np.asarray(tuple(pts or ()), dtype=float)


def _starts(count, window):
    step = max(window // STEP_FRACTION, 1)
    return tuple(range(0, count - window + 1, step))


def _arc_degrees(pts, center):
    vec = pts - np.asarray(center, dtype=float)
    ang = np.unwrap(np.arctan2(vec[:, 1], vec[:, 0]))
    return float(np.degrees(abs(ang[-1] - ang[0])))


def _max_deviation(pts, center, radius):
    """The WHOLE run must lie on one circle. RMS averages a straddling
    window's straight tail away; the worst point does not."""
    dist = np.linalg.norm(pts - np.asarray(center, dtype=float), axis=1)
    return float(np.max(np.abs(dist - float(radius))))


def _concave(pts, center, centroid):
    """The arc bulges toward the interior — the cut, not the fillet."""
    mid = pts[len(pts) // 2]
    return float(np.linalg.norm(np.asarray(center) - centroid)) > float(
        np.linalg.norm(mid - centroid)
    )


def _notch(pts, circ, window):
    return {
        "type": "semicircular_notch",
        "center_px": tuple(map(float, circ["center"])),
        "radius_px": float(circ["radius"]),
        "arc_degrees": round(_arc_degrees(pts, circ["center"]), 2),
        "fit_residual_px": float(circ["residual"]),
        "endpoints": (tuple(map(float, pts[0])), tuple(map(float, pts[-1]))),
        "window": window,
        "windows": 1,
        "source": "outline_arc",
    }


_FIRES = {True: _notch, False: lambda *_args: None}


def _fires(pts, circ, straight, centroid):
    """Circularity is the residual (§6.5), and the tolerance is absolute
    as well as relative. A window straddling the arc and the straight
    edge beside it fits a BIG circle, and a big circle makes a purely
    relative tolerance generous enough to admit a corner — measured: a
    128-point window over one edge plus one notch fits r≈112 at 3.5 px.
    Boundary points are pixel centres, so a real arc sits on its circle
    to about a pixel. The strict side is the safe side: a missed notch is
    an operator edit, a fabricated one is wrong geometry."""
    return (
        bool(circ.get("ok"))
        and float(circ["residual"]) < float(straight["residual"])
        and _max_deviation(pts, circ["center"], circ["radius"])
        < min(MAX_DEVIATION_PX, RESIDUAL_RADIUS_RATIO * float(circ["radius"]))
        and MIN_ARC_DEGREES <= _arc_degrees(pts, circ["center"]) <= MAX_ARC_DEGREES
        and _concave(pts, circ["center"], centroid)
    )


def _candidate(points, start, window, centroid):
    pts = points[start : start + window]
    circ = fit_circle(pts)
    straight = fit_line(pts)
    return _FIRES[_fires(pts, circ, straight, centroid)](pts, circ, window)


def _distance(a, b):
    return float(np.hypot(a[0] - b[0], a[1] - b[1]))


def _nearest(kept, item):
    near = tuple(
        other
        for other in kept
        if _distance(item["center_px"], other["center_px"])
        < max(item["radius_px"], other["radius_px"])
    )
    return (near + (None,))[0]


def _absorb(_kept, _item, hit):
    hit["windows"] = hit["windows"] + 1


def _append(kept, item, _hit):
    kept.append(dict(item))


_MERGE = {True: _append, False: _absorb}


def _merge(candidates):
    kept = []
    for item in sorted(candidates, key=lambda entry: entry["fit_residual_px"]):
        hit = _nearest(kept, item)
        _MERGE[hit is None](kept, item, hit)
    return tuple(
        sorted(kept, key=lambda entry: (round(entry["center_px"][1]), round(entry["center_px"][0])))
    )


def _scan(points):
    centroid = points.mean(axis=0)
    found = tuple(
        filter(
            None,
            (
                _candidate(points, start, window, centroid)
                for window in WINDOWS
                for start in _starts(points.shape[0], window)
            ),
        )
    )
    return _merge(found)


_SCAN = {True: _scan, False: lambda _points: ()}


def measure(outline=None):
    points = _points_of(outline)
    enough = points.ndim == 2 and points.shape[0] >= min(WINDOWS)
    return _SCAN[bool(enough)](points)


__all__ = ["measure", "WINDOWS", "MIN_ARC_DEGREES"]
