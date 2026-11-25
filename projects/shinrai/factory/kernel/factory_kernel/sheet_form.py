"""A formed sheet-metal part of ANY section -- one general builder instead of one per shape.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

WHY. Every formed part used to be an L. The constraint graph built a fixed six-point L, the
vision bend look asked for ONE flange, `bend_build` made one 90° L and dropped every hole, and
the emitters ignored the section altogether and unioned two boxes (``leg_a`` x ``thickness`` and
``thickness`` x ``leg_b``) -- so the bend angle, the radius, a second bend and every cut through a
leg never reached the solid. A sheet that said ``Z曲げ`` was built as an L and a note said so.

WHAT A FORMED PART IS, here. A brake-formed part is a strip of constant thickness folded along
parallel lines: its cross-section is a chain of flat LEGS joined by BENDS, extruded along the
length of the bends. That one description is an L (two legs), a channel / コ / U (three, both bends
the same way), a Z (three, the bends opposite), a hat (five), a joggle, a V, a lip -- any count of
bends at any angle. Nothing in this module knows those names.

THE NUMBERS ARE THE DRAWING'S. A leg length is its OUTSIDE extent: measured to the outer faces of
the neighbouring legs, which is how a sheet-metal drawing dimensions a section (the L of
``t3.2 L曲げ 70 x 66.5`` has a 70 x 66.5 bounding box). A bend is its angle from flat (90 for a
right-angle bend) with a sign for its direction, and an inner radius. The section is built on the
centre line with the bend's virtual sharps held where those outside extents put them, so adding a
radius rounds the corner without moving any dimension the sheet printed.

THE FRAME is the one the rest of the kernel already uses for formed parts: the section lies in XY,
wall thickness is in the polygon, and the extrude depth along Z is the part's LENGTH. A cut through
a leg is an `ir.SideCut` (axis-aligned legs use the existing ``xz`` / ``yz`` planes; an inclined
leg uses ``leg``). The flat pattern is developed from the same section with a K-factor, so the
3-D solid and the DXF blank cannot disagree.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

#: The largest single bend this builder forms. Past it the mitre of a sharp corner runs away and
#: the part is a hem, which is a different operation with its own allowance.
MAX_TURN_DEG = 150.0
#: Tessellation step for a bend radius in the polygon (the STEP keeps true arcs).
ARC_STEP_DEG = 15.0
#: Default K-factor for the flat pattern (air bending, mild steel; JIS practice 0.3-0.5).
DEFAULT_K_FACTOR = 0.33
#: A flange shorter than this many sheet thicknesses cannot be formed (the die needs a land).
MIN_FLANGE_OVER_T = 2.0
#: Rounding of every coordinate this module produces, so 90° geometry comes out exact.
_ROUND = 6


# ---- small exact geometry ------------------------------------------------------------------------

def _cs(deg: float) -> tuple[float, float]:
    """cos/sin of ``deg``, exact on multiples of 90 so right-angle sections carry no float dust."""
    q = deg / 90.0
    if abs(q - round(q)) < 1e-12:
        return [(1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0)][int(round(q)) % 4]
    r = math.radians(deg)
    return math.cos(r), math.sin(r)


def _tan_half(deg: float) -> float:
    a = abs(deg)
    if abs(a - 90.0) < 1e-12:
        return 1.0
    return math.tan(math.radians(a) / 2.0)


def _r(v: float) -> float:
    out = round(float(v), _ROUND)
    return 0.0 if out == 0 else out


def _pt(x: float, y: float) -> tuple[float, float]:
    return (_r(x), _r(y))


def _add(p, q, s: float = 1.0):
    return (p[0] + s * q[0], p[1] + s * q[1])


def _left(d):
    return (-d[1], d[0])


def _dot(p, q) -> float:
    return p[0] * q[0] + p[1] * q[1]


# ---- the section ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Section:
    """A folded strip's cross-section.

    ``legs[i]`` is leg i's outside extent; ``turns[j]`` the signed bend between leg j and j+1 in
    degrees from flat (+ turns left / counter-clockwise as the chain is walked, - right);
    ``radii[j]`` that bend's INNER radius (0 = a sharp corner); ``start_deg`` the heading of leg 0.
    """

    legs: tuple[float, ...]
    turns: tuple[float, ...]
    thickness: float
    radii: tuple[float, ...]
    start_deg: float = 0.0


@dataclass(frozen=True)
class LegFrame:
    """Where a leg sits in the section, for placing a cut through it.

    ``origin`` is on the leg's RIGHT face (the face to the right of the walking direction) at the
    start of its outside extent; ``direction`` runs along the leg; ``normal`` points from the right
    face through the thickness to the left face. A point ``a`` mm along the leg is
    ``origin + a * direction``. ``flat_start`` / ``flat_end`` bound the part of the leg that is
    flat on BOTH faces -- a hole outside that band would cut a bend.
    """

    index: int
    origin: tuple[float, float]
    direction: tuple[float, float]
    normal: tuple[float, float]
    length: float
    flat_start: float
    flat_end: float


def make_section(
    legs: Sequence[float],
    turns: Sequence[float],
    thickness: float,
    radius: float | Sequence[float] | None = None,
    start_deg: float = 0.0,
) -> Section | None:
    """A validated `Section`, or ``None`` when the numbers cannot be one strip folded that way.

    ``radius`` is one inner radius for every bend, a list (one per bend), or ``None`` for the
    sheet's own thickness -- the radius a press brake leaves when the drawing does not state one.
    """
    try:
        t = float(thickness)
        ls = tuple(float(v) for v in legs)
        ts = tuple(float(v) for v in turns)
        start = float(start_deg)
    except (TypeError, ValueError):
        return None
    if not ls or len(ts) != len(ls) - 1 or not (t > 0) or not math.isfinite(t):
        return None
    if any(not (v > 0) or not math.isfinite(v) for v in ls):
        return None
    if any(not (0.0 < abs(v) <= MAX_TURN_DEG) for v in ts):
        return None
    if radius is None:
        rs = tuple(t for _ in ts)
    elif isinstance(radius, (int, float)):
        rs = tuple(float(radius) for _ in ts)
    else:
        try:
            rs = tuple(float(v) for v in radius)
        except (TypeError, ValueError):
            return None
        if len(rs) != len(ts):
            return None
    if any(not (v >= 0) or not math.isfinite(v) for v in rs):
        return None
    sec = Section(legs=ls, turns=ts, thickness=t, radii=rs, start_deg=start)
    if any(s < -1e-9 for s in _straights(sec)) or any(s < -1e-9 for s in _straights(sec, developing=True)):
        return None                       # a leg too short for the bends at its ends
    if any(v < t for v in ls):
        return None                       # a "leg" thinner than the sheet is not a leg
    return sec


def _ext(sec: Section, j: int) -> float:
    """How far the outside extent reaches past bend j's centre-line virtual sharp."""
    return sec.thickness / 2.0 * _tan_half(sec.turns[j])


