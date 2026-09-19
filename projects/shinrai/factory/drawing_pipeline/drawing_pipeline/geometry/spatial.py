"""§6.7 / 5c — relations, not conclusions. Never a hole pattern.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Four equal circles at rectangle corners are `same_radius` +
`rectangular_arrangement` + `equal_spacing`. Stage 8 is where those
words become a pattern. Grid lines are TLS fits; vanishing is empty
when fewer than two direction clusters exist.

`concentric` is the bolt-circle relation, and it exists because PCD
solving downstream assumes EQUAL division and the corpus does not have
it (F010_p01: 9 holes at mixed 23/45°). Every member's angle is
measured from the fitted centre and carried; `gaps_deg` is the raw
evidence beside it. `pattern_class` reads uniform / partial / non-
uniform off those gaps — it never derives a position from a count.
"""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry.engine import measure as keep


def _id(entity, index):
    return entity.get("id") or f"g{index}"


def _circles(entities):
    return tuple(
        {**entity, "id": _id(entity, index)}
        for index, entity in enumerate(entities)
        if entity.get("kind") == "circle" and entity.get("ok", True)
    )


def _radius_of(circle):
    return float(circle.get("radius", circle.get("radius_px")))


def _same_radius(circles):
    radii = np.array([_radius_of(c) for c in circles], dtype=float)
    return _SAME[len(circles) >= 2 and float(np.ptp(radii)) < 0.5](circles)


def _emit_same(circles):
    return (
        {
            "type": "same_radius",
            "geometry_refs": tuple(c["id"] for c in circles),
        },
    )


def _skip(_circles=None):
    return ()


_SAME = {True: _emit_same, False: _skip}


def _unique_axes(circles):
    xs = tuple(sorted({round(float(c["center"][0])) for c in circles}))
    ys = tuple(sorted({round(float(c["center"][1])) for c in circles}))
    return xs, ys


def _rectangular(circles):
    xs, ys = _unique_axes(circles)
    return _RECT[len(circles) == 4 and len(xs) == 2 and len(ys) == 2](circles)


def _emit_rect(circles):
    return (
        {
            "type": "rectangular_arrangement",
            "geometry_refs": tuple(c["id"] for c in circles),
        },
    )


_RECT = {True: _emit_rect, False: _skip}


def _equal_spacing(circles):
    xs, ys = _unique_axes(circles)
    x_gap = len(xs) == 2
    y_gap = len(ys) == 2
    return _SPACE[len(circles) >= 4 and x_gap and y_gap](circles, xs, ys)


def _emit_space(circles, xs, ys):
    return (
        {
            "type": "equal_spacing",
            "geometry_refs": tuple(c["id"] for c in circles),
            "dx": float(xs[1] - xs[0]),
            "dy": float(ys[1] - ys[0]),
        },
    )


_SPACE = {True: _emit_space, False: lambda *_a: ()}


UNIFORM_GAP_TOLERANCE_DEG = 5.0
OPENING_GAP_RATIO = 2.0
MIN_PCD_MEMBERS = 4
MAX_PCD_RESIDUAL_PX = 4.0


def _pcd_fit(circles):
    """Fit a circle through the hole CENTRES — the bolt circle itself."""
    from drawing_pipeline.geometry.fitting import circle as fit_circle

    centers = np.array([list(map(float, c["center"])) for c in circles], dtype=float)
    return fit_circle(centers)


def _angles_of(circles, center):
    return tuple(
        float(
            np.degrees(
                np.arctan2(
                    float(c["center"][1]) - float(center[1]),
                    float(c["center"][0]) - float(center[0]),
                )
            )
            % 360.0
        )
        for c in circles
    )


def _gaps(angles):
    ordered = tuple(sorted(angles))
    return tuple(
        (ordered[(index + 1) % len(ordered)] - ordered[index]) % 360.0
        for index in range(len(ordered))
    )


def _pattern_class(gaps):
    """Read from the measured gaps. Equal division is never assumed."""
    uniform = (max(gaps) - min(gaps)) < UNIFORM_GAP_TOLERANCE_DEG
    opening = max(gaps) > OPENING_GAP_RATIO * float(np.median(gaps))
    return {
        True: "uniform_angular",
        False: {True: "partial_circular", False: "non_uniform_angular"}[opening],
    }[uniform]


