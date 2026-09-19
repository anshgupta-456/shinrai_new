"""§6.6 typed lines: outline · dimension · extension · centreline · hatch · leader.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

THE PREDICATES ARE UNCHANGED. What changed is that every quantity they
compare is derived ONCE, not once per pair.

The first version recomputed everything inside the loop: `_is_leader`
rebuilt one numpy array per geometry entity FOR EVERY SEGMENT,
`_is_extension` and `_is_hatch` re-derived every other segment's angle
for every segment, and `_is_outline` constructed a fresh Shapely Polygon
per segment. Measured on one real corpus page — 4198 segments, 2963
circles, 141 regions — that is ~12M array constructions and ~35M angle
derivations, and the module did not finish inside 150 s. It was never
reached on a real page before, so nothing said so.

Precomputing the angles, lengths, endpoints, region centres and geometry
points into arrays turns each predicate into one vectorised comparison
over a column that already exists. Same answers, same order, same
`CHECKS` precedence.
"""
from __future__ import annotations

import re

import numpy as np

DIM = re.compile(r"(?:[φΦ⌀Øø]|R)?\s*(\d+(?:\.\d+)?)")

CHECKS = (
    "leader",
    "dimension",
    "extension",
    "hatch",
    "outline",
)

LEADER_START_PX = 16.0
LEADER_END_PX = 18.0
DIMENSION_NEAR_PX = 20.0
EXTENSION_MAX_PX = 40.0
PERPENDICULAR_TOL = 0.4
HATCH_TOL = 0.15
HATCH_MIN_PEERS = 3
OUTLINE_NEAR_PX = 4.0


def _pts(seg):
    return np.asarray(seg["points"], dtype=float).reshape(-1, 2)


def _text(region):
    return region.get("normalized_text") or region.get("text") or ""


def _region_center(region):
    box = region["bbox"]
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def _centers(regions):
    rows = tuple(_region_center(r) for r in regions if r.get("bbox") is not None)
    return np.asarray(rows, dtype=float).reshape(-1, 2)


def _dim_centers(regions):
    rows = tuple(
        _region_center(r)
        for r in regions
        if r.get("bbox") is not None and DIM.search(_text(r))
    )
    return np.asarray(rows, dtype=float).reshape(-1, 2)


def _geom_points(geometry):
    rows = tuple(
        tuple(map(float, g.get("center", g.get("point", (np.inf, np.inf)))))
        for g in geometry
    )
    return np.asarray(rows, dtype=float).reshape(-1, 2)


def _ring_of(outline):
    from shapely.geometry import Polygon

    points = (outline or {}).get("points") if isinstance(outline, dict) else None
    return _RING[bool(points)](points)


def _ring_from(points):
    from shapely.geometry import Polygon

    return Polygon(points).exterior


_RING = {True: _ring_from, False: lambda _p: None}


def _context(segments, outline, regions, geometry):
    segs = tuple(segments)
    pts = tuple(_pts(seg) for seg in segs)
    return {
        "segments": segs,
        "starts": np.asarray(tuple(p[0] for p in pts), dtype=float).reshape(-1, 2),
        "ends": np.asarray(tuple(p[-1] for p in pts), dtype=float).reshape(-1, 2),
        "mids": np.asarray(tuple(p.mean(axis=0) for p in pts), dtype=float).reshape(-1, 2),
        "angles": np.asarray(
            tuple(float(np.arctan2(p[-1, 1] - p[0, 1], p[-1, 0] - p[0, 0])) for p in pts),
            dtype=float,
        ),
        "lengths": np.asarray(
            tuple(float(np.linalg.norm(p[-1] - p[0])) for p in pts), dtype=float
        ),
        "region_centers": _centers(regions),
        "dim_centers": _dim_centers(regions),
        "geom_points": _geom_points(geometry),
        "ring": _ring_of(outline),
    }


def _nearest(points, target):
    return float(np.min(np.linalg.norm(points - target, axis=1)))


def _leader_scan(index, ctx):
    start_d = _nearest(ctx["region_centers"], ctx["starts"][index])
    end_d = _nearest(ctx["geom_points"], ctx["ends"][index])
    return start_d < LEADER_START_PX and end_d < LEADER_END_PX


_LEADER = {True: _leader_scan, False: lambda *_a: False}


def _is_leader(index, ctx):
    usable = len(ctx["region_centers"]) > 0 and len(ctx["geom_points"]) > 0
    return _LEADER[usable](index, ctx)


def _dimension_scan(index, ctx):
    near = np.linalg.norm(ctx["dim_centers"] - ctx["mids"][index], axis=1)
    return bool(np.any(near < DIMENSION_NEAR_PX))


_DIMENSION = {True: _dimension_scan, False: lambda *_a: False}


def _is_dimension(index, ctx):
    return _DIMENSION[len(ctx["dim_centers"]) > 0](index, ctx)


def _extension_scan(index, ctx):
    angles = ctx["angles"]
    diff = np.abs(angles[index] - angles)
    perp = (np.abs(diff - np.pi / 2) < PERPENDICULAR_TOL) | (
        np.abs(diff - 3 * np.pi / 2) < PERPENDICULAR_TOL
    )
    perp[index] = False
    return bool(np.any(perp))


_EXTENSION = {True: _extension_scan, False: lambda *_a: False}


def _is_extension(index, ctx):
    return _EXTENSION[bool(ctx["lengths"][index] < EXTENSION_MAX_PX)](index, ctx)


def _is_hatch(index, ctx):
    """Self counts, exactly as the first version counted it."""
    folded = np.abs((ctx["angles"] - ctx["angles"][index] + np.pi) % np.pi)
    return int(np.count_nonzero(folded < HATCH_TOL)) >= HATCH_MIN_PEERS


def _outline_scan(index, ctx):
    from shapely.geometry import Point

    ring = ctx["ring"]
    start = ctx["starts"][index]
    end = ctx["ends"][index]
    d0 = float(ring.distance(Point(float(start[0]), float(start[1]))))
    d1 = float(ring.distance(Point(float(end[0]), float(end[1]))))
    return d0 < OUTLINE_NEAR_PX and d1 < OUTLINE_NEAR_PX


_OUTLINE = {True: _outline_scan, False: lambda *_a: False}


def _is_outline(index, ctx):
    return _OUTLINE[ctx["ring"] is not None](index, ctx)


PREDICATE = {
    "leader": _is_leader,
    "dimension": _is_dimension,
    "extension": _is_extension,
    "hatch": _is_hatch,
    "outline": _is_outline,
}


def _role(index, ctx):
    flags = tuple(name for name in CHECKS if PREDICATE[name](index, ctx))
    return (flags + ("unknown",))[0]


def _typed(segments, outline, regions, geometry):
    ctx = _context(segments, outline, regions, geometry)
    return tuple(
        {**seg, "role": _role(index, ctx)} for index, seg in enumerate(ctx["segments"])
    )


_TYPED = {True: _typed, False: lambda *_a: ()}


def measure(segments=(), outline=None, regions=(), geometry=()):
    return _TYPED[len(tuple(segments)) > 0](segments, outline, regions, geometry)