def _setback(sec: Section, j: int, *, developing: bool = False) -> float:
    """Tangent setback of bend j's centre-line arc from its virtual sharp.

    The SOLID draws a zero radius as a sharp mitre, so its setback is 0. The BLANK is bent round a
    die whatever the model draws, so developing always uses ``(r + t/2) * tan(angle/2)``.
    """
    r = sec.radii[j]
    if r <= 0 and not developing:
        return 0.0
    return (max(r, 0.0) + sec.thickness / 2.0) * _tan_half(sec.turns[j])


def _centre_lengths(sec: Section) -> list[float]:
    """Each leg's centre-line length between virtual sharps (free ends count from the end)."""
    n = len(sec.legs)
    out = []
    for i, length in enumerate(sec.legs):
        cut = (_ext(sec, i - 1) if i > 0 else 0.0) + (_ext(sec, i) if i < n - 1 else 0.0)
        out.append(length - cut)
    return out


def _straights(sec: Section, *, developing: bool = False) -> list[float]:
    """Each leg's straight (flat) centre-line length once the bend arcs are taken out."""
    n = len(sec.legs)
    out = []
    for i, cl in enumerate(_centre_lengths(sec)):
        cut = (_setback(sec, i - 1, developing=developing) if i > 0 else 0.0) + (
            _setback(sec, i, developing=developing) if i < n - 1 else 0.0)
        out.append(cl - cut)
    return out


