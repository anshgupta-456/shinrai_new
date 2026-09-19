"""Stage 7 2D GCS. Ink positions are the initial guess.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Unknown constraint types contribute no residual. `(46)` / struck never
enter the residual set: they are already not driving. Diameter is never
invented from pixels.
"""
from __future__ import annotations

import math
import re

import numpy as np
from scipy.optimize import least_squares

_NUM = re.compile(r"(\d+(?:\.\d+)?)")


def solve(ir=None, package=None, points=None, constraints=None, **_k):
    body = ir or {}
    given = points
    ink = given or _ink(body)
    ppm = _ppm(package)
    scaled = {True: lambda: _to_mm(ink, ppm), False: lambda: ink}[given is None and ppm is not None]()
    space = {True: "mm", False: {True: "given", False: "px"}[given is not None]}[given is None and ppm is not None]
    csts = {True: lambda: constraints, False: lambda: tuple(body.get("constraints") or ())}[constraints is not None]()
    active = _active(_with_values(tuple(csts or ()), body))
    ids = tuple(scaled)
    dof_left = 2 * len(ids) - sum(RANK[item["type"]] for item in active)
    solved, residual = _RUN[len(active) > 0 and len(ids) > 0](ids, scaled, active)
    moves = tuple(math.hypot(solved[pid][0] - scaled[pid][0], solved[pid][1] - scaled[pid][1]) for pid in ids)
    max_move = max(moves, default=0.0)
    return {
        "points": solved,
        "dof_remaining": dof_left,
        "solve_residual_mm": residual,
        "max_point_move_mm": max_move,
        "status": "proposed",
        "space": space,
        "residual_callouts": tuple(item["original_text"] for item in active if item.get("original_text")),
        "residual_values": tuple(item["value_mm"] for item in active if item.get("value_mm") is not None),
        "disagreement": {True: lambda: {"max_point_move_mm": max_move}, False: lambda: ()}[max_move > 1e-6](),
    }


def dof(constraints=(), points=(), ir=None, **_k):
    body = ir or {}
    ink = points or _ink(body)
    csts = {True: lambda: constraints, False: lambda: tuple(body.get("constraints") or ())}[constraints is not None]()
    active = _active(tuple(csts or ()))
    return {"dof_remaining": 2 * len(ink) - sum(RANK[item["type"]] for item in active)}


def _ink(body):
    feats = tuple((body or {}).get("features") or ())
    return {item["id"]: _xy(item.get("center")) for item in feats if item.get("id") and item.get("center")}


def _ppm(package):
    pkg = package or {}
    pages = tuple(pkg.get("pages") or ())
    values = tuple((page.get("scale") or {}).get("px_per_mm") for page in pages)
    hits = tuple(float(value) for value in values if value)
    top = (pkg.get("scale") or {}).get("px_per_mm")
    fallback = {True: lambda: float(top), False: lambda: None}[bool(top)]()
    return {True: lambda: hits[0], False: lambda: fallback}[len(hits) > 0]()


def _to_mm(ink, ppm):
    return {pid: (xy[0] / ppm, xy[1] / ppm) for pid, xy in ink.items()}


def _xy(center):
    return (float(center[0]), float(center[1]))


def _with_values(csts, body):
    dims = {item["id"]: item for item in (body.get("dimensions") or ()) if item.get("id")}
    return tuple(_fill(item, dims) for item in csts)


def _fill(item, dims):
    dim = dims.get(item.get("dimension_id") or "")
    extra = {True: lambda: {"value_mm": dim.get("value_mm"), "original_text": dim.get("original_text")}, False: lambda: {}}[bool(dim)]()
    merged = {**extra, **item}
    return {**merged, **_parsed(merged)}


def _parsed(item):
    return {True: lambda: {}, False: lambda: _from_text(item.get("original_text"))}[item.get("value_mm") is not None]()


def _from_text(text):
    found = _NUM.search(str(text or ""))
    return {True: lambda: {"value_mm": float(found.group(1))}, False: lambda: {}}[found is not None]()


def _active(csts):
    return tuple(item for item in csts if item.get("driving") is not False and item.get("type") in RANK)


def _minimise(ids, ink, active):
    x0 = np.array([coord for pid in ids for coord in ink[pid]], dtype=float)

    def fun(vec):
        pts = {pid: (float(vec[i * 2]), float(vec[i * 2 + 1])) for i, pid in enumerate(ids)}
        chunks = tuple(_residual(pts, cst) for cst in active)
        nonempty = tuple(chunk for chunk in chunks if chunk.size)
        return {True: lambda: np.concatenate(nonempty), False: lambda: np.zeros(1)}[len(nonempty) > 0]()

    result = least_squares(fun, x0, xtol=1e-12, ftol=1e-12, gtol=1e-12)
    solved = {pid: (float(result.x[i * 2]), float(result.x[i * 2 + 1])) for i, pid in enumerate(ids)}
    rms = float(np.sqrt(np.mean(np.square(result.fun))))
    return solved, rms


def _copy_ink(ids, ink, _active):
    return {pid: tuple(ink[pid]) for pid in ids}, 0.0


_RUN = {True: _minimise, False: _copy_ink}


