"""Flattening a v2 ``PathEntity`` edge loop into points.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

§4.1. A path is the representation; a polygon is what every downstream consumer
already speaks — OpenSCAD's ``polygon()``, the span/extent maths in ``resolve``, the
DXF profile, the re-projection comparator. One flattener, used by all of them, so a
part cannot be one shape in the preview and another in the STEP.

ARCS ARE APPROXIMATED HERE AND ONLY HERE. CadQuery gets the arc as an arc — it has
exact B-Rep circular edges and the STEP file is the manufacturing truth, so nothing
is discretised on the path that leads to a machine. This module serves the consumers
that need a polyline, and it says so: an approximation that leaks into the STEP would
be a part whose curves are 32 tiny facets, which is a different part.

The tessellation is deterministic — a fixed angular step, not an adaptive tolerance —
because a golden that changes when the arc radius changes is a golden nobody can use.
"""
from __future__ import annotations

import math

from typing import Any

from factory_kernel.ir import ArcSegment, LineSegment, PathEntity

#: Degrees of arc per chord. 6° gives ≤0.14 % sagitta error, which is well under the
#: line width of any preview and far under the tolerance of any drawing. Fixed rather
#: than adaptive so the same path always flattens to the same points.
ARC_STEP_DEG = 6.0


class PathGeometryError(ValueError):
    """A path that does not describe a curve — never silently repaired."""


def arc_centre(
    start: tuple[float, float],
    end: tuple[float, float],
    radius: float,
    *,
    sweep: str,
    large: bool,
) -> tuple[float, float]:
    """The centre of the circle through ``start`` and ``end`` at ``radius``.

    Two points and a radius admit two centres; ``sweep`` and ``large`` pick one, the
    same two bits SVG uses. A radius smaller than half the chord admits none, and that
    is a reading error rather than a geometry to nudge — an arc silently grown to fit
    is a fillet the drawing never called for, so it raises.
    """
    (x0, y0), (x1, y1) = start, end
    dx, dy = x1 - x0, y1 - y0
    chord = math.hypot(dx, dy)
    if chord == 0:
        raise PathGeometryError("arc start and end coincide — no unique circle")
    half = chord / 2.0
    if radius < half - 1e-9:
        raise PathGeometryError(
            f"arc radius {radius} cannot span a chord of {chord:.4f}"
        )
    # distance from the chord midpoint to the centre
    offset = math.sqrt(max(0.0, radius * radius - half * half))
    mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    # unit normal to the chord
    nx, ny = -dy / chord, dx / chord
    # Of the two candidate centres, which one gives the requested sweep+size is a
    # single sign; it flips with each of the two bits, so their XOR chooses it.
    sign = 1.0 if (sweep == "ccw") != bool(large) else -1.0
    return mx + sign * offset * nx, my + sign * offset * ny


def arc_points(
    start: tuple[float, float],
    segment: ArcSegment,
    *,
    step_deg: float = ARC_STEP_DEG,
    on_impossible: str = "raise",
) -> list[tuple[float, float]]:
    """Points along the arc, EXCLUDING ``start`` and INCLUDING the end point.

    ``on_impossible="chord"`` turns an arc that describes no circle into the straight
    line between its ends -- the one substitution that invents nothing, the same rule
    the `arc_to_chord` repair applies -- so a GEOMETRIC consumer can still answer. The
    default raises, and `path_geometry_problem` depends on that: the flag on the job
    comes from the strict question, the model comes from the lenient one.

    MEASURED 2026-09-12: a vision path carried `R5` across a 40 mm chord; the verifier
    flagged it, the repair was not accepted, and then `resolve()` raised inside the
    API's spec-text rendering -- the operator got FAILED and no geometry for a flagged
    part that could have been built.
    """
    end = (float(segment.to[0]), float(segment.to[1]))
    try:
        cx, cy = arc_centre(
            start, end, float(segment.radius), sweep=segment.sweep, large=segment.large
        )
    except PathGeometryError:
        if on_impossible == "chord":
            return [end]
        raise
    a0 = math.atan2(start[1] - cy, start[0] - cx)
    a1 = math.atan2(end[1] - cy, end[0] - cx)
    sweep_angle = a1 - a0
    if segment.sweep == "ccw":
        while sweep_angle <= 0:
            sweep_angle += 2 * math.pi
    else:
        while sweep_angle >= 0:
            sweep_angle -= 2 * math.pi
    steps = max(1, int(math.ceil(abs(sweep_angle) / math.radians(step_deg))))
    r = float(segment.radius)
    out: list[tuple[float, float]] = []
    for i in range(1, steps + 1):
        a = a0 + sweep_angle * (i / steps)
        out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    # land exactly on the stated end point rather than on a rounded reconstruction
    out[-1] = end
    return out