def _walk(sec: Section) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Centre-line virtual sharps (start, every bend, end) and each leg's direction."""
    heading = sec.start_deg
    dirs = []
    for i in range(len(sec.legs)):
        dirs.append(_cs(heading))
        if i < len(sec.turns):
            heading += sec.turns[i]
    pts = [(0.0, 0.0)]
    for d, cl in zip(dirs, _centre_lengths(sec)):
        pts.append(_add(pts[-1], d, cl))
    return pts, dirs


def _side(sec: Section, s: int) -> list[tuple]:
    """One face of the strip as ``("pt", p)`` and ``("arc", centre, radius, a0, a1)`` items.

    ``s`` = +1 is the left face, -1 the right. A sharp bend is a mitre; a radiused bend is an arc
    about the bend's centre (the inner face at ``r``, the outer at ``r + t``).
    """
    t2 = sec.thickness / 2.0
    pts, dirs = _walk(sec)
    items: list[tuple] = [("pt", _add(pts[0], _left(dirs[0]), s * t2))]
    for j, turn in enumerate(sec.turns):
        d0, d1 = dirs[j], dirs[j + 1]
        vs = pts[j + 1]
        n0, n1 = _left(d0), _left(d1)
        r = sec.radii[j]
        if r <= 0:
            k = t2 / (1.0 + _dot(n0, n1))
            items.append(("pt", (vs[0] + s * k * (n0[0] + n1[0]), vs[1] + s * k * (n0[1] + n1[1]))))
            continue
        sgn = 1.0 if turn > 0 else -1.0
        rc = r + t2
        tan_pt = _add(vs, d0, -_setback(sec, j))
        centre = _add(tan_pt, n0, sgn * rc)
        a0 = math.degrees(math.atan2(tan_pt[1] - centre[1], tan_pt[0] - centre[0]))
        rad = rc - s * sgn * t2
        items.append(("arc", centre, rad, a0, a0 + turn))
    end = pts[-1]
    items.append(("pt", _add(end, _left(dirs[-1]), s * t2)))
    return items


def _arc_points(centre, rad: float, a0: float, a1: float, step: float = ARC_STEP_DEG) -> list:
    n = max(1, int(math.ceil(abs(a1 - a0) / step - 1e-9)))
    out = []
    for k in range(n + 1):
        c, s = _cs(a0 + (a1 - a0) * k / n)
        out.append((centre[0] + rad * c, centre[1] + rad * s))
    return out