def _residual(pts, cst):
    fn = RESIDUALS[cst["type"]]
    members = tuple(_member(item) for item in (cst.get("members") or ()))
    present = tuple(item for item in members if item in pts)
    return fn(pts, cst, present)


def _member(item):
    return {True: lambda: item["id"], False: lambda: item}[isinstance(item, dict)]()


def _coincident(pts, _cst, present):
    return {True: lambda: np.array([pts[present[0]][0] - pts[present[1]][0], pts[present[0]][1] - pts[present[1]][1]]), False: lambda: np.zeros(0)}[len(present) >= 2]()


def _horizontal(pts, _cst, present):
    return {True: lambda: np.array([pts[present[0]][1] - pts[present[1]][1]]), False: lambda: np.zeros(0)}[len(present) >= 2]()


def _vertical(pts, _cst, present):
    return {True: lambda: np.array([pts[present[0]][0] - pts[present[1]][0]]), False: lambda: np.zeros(0)}[len(present) >= 2]()


def _distance(pts, cst, present):
    value = cst.get("value_mm")
    return {True: lambda: np.array([_len(pts, present[0], present[1]) - float(value)]), False: lambda: np.zeros(0)}[len(present) >= 2 and value is not None]()


def _equal(pts, _cst, present):
    return {True: _equal4, False: {True: _equal3, False: _empty}[len(present) >= 3]}[len(present) >= 4](pts, present)


def _equal4(pts, present):
    return np.array([_len(pts, present[0], present[1]) - _len(pts, present[2], present[3])])


def _equal3(pts, present):
    return np.array([_len(pts, present[0], present[1]) - _len(pts, present[1], present[2])])


def _empty(_pts, _present):
    return np.zeros(0)


def _symmetric(pts, _cst, present):
    return {
        True: lambda: np.array(
            [
                (pts[present[0]][0] + pts[present[1]][0]) / 2.0 - pts[present[2]][0],
                (pts[present[0]][1] + pts[present[1]][1]) / 2.0 - pts[present[2]][1],
            ]
        ),
        False: lambda: np.zeros(0),
    }[len(present) >= 3]()


def _parallel(pts, _cst, present):
    return {True: lambda: np.array([_cross(pts, present)]), False: lambda: np.zeros(0)}[len(present) >= 4]()


def _perpendicular(pts, _cst, present):
    return {True: lambda: np.array([_dot(pts, present)]), False: lambda: np.zeros(0)}[len(present) >= 4]()


def _tangent(_pts, cst, _present):
    return _sized(cst, 1.0)


def _diameter(_pts, cst, _present):
    return _sized(cst, 2.0)


def _radius(_pts, cst, _present):
    return _sized(cst, 1.0)


def _sized(cst, scale):
    value = cst.get("value_mm")
    radius = cst.get("radius_mm")
    return {True: lambda: np.array([scale * float(radius) - float(value)]), False: lambda: np.zeros(0)}[value is not None and radius is not None]()


def _angle(_pts, cst, present):
    value = cst.get("value_deg")
    return {True: lambda: np.array([_ang(_pts, present) - math.radians(float(value))]), False: lambda: np.zeros(0)}[len(present) >= 4 and value is not None]()


def _len(pts, a, b):
    return math.hypot(pts[a][0] - pts[b][0], pts[a][1] - pts[b][1])


def _cross(pts, present):
    dx1 = pts[present[1]][0] - pts[present[0]][0]
    dy1 = pts[present[1]][1] - pts[present[0]][1]
    dx2 = pts[present[3]][0] - pts[present[2]][0]
    dy2 = pts[present[3]][1] - pts[present[2]][1]
    return dx1 * dy2 - dy1 * dx2


def _dot(pts, present):
    dx1 = pts[present[1]][0] - pts[present[0]][0]
    dy1 = pts[present[1]][1] - pts[present[0]][1]
    dx2 = pts[present[3]][0] - pts[present[2]][0]
    dy2 = pts[present[3]][1] - pts[present[2]][1]
    return dx1 * dx2 + dy1 * dy2


def _ang(pts, present):
    dx1 = pts[present[1]][0] - pts[present[0]][0]
    dy1 = pts[present[1]][1] - pts[present[0]][1]
    dx2 = pts[present[3]][0] - pts[present[2]][0]
    dy2 = pts[present[3]][1] - pts[present[2]][1]
    return math.atan2(dx1 * dy2 - dy1 * dx2, dx1 * dx2 + dy1 * dy2)


RESIDUALS = {
    "coincident": _coincident,
    "concentric": _coincident,
    "horizontal": _horizontal,
    "vertical": _vertical,
    "parallel": _parallel,
    "perpendicular": _perpendicular,
    "tangent": _tangent,
    "equal": _equal,
    "symmetric": _symmetric,
    "distance": _distance,
    "dimension": _distance,
    "diameter": _diameter,
    "radius": _radius,
    "angle": _angle,
}

RANK = {
    "coincident": 2,
    "concentric": 2,
    "horizontal": 1,
    "vertical": 1,
    "parallel": 1,
    "perpendicular": 1,
    "tangent": 1,
    "equal": 1,
    "symmetric": 2,
    "distance": 1,
    "dimension": 1,
    "diameter": 1,
    "radius": 1,
    "angle": 1,
}
