"""§6.8 / 5d — text↔geometry association candidates. Never a diameter.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Three producers always run: dimension span, traced leader, proximity.
Each emits `annotates` with `via` set. Stage 3 does not write millimetres.
"""
from __future__ import annotations

import numpy as np


def _center_of(region):
    x0, y0, x1, y1 = region["bbox"]
    return np.array(((x0 + x1) / 2.0, (y0 + y1) / 2.0), dtype=float)


def _geom_point(entity):
    return np.asarray(entity.get("center", entity.get("point")), dtype=float)


def _dist(a, b):
    return float(np.linalg.norm(np.asarray(a, dtype=float) - np.asarray(b, dtype=float)))


def _nearest_region(point, regions):
    ranked = tuple(sorted(regions, key=lambda region: _dist(point, _center_of(region))))
    return ranked[:1]


def _nearest_geom(point, geometry):
    """The nearest entity. `min`, not `sorted(...)[:1]`.

    MEASURED 2026-09-21: this SORTED all 3398 entities to take one of them,
    once per OCR region, with a Python distance call per comparison —
    `links` cost **115.7 s of a 500 s MEASURE** on one CAD page.

    A stable sort returns the first minimum and so does `min`, so ties
    resolve identically and no answer moves."""
    return _MIN[len(geometry) > 0](point, geometry)


def _min_geom(point, geometry):
    return (min(geometry, key=lambda entity: _dist(point, _geom_point(entity))),)


_MIN = {True: _min_geom, False: lambda _p, _g: ()}


def _link(region, entity, via, extra=None):
    row = {
        "type": "annotates",
        "ocr_ref": region["id"],
        "geometry_refs": (entity["id"],),
        "via": via,
        "distance_px": _dist(_center_of(region), _geom_point(entity)),
    }
    return {**row, **(extra or {})}


def _span_one(span, regions, geometry):
    p0, p1 = (np.asarray(span[0], dtype=float), np.asarray(span[1], dtype=float))
    mid = (p0 + p1) / 2.0
    region = _nearest_region(mid, regions)
    geom = _nearest_geom(p0, geometry) or _nearest_geom(p1, geometry)
    paired = tuple(
        _link(region[0], geom[0], "dimension_span", {"path_ref": "span"})
        for _ in range(len(region) * len(geom))
    )
    return paired[:1]


def _leader_one(path, regions, geometry):
    start = np.asarray(path[0], dtype=float)
    end = np.asarray(path[-1], dtype=float)
    region = _nearest_region(start, regions)
    geom = _nearest_geom(end, geometry)
    paired = tuple(
        _link(region[0], geom[0], "leader_line", {"path_ref": "leader"})
        for _ in range(len(region) * len(geom))
    )
    return paired[:1]


def _points_of(geometry):
    return np.asarray([_geom_point(entity) for entity in geometry], dtype=float)


def _closest(points, centre):
    return int(np.argmin(((points - centre) ** 2).sum(axis=1)))


def _proximity(regions, geometry):
    """Every region's nearest entity, with the point matrix built ONCE.

    MEASURED 2026-09-21: 115.7 s of a 500 s MEASURE. Swapping the sort for a
    `min` barely moved it, because the cost was never the ordering — it was
    `_dist` allocating three numpy arrays on each of 300 x 3398 calls. One
    (n, 2) matrix and a vectorised argmin per region is the same answer with
    300 numpy operations instead of a million Python ones.

    Squared distance, deliberately: argmin over d^2 is argmin over d, and
    the square root was a million wasted calls."""
    return _PROX[len(regions) > 0 and len(geometry) > 0](regions, geometry)


def _prox_many(regions, geometry):
    points = _points_of(geometry)
    return tuple(
        _link(region, geometry[_closest(points, _center_of(region))], "proximity")
        for region in regions
    )


_PROX = {True: _prox_many, False: lambda _r, _g: ()}


def _spans(spans, regions, geometry):
    return tuple(item for span in spans for item in _span_one(span, regions, geometry))


def _leaders(leaders, regions, geometry):
    return tuple(item for path in leaders for item in _leader_one(path, regions, geometry))


def _trace(binary, regions, geometry, dpi):
    return _TRACE[binary is not None and len(regions) > 0 and len(geometry) > 0](
        binary, regions, geometry, dpi
    )


def _skeleton_links(binary, regions, geometry, dpi):
    import numpy as np
    from skimage.morphology import skeletonize

    skel = skeletonize(np.asarray(binary) < 128)
    index = _hit_index(geometry)
    rounds = leader_rounds(dpi)
    return tuple(
        item
        for region in regions
        for item in _walk(skel, region, geometry, index, rounds)
    )


def _starts(skel, region):
    import numpy as np

    x0, y0, x1, y1 = region["bbox"]
    pad = 4
    y_a = max(int(y0) - pad, 0)
    x_a = max(int(x0) - pad, 0)
    y_b = min(int(y1) + pad, skel.shape[0])
    x_b = min(int(x1) + pad, skel.shape[1])
    ys, xs = np.where(skel[y_a:y_b, x_a:x_b])
    return tuple(zip((ys + y_a).tolist(), (xs + x_a).tolist()))


def _hit_index(geometry):
    """The geometry as two arrays, built ONCE per traced page.

    MEASURED 2026-09-21: `_geom_hit` scanned all 3398 entities for EVERY
    skeleton node, with three numpy allocations per comparison, inside a BFS
    bounded at 4000 steps, per start, per region. `links` cost 94.7 s of a
    233 s MEASURE even after the proximity fix, and this was all of it.

    Squared radii so the query never takes a square root."""
    pts = np.asarray([_geom_point(entity) for entity in geometry], dtype=float).reshape(-1, 2)
    reach = np.asarray(
        [float(entity.get("radius", entity.get("radius_px", 8.0))) + 4.0 for entity in geometry],
        dtype=float,
    )
    return pts, reach * reach