def arc_midpoint(
    start: tuple[float, float], segment: ArcSegment
) -> tuple[float, float]:
    """The EXACT point halfway along the arc.

    Not a tessellation sample — it is computed from the centre, so a three-point arc
    reconstructed through it is the same circle, not an approximation of one. That is
    what lets the CadQuery lane carry a v2 arc as a real B-Rep circular edge for every
    sweep/large combination, while OpenSCAD (which has no arcs) takes the polyline.
    """
    end = (float(segment.to[0]), float(segment.to[1]))
    cx, cy = arc_centre(
        start, end, float(segment.radius), sweep=segment.sweep, large=segment.large
    )
    a0 = math.atan2(start[1] - cy, start[0] - cx)
    a1 = math.atan2(end[1] - cy, end[0] - cx)
    sweep_angle = a1 - a0
    if segment.sweep == "ccw":
        while sweep_angle <= 0:
            sweep_angle += 2 * math.pi
    else:
        while sweep_angle >= 0:
            sweep_angle -= 2 * math.pi
    a = a0 + sweep_angle / 2.0
    r = float(segment.radius)
    return cx + r * math.cos(a), cy + r * math.sin(a)


def path_points(
    path: PathEntity, *, step_deg: float = ARC_STEP_DEG, on_impossible: str = "raise"
) -> list[tuple[float, float]]:
    """The path as a polyline, starting at ``path.start``.

    A closed path does NOT repeat its first point at the end: ``polygon()`` and every
    consumer here treats the loop as implicit, and a duplicated vertex shows up as a
    zero-length edge in the DXF and as a degenerate face in the mesh.
    """
    pts: list[tuple[float, float]] = [(float(path.start[0]), float(path.start[1]))]
    for seg in path.segments:
        if isinstance(seg, LineSegment):
            pts.append((float(seg.to[0]), float(seg.to[1])))
        elif isinstance(seg, ArcSegment):
            pts.extend(arc_points(pts[-1], seg, step_deg=step_deg, on_impossible=on_impossible))
        else:  # pragma: no cover — the discriminated union admits nothing else
            raise PathGeometryError(f"unknown path segment: {seg!r}")
    if path.closed and len(pts) > 1 and _close_enough(pts[0], pts[-1]):
        pts.pop()
    return pts


def path_geometry_problem(path: PathEntity) -> str | None:
    """Why ``path_points`` would refuse this path, or ``None`` if it flattens.

    The question ``arc_centre`` answers by raising, asked without raising — so a caller
    can turn an unreadable arc into a worklist item instead of a traceback. It runs the
    real flattener rather than re-deriving the test, because a second copy of "is this
    arc possible" is a copy that drifts from the one that actually decides.
    """
    try:
        path_points(path)
    except PathGeometryError as exc:
        return str(exc)
    return None


def path_is_closed_geometrically(path: PathEntity) -> bool:
    """Whether the loop actually returns to its start, whatever ``closed`` claims.

    ``closed=True`` on a path whose last point is somewhere else is a contradiction
    the emitters must not resolve on their own: OpenSCAD would silently close it with
    a straight edge the drawing never showed, and the resulting part would be wrong in
    a way that renders perfectly.
    """
    pts = path_points(path, on_impossible="chord")
    if not path.closed:
        return False
    if len(pts) < 3:
        return False
    last = (float(path.segments[-1].to[0]), float(path.segments[-1].to[1]))
    return _close_enough(pts[0], last)


#: Corner order for `rounded_rect_path`, matching `geometry_cv.CORNER_NAMES`.
ROUNDED_RECT_CORNERS = ("top_left", "top_right", "bottom_right", "bottom_left")


def rounded_rect_path(
    w: float, h: float, radii: dict[str, float] | None = None, *, eid: str = "plate"
) -> dict[str, Any]:
    """A ``w`` x ``h`` outline as a closed path, with a radius on any named corner.

    Origin bottom-left, walked counter-clockwise, arcs `ccw` -- the shape
    `_repair_self_crossing_outline` has always built for a stated `R`, generalised so
    the corners can differ. A corner with no radius (or zero) is simply a vertex, so a
    plate rounded only along its top edge is one path, not a special case.

    The extent is exactly ``w`` x ``h``: every arc is tangent to the two edges it joins
    and bulges nowhere outside them, which is what lets `plate.w` / `plate.h` still
    describe it (`verify._extent_already_satisfies`).
    """
    r = {k: max(0.0, float((radii or {}).get(k, 0.0) or 0.0)) for k in ROUNDED_RECT_CORNERS}
    cap = min(w, h) / 2.0
    for k in r:
        if r[k] > cap:
            r[k] = 0.0                      # a radius that cannot fit is not a radius
    tl, tr, br, bl = (r["top_left"], r["top_right"], r["bottom_right"], r["bottom_left"])
    segments: list[dict[str, Any]] = []

    def arc_to(x: float, y: float, radius: float) -> None:
        segments.append({"kind": "arc", "to": [round(x, 3), round(y, 3)],
                         "radius": round(radius, 3), "sweep": "ccw"})

    def line_to(x: float, y: float) -> None:
        # A LINE THAT GOES NOWHERE IS NOT A LINE. When two radii meet -- the end cap of
        # a strip, where both corner radii are half the width -- the straight run
        # between them has zero length, and emitting it makes the loop return to a
        # point it is already at. `path_revisits_a_vertex` calls that self-crossing,
        # which is a HARD blocker: the shape would be correct and refused.
        here = (round(x, 3), round(y, 3))
        prev = tuple(segments[-1]["to"]) if segments else (round(bl, 3), 0.0)
        if here == prev:
            return
        segments.append({"kind": "line", "to": [here[0], here[1]]})

    line_to(w - br, 0.0)
    if br:
        arc_to(w, br, br)
    line_to(w, h - tr)
    if tr:
        arc_to(w - tr, h, tr)
    line_to(tl, h)
    if tl:
        arc_to(0.0, h - tl, tl)
    line_to(0.0, bl)
    if bl:
        arc_to(bl, 0.0, bl)
    return {"kind": "path", "id": eid, "start": [round(bl, 3), 0.0],
            "closed": True, "segments": segments}