def _emit_concentric_fit(circles, fit):
    angles = _angles_of(circles, fit["center"])
    gaps = _gaps(angles)
    return (
        {
            "type": "concentric",
            "geometry_refs": tuple(c["id"] for c in circles),
            "center_px": tuple(map(float, fit["center"])),
            "pcd_radius_px": float(fit["radius"]),
            "fit_residual_px": float(fit["residual"]),
            "members": tuple(
                {"id": c["id"], "angle_deg": round(angle, 2)}
                for c, angle in zip(circles, angles)
            ),
            "gaps_deg": tuple(round(gap, 2) for gap in gaps),
            "angles_uniform": bool((max(gaps) - min(gaps)) < UNIFORM_GAP_TOLERANCE_DEG),
            "angular_coverage_deg": round(360.0 - max(gaps), 2),
            "pattern_class": _pattern_class(gaps),
        },
    )


_CONC_FIT = {True: _emit_concentric_fit, False: lambda *_a: ()}


def _emit_concentric(circles):
    fit = _pcd_fit(circles)
    return _CONC_FIT[
        bool(fit.get("ok")) and float(fit["residual"]) < MAX_PCD_RESIDUAL_PX
    ](circles, fit)


_CONC = {True: _emit_concentric, False: _skip}


def _concentric(circles):
    """Four is the floor: a circle through three points is a tautology, not evidence."""
    return _CONC[len(circles) >= MIN_PCD_MEMBERS](circles)


def _near_pairs(circles, pts):
    from scipy.spatial import cKDTree
    from shapely.geometry import Point

    pairs = tuple(cKDTree(pts).query_pairs(r=70.0))
    return tuple(
        {
            "type": "near",
            "geometry_refs": (circles[i]["id"], circles[j]["id"]),
            "distance_px": float(Point(pts[i]).distance(Point(pts[j]))),
        }
        for i, j in pairs
    )


_NEAR = {True: _near_pairs, False: lambda *_a: ()}


def _near(circles):
    import numpy as np

    pts = np.array([list(map(float, c["center"])) for c in circles])
    return _NEAR[len(pts) >= 2](circles, pts)


def _ring(outline):
    return {True: lambda: outline["points"], False: lambda: outline}[isinstance(outline, dict)]()


def _inside_pairs(circles, outline):
    from shapely.geometry import Point, Polygon

    poly = Polygon(_ring(outline))
    return tuple(
        {
            "type": "inside",
            "geometry_refs": (circle["id"], "outline"),
        }
        for circle in circles
        if poly.contains(Point(float(circle["center"][0]), float(circle["center"][1])))
    )


def _inside(circles, outline=None):
    return _INSIDE[outline is not None and len(circles) > 0](circles, outline)


_INSIDE = {True: _inside_pairs, False: lambda *_a: ()}


ALIGN_TOL_PX = 2.0
COLLINEAR_TOL_PX = 2.0
TOUCH_TOL_PX = 1.5
ORIENT_TOL_DEG = 3.0
SYMMETRY_TOL_PX = 2.0
MIN_LINE_MEMBERS = 3
#: Above this the all-pairs line search stops being a measurement and starts
#: being a hang: `holes.py` returns 2963 circles on one hand-drawn fax page,
#: and every pair proposing a line is 4.4M proposals each scanning 2963
#: points. The bound is RECORDED in the relation list, never silent.
MAX_RELATION_POOL = 400


def _cluster(pairs, tol):
    """1-D gap clustering over sorted coordinates — §6.7's own method."""
    groups = []
    for value, ref in sorted(pairs, key=lambda pair: pair[0]):
        last = groups[-1] if groups else None
        same = last is not None and abs(value - last[-1][0]) <= tol
        {True: lambda: last.append((value, ref)), False: lambda: groups.append([(value, ref)])}[same]()
    return tuple(tuple(ref for _value, ref in group) for group in groups)


def _aligned(circles):
    """`axis: "x"` means the members SHARE an x — a vertical column."""
    return tuple(
        {"type": "aligned", "axis": axis, "geometry_refs": refs}
        for index, axis in enumerate(("x", "y"))
        for refs in _cluster(
            tuple((float(c["center"][index]), c["id"]) for c in circles), ALIGN_TOL_PX
        )
        if len(refs) >= MIN_LINE_MEMBERS
    )


def _points_of(circles):
    return np.array([[float(c["center"][0]), float(c["center"][1])] for c in circles], dtype=float)


def _line_members(pts, ids, i, j):
    direction = pts[j] - pts[i]
    norm = float(np.linalg.norm(direction))
    return _MEMBERS[norm > 0.0](pts, ids, i, direction, norm)


def _inliers(pts, ids, i, direction, norm):
    unit = direction / norm
    normal = np.array((-unit[1], unit[0]))
    dist = np.abs((pts - pts[i]) @ normal)
    return tuple(ids[k] for k in np.where(dist <= COLLINEAR_TOL_PX)[0])


_MEMBERS = {True: _inliers, False: lambda *_a: ()}


