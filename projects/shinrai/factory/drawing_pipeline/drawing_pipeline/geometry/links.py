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
    ranked = tuple(sorted(geometry, key=lambda entity: _dist(point, _geom_point(entity))))
    return ranked[:1]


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


def _proximity(regions, geometry):
    return tuple(
        _link(region, entity, "proximity")
        for region in regions
        for entity in _nearest_geom(_center_of(region), geometry)
    )


def _spans(spans, regions, geometry):
    return tuple(item for span in spans for item in _span_one(span, regions, geometry))


def _leaders(leaders, regions, geometry):
    return tuple(item for path in leaders for item in _leader_one(path, regions, geometry))


def _trace(binary, regions, geometry):
    return _TRACE[binary is not None and len(regions) > 0 and len(geometry) > 0](
        binary, regions, geometry
    )


def _skeleton_links(binary, regions, geometry):
    import numpy as np
    from skimage.morphology import skeletonize

    skel = skeletonize(np.asarray(binary) < 128)
    return tuple(
        item
        for region in regions
        for item in _walk(skel, region, geometry)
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


def _geom_hit(yx, geometry):
    import numpy as np

    y, x = yx
    p = np.array((float(x), float(y)))
    hits = tuple(
        entity
        for entity in geometry
        if _dist(p, _geom_point(entity)) < float(entity.get("radius", entity.get("radius_px", 8.0))) + 4.0
    )
    return hits[:1]


def _walk_from(skel, start, geometry):
    h, w = skel.shape
    seen = {start}
    first = _geom_hit(start, geometry)
    frontier = (start,)
    for _step in range(4000):
        nxt = tuple(
            (ny, nx)
            for y, x in frontier
            for ny in range(y - 1, y + 2)
            for nx in range(x - 1, x + 2)
            if 0 <= ny < h and 0 <= nx < w and bool(skel[ny, nx]) and (ny, nx) not in seen
        )
        seen.update(nxt)
        hits = first + tuple(hit for node in nxt for hit in _geom_hit(node, geometry))
        first = ()
        frontier = nxt
        found = hits[:1]
        keep_going = found == () and len(frontier) > 0
        outcome = {True: None, False: found}[keep_going]
        if outcome is not None:
            return outcome
    return ()


def _walk(skel, region, geometry):
    starts = _starts(skel, region)
    reached = tuple(
        _link(region, hit[0], "leader_line", {"path_ref": "skeleton"})
        for start in starts[:8]
        for hit in (_walk_from(skel, start, geometry),)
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


def measure(regions=(), geometry=(), *, spans=(), leaders=(), binary=None):
    payloads = {
        "dimension_span": spans,
        "leader_line": leaders,
        "proximity": (),
    }
    out = {name: PRODUCERS[name](payloads[name], regions, geometry) for name in PRODUCERS}
    traced = _trace(binary, regions, geometry)
    return {**out, "leader_line": out["leader_line"] + traced}