def path_revisits_a_vertex(path: PathEntity, *, eps: float = 1e-6) -> bool:
    """True when the loop returns to a point it has already been at.

    A simple boundary visits each corner once; only the closing point repeats. A loop
    that comes back is not the outline of anything -- it crosses itself, and the region
    it "encloses" depends on a fill rule rather than on the drawing.

    MEASURED 2026-09-12 on an 80 x 80 flange: the vision lane emitted an eleven-segment
    loop in which (62, 40), (80, 40) and (62, 60.1) each appear three times. Every
    consumer downstream treated it as the part -- the extent, the holes, the DXF -- and
    the operator was shown a shape the sheet does not contain.
    """
    pts = [(float(path.start[0]), float(path.start[1]))]
    pts += [(float(s.to[0]), float(s.to[1])) for s in path.segments]
    if len(pts) > 1 and _close_enough(pts[0], pts[-1], eps):
        pts.pop()
    for i, a in enumerate(pts):
        for b in pts[i + 1:]:
            if _close_enough(a, b, eps):
                return True
    return False


#: Above this many flattened points the edge-pair test is skipped (a vertex revisit is
#: still asked). An outline the reader returns has tens of points; the bound keeps a
#: quadratic test from ever meeting a page-scale polyline.
_CROSSING_TEST_MAX_POINTS = 2000


def _orient(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float],
            eps: float) -> int:
    cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return 0 if abs(cross) <= eps else (1 if cross > 0 else -1)


def _edges_cross(p1: tuple[float, float], p2: tuple[float, float],
                 p3: tuple[float, float], p4: tuple[float, float], eps: float) -> bool:
    """Whether two edges cross at a point interior to both (a proper crossing)."""
    o1, o2 = _orient(p1, p2, p3, eps), _orient(p1, p2, p4, eps)
    o3, o4 = _orient(p3, p4, p1, eps), _orient(p3, p4, p2, eps)
    return o1 * o2 < 0 and o3 * o4 < 0


def path_crosses_itself(path: PathEntity, *, eps: float = 1e-6) -> bool:
    """True when the loop revisits a vertex OR two of its non-adjacent edges cross.

    `path_revisits_a_vertex` catches a notch traced back and forth; it cannot see a loop
    that crosses BETWEEN vertices. MEASURED 2026-09-24 on 7098-260302-1668-TN: the
    vision model's nine-segment outline ran out to (338, 80) and closed straight back to
    (0, 0), cutting the edge at x = 120. No vertex repeats, so verify passed it, the
    rebuild never ran, and the emitter produced an empty body (`emit_empty`, no solid).
    """
    if path_revisits_a_vertex(path, eps=eps):
        return True
    try:
        pts = path_points(path, on_impossible="chord")
    except Exception:  # noqa: BLE001 -- an unflattenable path is path_geometry_invalid's
        return False
    n = len(pts)
    if n < 4 or n > _CROSSING_TEST_MAX_POINTS or not path.closed:
        return False
    edges = [(pts[i], pts[(i + 1) % n]) for i in range(n)]
    span = max(max(p[0] for p in pts) - min(p[0] for p in pts),
               max(p[1] for p in pts) - min(p[1] for p in pts), 1.0)
    tol = eps * span * span
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue                   # the closing edge meets the first one
            if _edges_cross(*edges[i], *edges[j], tol):
                return True
    return False


def path_extent(path: PathEntity) -> tuple[float, float, float, float]:
    """``(min_x, min_y, max_x, max_y)`` of the flattened path."""
    pts = path_points(path, on_impossible="chord")
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _close_enough(a: tuple[float, float], b: tuple[float, float], eps: float = 1e-6) -> bool:
    return abs(a[0] - b[0]) <= eps and abs(a[1] - b[1]) <= eps