def _hit_at(yx, geometry, index):
    """First entity within reach, in ORIGINAL order — `argmax` on the boolean
    mask is the first True, which is what the scan-and-take-one returned."""
    pts, reach2 = index
    y, x = yx
    inside = ((pts - np.array((float(x), float(y)))) ** 2).sum(axis=1) < reach2
    return _HIT[bool(inside.any())](geometry, inside)


_HIT = {True: lambda geometry, inside: (geometry[int(np.argmax(inside))],), False: lambda _g, _i: ()}


def _geom_hit(yx, geometry):
    return _HIT_ANY[len(geometry) > 0](yx, geometry)


_HIT_ANY = {True: lambda yx, g: _hit_at(yx, g, _hit_index(g)), False: lambda _y, _g: ()}


#: How far a leader line reaches, in MILLIMETRES.
#:
#: The bound used to be `range(4000)`, and each round expands the frontier
#: by one pixel of radius — so it was 4000 px, larger than the 3425 px page
#: it walks. It terminated early only because it FOUND something.
#:
#: MEASURED 2026-09-22: page 1 of `143-260302-5738-NGN-HX` offered 3398
#: circle fits, so nearly every walk hit one within a few pixels and the
#: bound never mattered (MEASURE 85.9 s). With `geometry/cap.py` reducing
#: that pool to 20, the walks find nothing and run to the bound on 293
#: regions x up to 8 starts each — MEASURE did not finish in TEN MINUTES.
#:
#: 60 mm is a fact about drafting, not a tuning knob: a leader is a short
#: annotation stroke from a note to the feature it names, not a path across
#: the sheet. A stroke longer than this is not a leader and following it
#: produces an association nobody drew.
LEADER_REACH_MM = 60.0
#: And how much INK one walk may visit before it is no longer following a
#: leader. The radius bound alone is not enough: on a skeleton that is
#: CONNECTED across the sheet — hatching, a ruled title block, a border —
#: a 472-round breadth-first search still reaches every pixel within that
#: radius, which on a dense CAD page is hundreds of thousands of nodes, in
#: Python, per start, per region.
#:
#: A leader is a thin stroke. A walk that has visited this many pixels has
#: escaped into the drawing's connected ink and is answering a different
#: question, so it stops and reports nothing rather than reporting whatever
#: it eventually bumps into.
LEADER_MAX_NODES = 2000


def leader_rounds(dpi):
    """The radius bound in pixels, which is also the round count."""
    return max(int(round(LEADER_REACH_MM * float(dpi or 200.0) / 25.4)), 8)


def _expand(skel, frontier, seen, h, w):
    """One BFS ring, with each node claimed AS IT IS FOUND.

    THE FRONTIER USED TO CONTAIN DUPLICATES. `seen` was updated only after
    the whole ring had been built, so a node reachable from three frontier
    cells entered `nxt` three times, and the next round expanded all three.
    The frontier multiplied while `seen` — which is deduplicated by being a
    set — grew slowly, so every bound expressed in visited NODES failed to
    bind and the walk ran until its round count ran out.

    MEASURED 2026-09-22 on a 600x600 skeleton connected across the image:
    ONE walk did not finish in 110 seconds. Claiming each node into `seen`
    inside the loop is the whole fix; the answer is identical, because a
    breadth-first search visits each node once by definition."""
    fresh = []
    for y, x in frontier:
        for ny in range(max(y - 1, 0), min(y + 2, h)):
            for nx in range(max(x - 1, 0), min(x + 2, w)):
                node = (ny, nx)
                claim = node not in seen and bool(skel[ny, nx])
                _CLAIM[claim](seen, fresh, node)
    return tuple(fresh)


def _claim(seen, fresh, node):
    seen.add(node)
    fresh.append(node)


_CLAIM = {True: _claim, False: lambda *_a: None}


def _walk_from(skel, start, geometry, index, rounds):
    h, w = skel.shape
    seen = {start}
    first = _hit_at(start, geometry, index)
    frontier = (start,)
    for _step in range(rounds):
        nxt = _expand(skel, frontier, seen, h, w)
        hits = first + tuple(hit for node in nxt for hit in _hit_at(node, geometry, index))
        first = ()
        frontier = nxt
        found = hits[:1]
        keep_going = found == () and len(frontier) > 0 and len(seen) <= LEADER_MAX_NODES
        outcome = {True: None, False: found}[keep_going]
        if outcome is not None:
            return outcome
    return ()


def _walk(skel, region, geometry, index, rounds):
    starts = _starts(skel, region)
    reached = tuple(
        _link(region, hit[0], "leader_line", {"path_ref": "skeleton"})
        for start in starts[:8]
        for hit in (_walk_from(skel, start, geometry, index, rounds),)
        if hit
    )
    return reached[:1]


def _empty_trace(*_a):
    return ()


_TRACE = {True: _skeleton_links, False: _empty_trace}


PRODUCERS = {
    "dimension_span": _spans,
    "leader_line": _leaders,
    "proximity": lambda _s, regions, geometry: _proximity(regions, geometry),
}


def measure(regions=(), geometry=(), *, spans=(), leaders=(), binary=None, dpi=200.0):
    payloads = {
        "dimension_span": spans,
        "leader_line": leaders,
        "proximity": (),
    }
    out = {name: PRODUCERS[name](payloads[name], regions, geometry) for name in PRODUCERS}
    traced = _trace(binary, regions, geometry, dpi)
    return {**out, "leader_line": out["leader_line"] + traced}