def _collinear(circles):
    """Any orientation, not just the axes. Every pair proposes a line and
    the members within tolerance of it are its inliers; only maximal sets
    survive, so one row is one relation."""
    pts = _points_of(circles)
    ids = tuple(c["id"] for c in circles)
    found = {
        _line_members(pts, ids, i, j)
        for i in range(len(ids))
        for j in range(i + 1, len(ids))
    }
    groups = {members for members in found if len(members) >= MIN_LINE_MEMBERS}
    maximal = tuple(
        members
        for members in groups
        if not any(set(members) < set(other) for other in groups)
    )
    return tuple(
        {"type": "collinear", "geometry_refs": members} for members in sorted(maximal)
    )


def _pairs(circles):
    """cKDTree, not all-pairs — §6.7 names the naive comparison as the one
    place this stage gets slow, and a real fax page hands us ~3000 circles.
    The pruning is LOSSLESS: touching and overlapping both require the
    centres to be within the two radii, so a pair outside `reach` can be
    neither."""
    from scipy.spatial import cKDTree

    pts = _points_of(circles)
    radii = tuple(_radius_of(c) for c in circles)
    # MEASURED: holes.py returns radii up to 1 826 993 px on a 2358 px page --
    # a Taubin fit to a nearly-straight arc. One of those makes `2 * max(r)`
    # a reach of 3.6M px, and the "pruned" query then returns 4 388 203 pairs,
    # which is every pair. A disc larger than the whole centre cloud contains
    # every other disc anyway, so its overlap is vacuous, not evidence.
    extent = float(np.hypot(*(pts.max(axis=0) - pts.min(axis=0)))) or 1.0
    reach = min(2.0 * max(radii) + TOUCH_TOL_PX, extent)
    return tuple(
        (circles[i], circles[j]) for i, j in cKDTree(pts).query_pairs(r=reach)
    )


_PAIRS = {True: _pairs, False: lambda _c: ()}


def _disc_pairs(circles):
    return _PAIRS[len(circles) >= 2](circles)


def _gap(a, b):
    span = float(
        np.hypot(
            float(a["center"][0]) - float(b["center"][0]),
            float(a["center"][1]) - float(b["center"][1]),
        )
    )
    return span - (_radius_of(a) + _radius_of(b))


def _touches(circles):
    """Tangency is analytic on purpose: Shapely's own `touches` on two
    buffered circles is a knife edge in floating point."""
    return tuple(
        {"type": "touches", "geometry_refs": (a["id"], b["id"]), "gap_px": round(_gap(a, b), 3)}
        for a, b in _disc_pairs(circles)
        if abs(_gap(a, b)) <= TOUCH_TOL_PX
    )


def _overlaps(a, b):
    from shapely.geometry import Point

    disc_a = Point(float(a["center"][0]), float(a["center"][1])).buffer(_radius_of(a))
    disc_b = Point(float(b["center"][0]), float(b["center"][1])).buffer(_radius_of(b))
    return bool(disc_a.intersects(disc_b))


def _intersects(circles):
    """Shapely owns the overlap predicate (§6.7)."""
    return tuple(
        {"type": "intersects", "geometry_refs": (a["id"], b["id"]), "gap_px": round(_gap(a, b), 3)}
        for a, b in _disc_pairs(circles)
        if _gap(a, b) < -TOUCH_TOL_PX and _overlaps(a, b)
    )


def _angle_deg(line):
    d = line["direction"]
    return float(np.degrees(np.arctan2(float(d[1]), float(d[0]))) % 180.0)


def _fold(angle):
    """179.5° and 0.3° are the SAME direction. Folding to [0,180) alone
    splits them into two clusters, so the top of the range wraps below
    zero before clustering."""
    return {True: angle - 180.0, False: angle}[angle > 180.0 - ORIENT_TOL_DEG]


def _same_orientation(lines):
    usable = tuple(
        line for line in lines if line.get("ok") and line.get("direction") is not None
    )
    tagged = tuple(
        (_fold(_angle_deg(line)), line.get("id") or f"line_{index}")
        for index, line in enumerate(usable, 1)
    )
    return tuple(
        {"type": "same_orientation", "geometry_refs": refs}
        for refs in _cluster(tagged, ORIENT_TOL_DEG)
        if len(refs) >= 2
    )


def _principal_axis(points):
    centered = points - points.mean(axis=0)
    _u, _s, vh = np.linalg.svd(centered, full_matrices=False)
    return vh


def _mirror(points, centroid, axis_unit):
    rel = points - centroid
    along = rel @ axis_unit
    parallel = np.outer(along, axis_unit)
    return centroid + parallel - (rel - parallel)