def _expand(items: list[tuple]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for it in items:
        pts = [it[1]] if it[0] == "pt" else _arc_points(it[1], it[2], it[3], it[4])
        for p in pts:
            p = _pt(*p)
            if not out or abs(out[-1][0] - p[0]) > 1e-9 or abs(out[-1][1] - p[1]) > 1e-9:
                out.append(p)
    return out


def _raw_outline(sec: Section) -> list[tuple[float, float]]:
    right = _expand(_side(sec, -1))
    left = _expand(_side(sec, +1))
    out = right + list(reversed(left))
    if len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


def _offset(sec: Section) -> tuple[float, float]:
    """The translation that puts the section's bounding box at the origin."""
    pts = _raw_outline(sec)
    return (-min(p[0] for p in pts), -min(p[1] for p in pts))


def outline(sec: Section, at: tuple[float, float] | None = None) -> list[list[float]]:
    """The section as a closed polygon (counter-clockwise), bounding box at ``at`` (default origin)."""
    ox, oy = _offset(sec)
    if at is not None:
        ox, oy = ox + at[0], oy + at[1]
    return [[_r(x + ox), _r(y + oy)] for x, y in _raw_outline(sec)]


def outline_path(sec: Section, at: tuple[float, float] | None = None) -> list[tuple]:
    """The same boundary with TRUE arcs: ``("line", p, q)`` / ``("arc", p, mid, q)`` segments.

    For the STEP lane, which can carry a cylindrical bend face; the polygon is its tessellation.
    """
    ox, oy = _offset(sec)
    if at is not None:
        ox, oy = ox + at[0], oy + at[1]

    def mv(p):
        return (_r(p[0] + ox), _r(p[1] + oy))

    def seq(items, reverse: bool):
        out: list[tuple] = []          # ("pt", p) | ("arc", p0, mid, p1), in walking order
        for it in items:
            if it[0] == "pt":
                out.append(("pt", mv(it[1])))
            else:
                _, c, rad, a0, a1 = it
                if rad <= 1e-9:
                    out.append(("pt", mv(c)))
                    continue
                p0 = (c[0] + rad * _cs(a0)[0], c[1] + rad * _cs(a0)[1])
                pm = (c[0] + rad * _cs((a0 + a1) / 2)[0], c[1] + rad * _cs((a0 + a1) / 2)[1])
                p1 = (c[0] + rad * _cs(a1)[0], c[1] + rad * _cs(a1)[1])
                out.append(("arc", mv(p0), mv(pm), mv(p1)))
        if reverse:
            out = [(o[0], o[1]) if o[0] == "pt" else ("arc", o[3], o[2], o[1]) for o in reversed(out)]
        return out

    chain = seq(_side(sec, -1), False) + seq(_side(sec, +1), True)
    segs: list[tuple] = []
    cur = None
    first = None
    for item in chain:
        start = item[1]
        if cur is not None and (abs(cur[0] - start[0]) > 1e-9 or abs(cur[1] - start[1]) > 1e-9):
            segs.append(("line", cur, start))
        if first is None:
            first = start
        if item[0] == "arc":
            segs.append(("arc", item[1], item[2], item[3]))
            cur = item[3]
        else:
            cur = start
    if cur is not None and first is not None and (abs(cur[0] - first[0]) > 1e-9 or abs(cur[1] - first[1]) > 1e-9):
        segs.append(("line", cur, first))
    return segs


def leg_frames(sec: Section, at: tuple[float, float] | None = None) -> list[LegFrame]:
    """Every leg's frame, in the same coordinates as `outline` (``at`` included)."""
    ox, oy = _offset(sec)
    if at is not None:
        ox, oy = ox + at[0], oy + at[1]
    pts, dirs = _walk(sec)
    n = len(sec.legs)
    t2 = sec.thickness / 2.0
    out = []
    for i, d in enumerate(dirs):
        ext0 = _ext(sec, i - 1) if i > 0 else 0.0
        ext1 = _ext(sec, i) if i < n - 1 else 0.0
        sb0 = _setback(sec, i - 1) if i > 0 else 0.0
        sb1 = _setback(sec, i) if i < n - 1 else 0.0
        start = _add(pts[i], d, -ext0)
        origin = _add(start, _left(d), -t2)
        length = sec.legs[i]
        # The flat band, where BOTH faces are flat. A radiused bend's arcs end at the setback on
        # both faces; a sharp mitre leaves the inner face bent until the inner mitre point, which
        # sits one more `ext` along the leg than the virtual sharp.
        flat_start = ext0 + sb0 + (ext0 if i > 0 and sec.radii[i - 1] <= 0 else 0.0)
        flat_end = length - (ext1 + sb1 + (ext1 if i < n - 1 and sec.radii[i] <= 0 else 0.0))
        out.append(LegFrame(
            index=i,
            origin=(_r(origin[0] + ox), _r(origin[1] + oy)),
            direction=(_r(d[0]), _r(d[1])),
            normal=(_r(_left(d)[0]), _r(_left(d)[1])),
            length=length,
            flat_start=_r(flat_start),
            flat_end=_r(flat_end),
        ))
    return out


# ---- the flat pattern ----------------------------------------------------------------------------

def bend_allowance(sec: Section, j: int, k_factor: float = DEFAULT_K_FACTOR) -> float:
    return math.radians(abs(sec.turns[j])) * (sec.radii[j] + k_factor * sec.thickness)


def developed(sec: Section, k_factor: float = DEFAULT_K_FACTOR) -> dict[str, Any]:
    """The blank this section is folded from: its width, and each bend line's position on it.

    The width is every leg's flat centre line plus each bend's allowance (arc length of the
    neutral axis at ``r + k*t``). A sharp bend in the solid still bends round a die in the shop,
    so a zero radius is developed at the K-factor alone -- the same formula, not a special case.
    """
    # Outside length minus the outside setback, per bent end, plus the allowance: the standard
    # bend-deduction development, which for 90° is `L1 + L2 - 2(r + t) + BA`.
    straights = _straights(sec, developing=True)
    starts, cursor = [], 0.0
    lines = []
    for i, s in enumerate(straights):
        starts.append(cursor)
        cursor += s
        if i < len(sec.turns):
            ba = bend_allowance(sec, i, k_factor)
            lines.append({"at": _r(cursor + ba / 2.0), "angle_deg": sec.turns[i],
                          "radius": sec.radii[i], "allowance": _r(ba)})
            cursor += ba
    return {"width": _r(cursor), "leg_starts": [_r(v) for v in starts], "bend_lines": lines,
            "k_factor": k_factor}


def flat_position(sec: Section, leg: int, a: float, k_factor: float = DEFAULT_K_FACTOR) -> float:
    """Where a point ``a`` mm along leg ``leg`` (outside-extent coordinates) lands on the blank."""
    dev = developed(sec, k_factor)
    # The leg's developed straight starts `ext + setback` past its outside-extent start.
    a0 = (_ext(sec, leg - 1) + _setback(sec, leg - 1, developing=True)) if leg > 0 else 0.0
    return _r(dev["leg_starts"][leg] + (a - a0))


# ---- cuts through a leg --------------------------------------------------------------------------

def leg_cut(
    frame: LegFrame, thickness: float, *, a: float, z: float, diameter: float | None = None,
    size: tuple[float, float] | None = None, cut_id: str | None = None, source: str | None = None,
) -> dict[str, Any]:
    """An `ir.SideCut` document through ``frame``'s leg, ``a`` mm along it and ``z`` along the part.

    A hole when ``diameter`` is given, a rectangular window when ``size`` (along the leg, along the
    part) is. An axis-aligned leg uses the ``xz`` / ``yz`` planes every emitter already draws; an
    inclined one uses ``leg``, which carries its own origin and direction.
    """
    p = _add(frame.origin, frame.direction, a)
    d, nrm = frame.direction, frame.normal
    out: dict[str, Any]
    if abs(d[1]) < 1e-12:                 # the leg runs along x: cut through its y thickness
        face_y = (p[1], p[1] + nrm[1] * thickness)
        out = {"plane": "xz", "offset": _r(min(face_y)), "center": [_r(p[0]), _r(z)]}
    elif abs(d[0]) < 1e-12:               # along y: through its x thickness
        face_x = (p[0], p[0] + nrm[0] * thickness)
        out = {"plane": "yz", "offset": _r(min(face_x)), "center": [_r(p[1]), _r(z)]}
    else:
        out = {"plane": "leg", "offset": 0.0, "center": [_r(a), _r(z)],
               "origin": [frame.origin[0], frame.origin[1]], "direction": [d[0], d[1]]}
    out["depth"] = thickness
    if diameter is not None:
        out["kind"] = "hole"
        out["diameter"] = float(diameter)
    else:
        out["kind"] = "rect"
        out["size"] = [float(size[0]), float(size[1])] if size else None
    if cut_id:
        out["id"] = cut_id
    if source:
        out["source"] = source
    return out


def locate_cut(frames: Iterable[LegFrame], thickness: float, cut: dict[str, Any]) -> tuple[int, float, float] | None:
    """Which leg a side cut goes through, and where on it: ``(leg, a, z)`` -- or ``None``."""
    plane = str(cut.get("plane") or "")
    try:
        u, z = float(cut["center"][0]), float(cut["center"][1])
        off = float(cut.get("offset") or 0.0)
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    for f in frames:
        d = f.direction
        if plane == "leg":
            o, dd = cut.get("origin") or [], cut.get("direction") or []
            if len(o) == 2 and len(dd) == 2 and abs(float(o[0]) - f.origin[0]) < 1e-6 \
                    and abs(float(o[1]) - f.origin[1]) < 1e-6 and abs(float(dd[0]) - d[0]) < 1e-6 \
                    and abs(float(dd[1]) - d[1]) < 1e-6:
                return f.index, u, z
            continue
        if plane == "xz" and abs(d[1]) < 1e-12:
            faces = sorted((f.origin[1], f.origin[1] + f.normal[1] * thickness))
            if abs(faces[0] - off) < 1e-6:
                a = (u - f.origin[0]) * d[0]
                if -1e-6 <= a <= f.length + 1e-6:
                    return f.index, a, z
        if plane == "yz" and abs(d[0]) < 1e-12:
            faces = sorted((f.origin[0], f.origin[0] + f.normal[0] * thickness))
            if abs(faces[0] - off) < 1e-6:
                a = (u - f.origin[1]) * d[1]
                if -1e-6 <= a <= f.length + 1e-6:
                    return f.index, a, z
    return None


# ---- the IR --------------------------------------------------------------------------------------

def section_from_op(op: Any) -> Section | None:
    """The `Section` a ``sheet_bend`` op describes (dict or model), or ``None``.

    A general op carries ``legs`` / ``turns_deg`` / ``start_deg``. An older op carries only an L's
    ``leg_a`` (the web, along x) and ``leg_b`` (the flange, up from x = 0) -- the six-point L every
    builder used to make -- and is read as that two-leg chain.
    """
    get = op.get if isinstance(op, dict) else (lambda k, default=None: getattr(op, k, default))
    t = get("thickness")
    if not t:
        return None
    radius = get("radii") or get("radius")
    legs, turns = get("legs"), get("turns_deg")
    if legs and turns is not None:
        return make_section(legs, turns, t, radius, get("start_deg") or 0.0)
    a, b = get("leg_a"), get("leg_b")
    angle = float(get("angle_deg") or 90.0)
    if a and b:
        return make_section([b, a], [angle], t, radius, -angle)
    return None


def formed_ir(
    sec: Section,
    length: float,
    *,
    section_id: str = "l_profile",
    side_cuts: Sequence[dict[str, Any]] = (),
    base: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    dimension_sources: dict[str, str] | None = None,
) -> dict[str, Any]:
    """The SketchIR document of ``sec`` extruded ``length`` mm, with ``side_cuts`` through its legs.

    ``base`` is an IR the result inherits from (units, metadata, clarify); its geometry is
    replaced. The ``sheet_bend`` op carries the whole forming record (legs, turns, radii, start) so
    the flat pattern and the STEP's true arcs can be rebuilt from it; an L also carries the older
    ``leg_a`` / ``leg_b`` so every reader of the two-leg record keeps working.
    """
    srcs = dimension_sources or {}
    out = copy.deepcopy(base) if base else {"units": "mm", "view": "front"}
    out["entities"] = [{"kind": "polygon", "id": section_id, "points": outline(sec)}]
    names = ["leg_a", "leg_b"] + [f"leg_{chr(ord('c') + i)}" for i in range(max(0, len(sec.legs) - 2))]
    order = _dimension_order(sec)
    dims = []
    for name, i in zip(names, order):
        dims.append({"type": "linear", "id": name, "value": sec.legs[i], "target": section_id})
    dims.append({"type": "linear", "id": "thickness", "value": sec.thickness, "target": f"{section_id}.t"})
    dims.append({"type": "linear", "id": "width", "value": float(length), "target": f"{section_id}.extrude"})
    for dim in dims:
        if dim["id"] in srcs:
            dim["source"] = srcs[dim["id"]]
    out["dimensions"] = dims
    out["features"] = []
    out["side_cuts"] = [dict(c) for c in side_cuts]
    first = sec.turns[0] if sec.turns else 90.0
    op: dict[str, Any] = {
        "kind": "sheet_bend", "profile": section_id, "angle_deg": abs(first),
        "radius": max(sec.radii) if sec.radii and max(sec.radii) > 0 else sec.thickness,
        "axis": "edge_0", "thickness": sec.thickness, "length": float(length),
        "legs": list(sec.legs), "turns_deg": list(sec.turns), "start_deg": sec.start_deg,
        "radii": list(sec.radii),
    }
    if len(sec.legs) == 2:
        web, flange = sec.legs[order[0]], sec.legs[order[1]]
        op["leg_a"], op["leg_b"] = web, flange
    out["ops"] = [
        {"kind": "extrude", "profile": section_id, "height": float(length), "op": "add"},
        op,
    ]
    meta = dict(out.get("metadata") or {})
    meta.update(metadata or {})
    meta.update({
        "formed_solid": True,
        "sheet_thickness": sec.thickness,
        "extrude_is_bracket_width": True,
        "formed_section": describe(sec),
    })
    out["metadata"] = meta
    return out


def _dimension_order(sec: Section) -> list[int]:
    """Leg indices in the order their dimensions are named: the longest (the web) first."""
    return sorted(range(len(sec.legs)), key=lambda i: (-sec.legs[i], i))


def describe(sec: Section) -> dict[str, Any]:
    """A plain record of the section, for the operator's notes and the trace."""
    return {
        "legs": list(sec.legs),
        "bends": [{"angle_deg": abs(a), "direction": "left" if a > 0 else "right", "inner_radius": r}
                  for a, r in zip(sec.turns, sec.radii)],
        "thickness": sec.thickness,
        "bend_count": len(sec.turns),
    }


def normalize_formed(ir: Any) -> Any:
    """``ir`` with every ``sheet_bend`` given a section to extrude -- what the emitters build.

    A bend op whose profile is not a section (an older record on the flat rectangle, carrying only
    ``leg_a`` / ``leg_b``) gets the section its own numbers describe, and the extrude of that
    profile becomes the extrude of the section along the op's length. A bend op whose section has
    no extrude gets one. Everything else is returned untouched (same object when nothing changes).
    """
    from factory_kernel.ir import SketchIR

    bends = [op for op in ir.ops if op.kind == "sheet_bend"]
    if not bends:
        return ir
    ents = {e.id: e for e in ir.entities}
    data = None
    for op in bends:
        ent = ents.get(op.profile)
        is_section = ent is not None and ent.kind in ("polygon", "path")
        has_extrude = any(o.kind == "extrude" and o.profile == op.profile for o in ir.ops)
        if is_section and has_extrude:
            continue
        if data is None:
            data = ir.model_dump(mode="json")
        length = float(op.length or 0) or None
        if is_section:
            if length is None:
                continue
            data["ops"].insert(0, {"kind": "extrude", "profile": op.profile, "height": length, "op": "add"})
            continue
        sec = section_from_op(op)
        if sec is None or length is None:
            continue
        new_id = f"{op.profile}_section"
        data["entities"].append({"kind": "polygon", "id": new_id, "points": outline(sec)})
        for o in data["ops"]:
            if o.get("profile") != op.profile:
                continue
            if o.get("kind") == "extrude":
                o["profile"], o["height"] = new_id, length
            elif o.get("kind") == "sheet_bend":
                o["profile"] = new_id
        if not any(o.get("kind") == "extrude" and o.get("profile") == new_id for o in data["ops"]):
            data["ops"].insert(0, {"kind": "extrude", "profile": new_id, "height": length, "op": "add"})
        # the flat rectangle stays an entity (views may name it) but is no longer built
    if data is None:
        return ir
    return SketchIR.model_validate(data)


def aligned_section(op: Any, polygon_points: Sequence[Sequence[float]]) -> tuple[Section, tuple[float, float]] | None:
    """The op's `Section` and where its bounding box sits, when it IS ``polygon_points``.

    A joined document moves each part along x; the op's numbers do not move. This answers where,
    and refuses (``None``) when the polygon is not the section the op describes -- so nothing
    built from the op's numbers can land on a profile the operator has since edited.
    """
    sec = section_from_op(op)
    if sec is None or not polygon_points:
        return None
    try:
        px = [float(p[0]) for p in polygon_points]
        py = [float(p[1]) for p in polygon_points]
    except (TypeError, ValueError, IndexError):
        return None
    at = (min(px), min(py))
    mine = outline(sec, at)
    if len(mine) != len(polygon_points):
        return None
    for (x0, y0), p in zip(mine, polygon_points):
        if abs(x0 - float(p[0])) > 1e-4 or abs(y0 - float(p[1])) > 1e-4:
            return None
    return sec, at