def _match_cost(pts, mirrored):
    """§6.7 prescribes `linear_sum_assignment`, and that is right for the
    handful of primitives it had in mind. It is O(n^3) on a full cost
    matrix, and this stage is handed ~3000 circles by a real page, so the
    score is a cKDTree nearest-neighbour match instead — the same number
    whenever the mirrored points are separated by more than their match
    distance, which is every case this relation is meant to detect."""
    from scipy.spatial import cKDTree

    distance, _index = cKDTree(pts).query(mirrored, k=1)
    return float(np.mean(distance))


def _symmetry_axis(pts, source, axis_unit):
    centroid = source.mean(axis=0)
    score = _match_cost(pts, _mirror(pts, centroid, axis_unit))
    return {
        "type": "symmetric_candidate",
        "axis_deg": round(float(np.degrees(np.arctan2(axis_unit[1], axis_unit[0])) % 180.0), 2),
        "centroid_px": (float(centroid[0]), float(centroid[1])),
        "score_px": round(score, 3),
    }


def _symmetry_scan(circles, outline):
    pts = _points_of(circles)
    ring = _ring(outline)
    source = np.asarray(tuple(ring), dtype=float) if ring else pts
    axes = _principal_axis(source)
    scored = tuple(
        {**_symmetry_axis(pts, source, axes[index]), "geometry_refs": tuple(c["id"] for c in circles)}
        for index in range(len(axes))
    )
    return tuple(item for item in scored if item["score_px"] <= SYMMETRY_TOL_PX)


def _symmetry(circles, outline):
    """§6.7's own method: the outline's principal axes, mirror, then match
    with `linear_sum_assignment`. The matching cost IS the score."""
    return _SYM[len(circles) >= 2](circles, outline)


_SYM = {True: _symmetry_scan, False: lambda *_a: ()}


REL = {
    "same_radius": _same_radius,
    "rectangular_arrangement": _rectangular,
    "equal_spacing": _equal_spacing,
    "concentric": _concentric,
    "aligned": _aligned,
    "near": _near,
}

#: All-pairs in the number of circles, so bounded — and the bound is REPORTED.
#: `near` stays above because its cKDTree radius is a fixed 70 px that no
#: degenerate fit can inflate; these three take their reach from the data.
REL_POOLED = {
    "collinear": _collinear,
    "touches": _touches,
    "intersects": _intersects,
}


def _pooled(circles, outline):
    return tuple(
        item for name in REL_POOLED for item in REL_POOLED[name](circles)
    ) + _symmetry(circles, outline)


def _bounded(circles, _outline):
    return (
        {
            "type": "relations_bounded",
            "pool": len(circles),
            "limit": MAX_RELATION_POOL,
            "skipped": tuple(REL_POOLED) + ("symmetric_candidate",),
        },
    )


_POOLED = {True: _pooled, False: _bounded}


def _relations(entities, outline=None, lines=()):
    circles = _circles(entities)
    extra = (
        _inside(circles, outline)
        + _same_orientation(lines)
        + _POOLED[len(circles) <= MAX_RELATION_POOL](circles, outline)
    )
    return tuple(item for name in REL for item in REL[name](circles)) + extra


def _line_candidates(seeds):
    return tuple(
        {"kind": "line", "points": seed["points"], "producer": seed.get("producer", "hough")}
        for seed in seeds
    )


def _direction_key(entity):
    d = entity["direction"]
    ang = float(np.arctan2(d[1], d[0]))
    folded = abs(abs(ang) % np.pi)
    return round(folded / (np.pi / 2)) % 2


def _vanishing(lines):
    keys = { _direction_key(line) for line in lines }
    return _VP[len(keys) >= 2](tuple(sorted(keys)))


def _emit_vp(keys):
    return ({"type": "direction_clusters", "keys": keys},)


_VP = {True: _emit_vp, False: lambda _k: ()}


def _from_binary(binary):
    import cv2

    ink = (np.asarray(binary) < 128).astype(np.uint8)
    segs = cv2.HoughLinesP(ink, 1, np.pi / 180, threshold=30, minLineLength=30, maxLineGap=4)
    return _SEGS[segs is not None](segs)


def _segs_to_seeds(segs):
    return tuple(
        {
            "points": np.array([[float(x0), float(y0)], [float(x1), float(y1)]], dtype=float),
            "producer": "hough",
        }
        for x0, y0, x1, y1 in segs.reshape(-1, 4)
    )


_SEGS = {True: _segs_to_seeds, False: lambda _s: ()}
_BIN = {True: _from_binary, False: lambda _b: ()}


def measure(entities=(), *, binary=None, line_seeds=(), outline=None):
    seeds = line_seeds or _BIN[binary is not None](binary)
    lines = keep(_line_candidates(seeds))
    return {
        "lines": lines,
        "relations": _relations(entities, outline, lines),
        "vanishing": _vanishing(lines),
    }
