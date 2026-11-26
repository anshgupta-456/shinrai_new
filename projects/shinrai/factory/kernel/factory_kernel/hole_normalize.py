"""Normalize hole centers into plate-local coordinates for SketchIR.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import re
from typing import Any

from factory_kernel.dimension_chain import CHAIN_SUM_TOL_MM

#: `ℓ=2582` / `長さ=2582` / `l=2582`. `L曲げ` is not a length.
_STATED_LENGTH = re.compile(
    r"(?:ℓ|長さ)\s*[=＝:：]?\s*(\d+(?:\.\d+)?)"
    r"|(?<![A-Za-z])l\s*[=＝]\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)

_PLACEHOLDER_POSITIONS = frozenset({"midline_default", "vlm_proposed", ""})


def _primary_rect(entities: list[dict[str, Any]]) -> dict[str, Any] | None:
    for e in entities:
        if isinstance(e, dict) and e.get("kind") == "rect":
            return e
    return None


def _primary_disk(entities: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Largest circle entity — flange / disk outline when no rect plate exists."""
    disks = [
        e
        for e in entities
        if isinstance(e, dict) and e.get("kind") == "circle" and float(e.get("diameter") or 0) > 0
    ]
    if not disks:
        return None
    return max(disks, key=lambda e: float(e.get("diameter") or 0))


def hole_inside_plate(hole: dict[str, Any], rect: dict[str, Any], *, margin: float = 0.0) -> bool:
    center = hole.get("center") or [0.0, 0.0]
    if len(center) < 2:
        return False
    hx, hy = float(center[0]), float(center[1])
    dia = float(hole.get("diameter") or 0)
    r = max(dia / 2.0, margin)
    corner = rect.get("corner") or [0.0, 0.0]
    x0, y0 = float(corner[0]), float(corner[1])
    w, h = float(rect.get("width") or 0), float(rect.get("height") or 0)
    if w <= 0 or h <= 0:
        return False
    return x0 + r <= hx <= x0 + w - r and y0 + r <= hy <= y0 + h - r


def promote_inner_circles_to_holes(
    ir: dict[str, Any], *, position_source: str = "read"
) -> tuple[dict[str, Any], list[str]]:
    """A circle drawn inside the part, that nothing extrudes, is a BORE.

    MEASURED 2026-09-12 on an a flange uploaded from the UI. Its Ø12 centre hole
    reached the IR as a CircleEntity -- a second profile beside the outline -- and the
    extrude op names only the outline. The emitters build geometry for a circle solely
    when it IS the extrude profile, so the SCAD declared `diameter_circle_center = 12`
    and then cut nothing: the operator saw eight tapped holes and a flat patch where the
    bore should be. A circle can only mean one of three things on a part drawing -- the
    outline, a separate body, or a hole through this one -- and the first two are
    excluded here by construction.

    Excluded by construction:
      * the extrude/revolve profile itself, and anything an op names;
      * a circle not wholly inside the profile, which is a separate body, not a feature
        of this one;
      * anything on a model with no single extruded profile to be inside of.

    The promotion is recorded, and the diameter and centre are carried across untouched:
    this changes what the IR SAYS the circle is, never what it measures.

    ``position_source`` is what the caller knows about where the circle's centre came
    from. The VLM routes pass ``vlm_proposed``: a circle the model drew is placed where
    the model put it, and stamping every one ``read`` made a model guess
    indistinguishable from a printed coordinate (audit 2026-09-24, B1). Two circles stay
    ``read`` whatever the caller says: one CONCENTRIC with the outline -- a centre bore,
    located by the outline itself -- and one merge built from an OCR callout (``ocr_*``).
    """
    entities = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
    ops = [o for o in (ir.get("ops") or []) if isinstance(o, dict)]
    circles = [e for e in entities if e.get("kind") == "circle"]
    if not circles or not ops:
        return ir, []
    named = {str(o.get("profile") or "") for o in ops}
    profile_id = next(
        (str(o.get("profile") or "") for o in ops
         if str(o.get("kind") or "") == "extrude" and float(o.get("height") or 0) > 0),
        "",
    )
    if not profile_id:
        return ir, []
    outline = next((e for e in entities if str(e.get("id") or "") == profile_id), None)
    if outline is None:
        return ir, []
    bounds = _entity_bounds(outline)
    if bounds is None:
        return ir, []
    x0, y0, x1, y1 = bounds
    promoted: list[str] = []
    features = list(ir.get("features") or [])
    keep: list[dict[str, Any]] = []
    for e in entities:
        eid = str(e.get("id") or "")
        if e.get("kind") != "circle" or eid in named:
            keep.append(e)
            continue
        try:
            d = float(e.get("diameter") or 0.0)
            cx, cy = (float(v) for v in (e.get("center") or [None, None]))
        except (TypeError, ValueError):
            keep.append(e)
            continue
        r = d / 2.0
        if d <= 0 or not (x0 <= cx - r and cx + r <= x1 and y0 <= cy - r and cy + r <= y1):
            keep.append(e)             # not wholly inside: a separate body, left alone
            continue
        ocx, ocy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        concentric = (abs(cx - ocx) <= 0.005 * max(x1 - x0, 1.0)
                      and abs(cy - ocy) <= 0.005 * max(y1 - y0, 1.0))
        source = "read" if (concentric or eid.startswith("ocr_")) else position_source
        features.append({
            "kind": "hole", "id": eid, "center": [cx, cy], "diameter": d,
            "position_source": source,
        })
        promoted.append(eid)
    if not promoted:
        return ir, []
    out = dict(ir)
    out["entities"] = keep
    out["features"] = features
    meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    meta["circles_promoted_to_holes"] = promoted
    out["metadata"] = meta
    return out, promoted


#: Semantic feature types a reader uses for a round feature that STANDS PROUD of the part.
_RAISED_ROUND_TYPES: frozenset[str] = frozenset({"boss"})


def _positive(value: Any) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def feature_round_diameter(feature: dict[str, Any]) -> float | None:
    """The diameter a round feature states, wherever the reader put it: on the feature
    (``diameter`` / ``radius``) or in its ``params``, as a semantic feature carries it."""
    params = feature.get("params") if isinstance(feature.get("params"), dict) else {}
    for source in (feature, params):
        for key in ("diameter", "dia", "cbore_dia", "csk_dia", "thru_dia"):
            d = _positive(source.get(key))
            if d is not None:
                return d
        r = _positive(source.get("radius"))
        if r is not None:
            return 2.0 * r
    return None


def promote_flush_bosses_to_holes(
    ir: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A round "boss" on a sheet body that rises no higher than the sheet is a HOLE.

    A boss is material standing proud of the part. Its height is how far. One that is
    no taller than the sheet it sits in adds nothing a sheet does not already have, so
    that reading contradicts itself. A round feature drawn in a sheet's plan view, with a
    `φ` against it, that is not raised above the sheet, is a hole through it.

    MEASURED 2026-09-25 on 250-260625-969-BIN (manual upload): a a plate, 2.3 mm
    SS, drawn with a central `φ34.50` whose double circle and side view show the 3/4
    socket that passes through it (crossed out, not supplied). The vision model returned
    it as `feature_type: boss`, `params: {diameter: 34.5, height: 2.3}`: the sheet's own
    gauge. Nothing builds a semantic boss (`REALIZED_FEATURE_TYPES`), the CV pass then
    replaced it with two "φ6" rings found inside its circle, and the part shipped with
    four φ6 holes and no bore. Earlier reads of the same sheet called the bore a hole
    once and left it out once: the model is not a stable witness for what it is.

    Narrow on purpose: only `boss`, only a round one with a stated size, only wholly
    inside a body the model extrudes, and only when its height is missing or no more than
    that body's thickness. A boss that really stands proud keeps its reading. The size and
    centre are carried across untouched, and every promotion is recorded
    (`metadata.bosses_read_as_holes`) for the operator note.
    """
    entities = {str(e.get("id") or ""): e for e in (ir.get("entities") or []) if isinstance(e, dict)}
    bodies: list[tuple[tuple[float, float, float, float], float]] = []
    for op in ir.get("ops") or []:
        if not isinstance(op, dict) or str(op.get("kind") or "") != "extrude":
            continue
        if str(op.get("op") or "add") != "add":
            continue
        height = _positive(op.get("height"))
        outline = entities.get(str(op.get("profile") or ""))
        if height is None or outline is None or outline.get("kind") not in ("rect", "polygon", "path"):
            continue
        bounds = _entity_bounds(outline)
        if bounds is not None:
            bodies.append((bounds, height))
    if not bodies:
        return ir, []
    features = list(ir.get("features") or [])
    promoted: list[dict[str, Any]] = []
    out_features: list[Any] = []
    for f in features:
        if not (isinstance(f, dict) and f.get("kind") == "feature"
                and str(f.get("feature_type") or "").strip().lower() in _RAISED_ROUND_TYPES):
            out_features.append(f)
            continue
        d = feature_round_diameter(f)
        try:
            cx, cy = (float(v) for v in (f.get("center") or [None, None])[:2])
        except (TypeError, ValueError):
            d = None
        if d is None:
            out_features.append(f)
            continue
        r = d / 2.0
        body = next(
            ((b, t) for b, t in bodies
             if b[0] <= cx - r and cx + r <= b[2] and b[1] <= cy - r and cy + r <= b[3]),
            None,
        )
        params = f.get("params") if isinstance(f.get("params"), dict) else {}
        rise = _positive(params.get("height")) or _positive(f.get("height"))
        if body is None or (rise is not None and rise > body[1] * 1.01):
            out_features.append(f)          # outside every body, or genuinely proud of it
            continue
        (x0, y0, x1, y1), thickness = body
        concentric = (abs(cx - (x0 + x1) / 2.0) <= 0.005 * max(x1 - x0, 1.0)
                      and abs(cy - (y0 + y1) / 2.0) <= 0.005 * max(y1 - y0, 1.0))
        fid = str(f.get("id") or f"boss{len(promoted) + 1}")
        out_features.append({
            "kind": "hole", "id": fid, "center": [cx, cy], "diameter": d,
            # A centre bore is located by the outline itself; anywhere else the centre is
            # still wherever the model put it.
            "position_source": "read" if concentric else "vlm_proposed",
        })
        promoted.append({"id": fid, "diameter": d, "center": [cx, cy],
                         "boss_height": rise, "sheet": thickness})
    if not promoted:
        return ir, []
    out = dict(ir)
    out["features"] = out_features
    meta = dict(out.get("metadata") or {}) if isinstance(out.get("metadata"), dict) else {}
    meta["bosses_read_as_holes"] = promoted
    out["metadata"] = meta
    return out, promoted


def _entity_bounds(ent: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """(x0, y0, x1, y1) of a rect, circle, polygon or path entity."""
    kind = ent.get("kind")
    try:
        if kind == "rect":
            cx, cy = (float(v) for v in (ent.get("corner") or [0.0, 0.0]))
            w, h = float(ent.get("width") or 0), float(ent.get("height") or 0)
            return (cx, cy, cx + w, cy + h) if w > 0 and h > 0 else None
        if kind == "circle":
            cx, cy = (float(v) for v in (ent.get("center") or [0.0, 0.0]))
            r = float(ent.get("diameter") or 0) / 2.0
            return (cx - r, cy - r, cx + r, cy + r) if r > 0 else None
        if kind == "polygon":
            pts = [(float(p[0]), float(p[1])) for p in (ent.get("points") or []) if len(p) >= 2]
        elif kind == "path":
            pts = _flatten_path_points(ent)
        else:
            return None
    except (TypeError, ValueError, IndexError):
        return None
    if len(pts) < 3:
        return None
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _flatten_path_points(ent: dict[str, Any]) -> list[tuple[float, float]]:
    from factory_kernel.ir import parse_sketch_ir
    from factory_kernel.paths import path_points

    parsed = parse_sketch_ir({
        "units": "mm", "view": "front", "entities": [ent],
        "features": [], "dimensions": [], "ops": [],
    })
    if not (parsed.ir and parsed.ir.entities):
        return []
    try:
        return path_points(parsed.ir.entities[0], on_impossible="chord")
    except Exception:  # noqa: BLE001
        return []


def _path_points_of(entity: dict[str, Any]) -> list[tuple[float, float]]:
    """Flatten one polygon/path entity. ``[]`` when it is not an outline."""
    if not isinstance(entity, dict):
        return []
    if entity.get("kind") == "polygon":
        return [
            (float(p[0]), float(p[1]))
            for p in (entity.get("points") or [])
            if isinstance(p, (list, tuple)) and len(p) >= 2
        ]
    if entity.get("kind") != "path":
        return []
    from factory_kernel.ir import parse_sketch_ir
    from factory_kernel.paths import path_points

    parsed = parse_sketch_ir({
        "units": "mm", "view": "front", "entities": [entity],
        "features": [], "dimensions": [], "ops": [],
    })
    ent = parsed.ir.entities[0] if parsed.ir and parsed.ir.entities else None
    if ent is None:
        return []
    try:
        return list(path_points(ent, on_impossible="chord"))
    except Exception:  # noqa: BLE001
        return []


def hole_inside_any_outline(hole: dict[str, Any], entities: list[dict[str, Any]]) -> bool:
    """True when the hole sits in some body of this IR, not only the first plate.

    `holes_off_plate_count` used `_primary_rect` — the first rectangle — so a
    second page's holes, placed correctly on that page after `combine_page_irs`
    shifted them, counted as off the first plate. Measured 2026-09-13 on
    Metalman FAX 452-260702: three holes on p3_plate, banner ``3 hole(s) lie
    outside the plate outline``.
    """
    rects = [
        e for e in entities
        if isinstance(e, dict) and e.get("kind") == "rect"
    ]
    for rect in rects:
        if hole_inside_plate(hole, rect):
            return True
    had_path = False
    for entity in entities:
        if not isinstance(entity, dict):
            continue
        if entity.get("kind") not in ("polygon", "path"):
            continue
        pts = _path_points_of(entity)
        if len(pts) < 3:
            continue
        had_path = True
        if hole_inside_path(hole, pts):
            return True
    if rects or had_path:
        return False
    disk = _primary_disk(entities)
    if disk and hole_inside_disk(hole, disk):
        return True
    return False


def _primary_path_points(entities: list[dict[str, Any]]) -> list[tuple[float, float]]:
    """The largest path/polygon outline, flattened. ``[]`` when there is none."""
    best: list[tuple[float, float]] = []
    best_area = 0.0
    for e in entities:
        pts = _path_points_of(e) if isinstance(e, dict) else []
        if len(pts) < 3:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        area = (max(xs) - min(xs)) * (max(ys) - min(ys))
        if area > best_area:
            best, best_area = pts, area
    return best


def _point_in_polygon(x: float, y: float, points: list[tuple[float, float]]) -> bool:
    """Even-odd ray cast, the same rule `reproject` uses for the silhouette."""
    inside = False
    n = len(points)
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            t = (y - y0) / (y1 - y0) if y1 != y0 else 0.0
            if x < x0 + t * (x1 - x0):
                inside = not inside
    return inside


def _dist_to_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    vv = vx * vx + vy * vy
    t = 0.0 if vv <= 0 else max(0.0, min(1.0, (wx * vx + wy * vy) / vv))
    dx, dy = px - (ax + t * vx), py - (ay + t * vy)
    return (dx * dx + dy * dy) ** 0.5


def hole_inside_path(
    hole: dict[str, Any], points: list[tuple[float, float]], *, margin: float = 0.0
) -> bool:
    """True when the whole hole fits inside a flattened path outline.

    A path outline was neither rect nor disk, so `holes_off_plate_count` fell through to
    "every hole is off the plate" -- which is how a rounded-corner blank with eight holes
    correctly inside it reported eight holes outside (2026-09-12). The centre must be in
    the polygon AND no edge may come closer than the hole's own radius, so a hole that
    overlaps a rounded corner is still refused.
    """
    center = hole.get("center") or [0.0, 0.0]
    if len(center) < 2 or len(points) < 3:
        return False
    hx, hy = float(center[0]), float(center[1])
    r = max(float(hole.get("diameter") or 0) / 2.0, margin)
    if not _point_in_polygon(hx, hy, points):
        return False
    n = len(points)
    for i in range(n):
        ax, ay = points[i]
        bx, by = points[(i + 1) % n]
        if _dist_to_segment(hx, hy, ax, ay, bx, by) < r:
            return False
    return True


def hole_inside_disk(hole: dict[str, Any], disk: dict[str, Any], *, margin: float = 0.0) -> bool:
    """True when the hole circle fits inside the primary disk outline."""
    center = hole.get("center") or [0.0, 0.0]
    if len(center) < 2:
        return False
    hx, hy = float(center[0]), float(center[1])
    hole_r = max(float(hole.get("diameter") or 0) / 2.0, margin)
    disk_c = disk.get("center") or [0.0, 0.0]
    if len(disk_c) < 2:
        return False
    cx, cy = float(disk_c[0]), float(disk_c[1])
    disk_r = float(disk.get("diameter") or 0) / 2.0
    if disk_r <= 0:
        return False
    # Allow a tiny epsilon so concentric center holes on the labeled Ø still pass.
    limit = disk_r - hole_r
    if limit < -1e-6:
        return False
    dist_sq = (hx - cx) ** 2 + (hy - cy) ** 2
    return dist_sq <= (max(limit, 0.0) + 1e-6) ** 2


def redistribute_linear_holes(
    holes: list[dict[str, Any]],
    rect: dict[str, Any],
) -> list[dict[str, Any]]:
    """Evenly space holes on the plate midline (deterministic recovery from bad VLM coords)."""
    if not holes:
        return holes
    corner = rect.get("corner") or [0.0, 0.0]
    x0, y0 = float(corner[0]), float(corner[1])
    w, h = float(rect.get("width") or 0), float(rect.get("height") or 0)
    if w <= 0 or h <= 0:
        return holes
    n = len(holes)
    dia = float(holes[0].get("diameter") or 7.0)
    margin = max(dia, min(w, h) * 0.08)
    # ALONG THE LONG AXIS. This always spaced the row across the WIDTH on the
    # horizontal midline, so a tall plate got its holes side by side across its
    # narrow dimension: MEASURED 2026-09-11 on RK01-00-002 (38 x 80, holes drawn down
    # the centreline), the two holes were laid at x = 6 and 32 on y = 40 -- across the
    # 38, not along the 80. The same rule `_holes_from_callouts` uses; a lay-out is a
    # guess either way, and the long axis is the one a row of holes runs along.
    along_x = w >= h
    length, across = (w, h) if along_x else (h, w)
    start = x0 if along_x else y0
    mid = (y0 + h / 2.0) if along_x else (x0 + w / 2.0)
    if n == 1:
        pos = [start + length / 2.0]
    else:
        span = max(length - 2 * margin, dia)
        pos = [start + margin + i * span / (n - 1) for i in range(n)]
    out: list[dict[str, Any]] = []
    for i, hdef in enumerate(holes):
        item = dict(hdef)
        cx, cy = (pos[i], mid) if along_x else (mid, pos[i])
        item["center"] = [round(cx, 3), round(cy, 3)]
        # Not a reading. `HoleFeature.position_source` carries that fact through the IR,
        # the STEP and the FE, so nothing downstream mistakes a placeholder for evidence.
        item["position_source"] = "midline_default"
        out.append(item)
    return out


def reconcile_pitch_bound_as_coordinate(ir: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A `hN.center.x` (or `.y`) that DISAGREES with its hole, and is a pitch instead.

    MEASURED 2026-09-11 on KS-225 (270 x 240, two features 180 apart). The vision lane
    placed both at x = 90 and bound `180 -> h1.center.x`. 180 is not where either sits;
    it is the distance between them, which the sheet dimensions and the model read --
    and then attached to the wrong thing. The verifier reported a hard mismatch on a
    number that was right.

    The reconciliation fires only when ALL of these hold, and every one is a fact about
    this IR, not about a drawing: exactly two holes share the OTHER axis's coordinate; a
    dotted centre dimension on one of them differs from that hole's coordinate; the value
    is smaller than the plate's span along its axis; and the pair placed symmetrically
    about the centreline -- (span - V) / 2 and (span + V) / 2 -- both land inside the
    plate. Then the pair is re-placed there, marked `pitch_centred` (a centred lay-out
    on a read spacing, not a read position), and the dimension is re-typed as a carried
    `dimension` so it no longer asserts a coordinate it never was.
    """
    entities = list(ir.get("entities") or [])
    # Copies, not the caller's objects: this returns a new IR, and a dimension re-typed
    # in place would silently change the input -- and any fixture that shared it.
    features = [dict(f) if isinstance(f, dict) else f for f in (ir.get("features") or [])]
    dims = [dict(d) if isinstance(d, dict) else d for d in (ir.get("dimensions") or [])]
    rect = _primary_rect(entities)
    holes = [f for f in features if isinstance(f, dict) and f.get("kind") == "hole"]
    if not rect or len(holes) != 2 or not dims:
        return ir, []
    corner = rect.get("corner") or [0.0, 0.0]
    try:
        x0, y0 = float(corner[0]), float(corner[1])
        w, h = float(rect.get("width") or 0), float(rect.get("height") or 0)
    except (TypeError, ValueError):
        return ir, []
    if w <= 0 or h <= 0:
        return ir, []

    by_id = {str(hh.get("id")): hh for hh in holes}
    notes: list[dict[str, Any]] = []
    for dim in dims:
        if not isinstance(dim, dict):
            continue
        target = str(dim.get("target") or "")
        if "." not in target:
            continue
        hid, prop = target.split(".", 1)
        if hid not in by_id or prop not in ("center.x", "center.y", "cx", "cy", "x", "y"):
            continue
        axis = 0 if prop in ("center.x", "cx", "x") else 1
        other_axis = 1 - axis
        try:
            value = float(dim.get("value"))
        except (TypeError, ValueError):
            continue
        a, b = holes[0], holes[1]
        try:
            ca, cb = [float(v) for v in a.get("center")], [float(v) for v in b.get("center")]
        except (TypeError, ValueError):
            continue
        # Two shapes the pair can take, and only these two:
        #   a ROW along `axis`  -- same coordinate on the other axis, the pitch runs along
        #                          `axis` between them;
        #   a STACK on `axis`   -- the SAME coordinate on `axis` itself, which a pitch on
        #                          that axis flatly contradicts: two holes 180 apart along
        #                          x cannot both be at x = 90. MEASURED 2026-09-11 on
        #                          KS-225, where the model stacked the pair at x = 90 and
        #                          bound the sheet's 180 to one of them.
        # A diagonal pair is neither, and is left alone.
        row = abs(ca[other_axis] - cb[other_axis]) <= 0.5
        stack = abs(ca[axis] - cb[axis]) <= 0.5
        if not (row or stack):
            continue
        bound = by_id[hid]
        bound_c = float(bound.get("center")[axis])
        if abs(bound_c - value) <= 0.5:
            continue  # the coordinate is what it says; nothing to reconcile
        span = w if axis == 0 else h
        origin = x0 if axis == 0 else y0
        if not (0 < value < span):
            continue
        lo = origin + (span - value) / 2.0
        hi = origin + (span + value) / 2.0
        dia = max(float(a.get("diameter") or 0), float(b.get("diameter") or 0))
        if lo - dia / 2.0 <= origin or hi + dia / 2.0 >= origin + span:
            continue  # would not fit: the number is not this pair's pitch
        # re-place the pair along `axis`; each hole keeps its own other coordinate
        # (shared, for a row; the model's, for a stack -- not made worse, not invented)
        for hole, pos in ((a, lo), (b, hi)):
            c = [float(v) for v in hole.get("center")]
            c[axis] = round(pos, 3)
            hole["center"] = c
            hole["position_source"] = "pitch_centred"
        dim["type"] = "dimension"
        dim["dim_type"] = "pitch"
        dim["target"] = "%s,%s" % (a.get("id"), b.get("id"))
        notes.append(
            {
                "code": "hole_position",
                "message_en": (
                    "A %.3g mm dimension was bound to one hole's position but does not match "
                    "it; it was read as the centre-to-centre pitch and the pair was centred on "
                    "it. Confirm the hole positions." % value
                ),
                "message_ja": (
                    "%.3g mm の寸法が一つの穴の位置として結び付けられていましたが一致しません。"
                    "穴間ピッチとして読み、対を中心に配置しました。穴位置を確認してください。" % value
                ),
            }
        )
        ir = dict(ir)
        ir["features"] = features
        ir["dimensions"] = dims
        meta = dict(ir.get("metadata") or {})
        meta["hole_pitch_reconciled"] = {"value": value, "axis": "x" if axis == 0 else "y",
                                         "from_dimension": str(dim.get("id") or "")}
        ir["metadata"] = meta
        break  # one pair, one pitch
    return ir, notes


#: Attributes of a rectangle that are its geometry, not a number the reader parked on it.
_RECT_OWN_ATTRS = frozenset({
    "w", "h", "t", "width", "height", "thickness", "x", "y", "cx", "cy", "corner", "corner.x", "corner.y",
    "center", "center.x", "center.y", "r", "radius",
})


def _parked_linears(dims: list[Any], rect_id: str) -> list[tuple[dict[str, Any], float]]:
    """Linear values the answer read and parked on the plate under a name that is not its geometry: `<rect>.d1`."""
    out: list[tuple[dict[str, Any], float]] = []
    for d in dims:
        if not isinstance(d, dict) or str(d.get("type") or "linear") != "linear":
            continue
        target = str(d.get("target") or "").strip()
        if not target or "," in target:
            continue
        root, _, attr = target.partition(".")
        if root != rect_id or not attr or attr.lower() in _RECT_OWN_ATTRS:
            continue
        try:
            v = float(d.get("value"))
        except (TypeError, ValueError):
            continue
        if v > 0:
            out.append((d, v))
    return out


def reconcile_grid_pitches(ir: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Four holes the model laid out as a grid, at the two spacings it read and parked elsewhere.

    MEASURED 2026-11-26 on 013-260303-4586-HT (a 150 x 90 plate, `4-5φ` at 90 x 56 around a Ø25.4 bore): the model
    read 90 and 56, wrote them on `plate.d1` / `plate.d2` -- names of nothing -- and placed the four holes 60 x 30
    apart, saying in its own clarify that the positions were estimated. Nothing downstream could tie the two numbers
    to the holes, so the part shipped with its holes where the model guessed.

    Fires only when every one of these is a fact about this answer: one rectangle; exactly one group of four
    equal holes forming an axis-aligned 2 x 2 grid, all placed by the model (not read, not laid out); exactly two
    values parked on the plate under names that are not its geometry, not already the grid's spacing; and exactly one way
    to give them to the two axes -- the only one that fits the plate, or, when both fit, the one that keeps the
    model's own order (wider spacing stays wider). The grid is then centred on the plate at those spacings, marked
    `pitch_centred` (a centred lay-out on read spacings, not read positions), and the two values become its pitches.
    """
    entities = [e for e in ir.get("entities") or [] if isinstance(e, dict)]
    rects = [e for e in entities if str(e.get("kind") or "") == "rect"]
    if len(rects) != 1 or any(str(e.get("kind") or "") in ("polygon", "path") for e in entities):
        return ir, []
    rect = rects[0]
    try:
        x0, y0 = [float(v) for v in (rect.get("corner") or [0.0, 0.0])[:2]]
        w, h = float(rect.get("width") or 0), float(rect.get("height") or 0)
    except (TypeError, ValueError):
        return ir, []
    if w <= 0 or h <= 0:
        return ir, []
    features = [dict(f) if isinstance(f, dict) else f for f in (ir.get("features") or [])]
    holes = [f for f in features if isinstance(f, dict) and f.get("kind") == "hole" and f.get("center")]
    by_dia: dict[float, list[dict[str, Any]]] = {}
    for f in holes:
        try:
            by_dia.setdefault(round(float(f.get("diameter") or 0), 3), []).append(f)
        except (TypeError, ValueError):
            continue
    grids = []
    for dia, group in by_dia.items():
        if len(group) != 4 or dia <= 0:
            continue
        try:
            pts = [(float(f["center"][0]), float(f["center"][1])) for f in group]
        except (TypeError, ValueError, IndexError):
            continue
        xs, ys = sorted({round(x, 3) for x, _ in pts}), sorted({round(y, 3) for _, y in pts})
        if len(xs) == 2 and len(ys) == 2 and {(round(x, 3), round(y, 3)) for x, y in pts} == {
                (x, y) for x in xs for y in ys}:
            grids.append((dia, group, xs, ys))
    if len(grids) != 1:
        return ir, []
    dia, group, xs, ys = grids[0]
    if any(str(f.get("position_source") or "") not in ("", "vlm_proposed") for f in group):
        return ir, []
    px, py = xs[1] - xs[0], ys[1] - ys[0]
    dims = [dict(d) if isinstance(d, dict) else d for d in (ir.get("dimensions") or [])]
    # A parked value may equal a side (HT's 90 is the plate's height AND the holes' spacing across it): `fits`
    # below is what decides which axis it can be a spacing on.
    parked = _parked_linears(dims, str(rect.get("id") or ""))
    if len(parked) != 2 or abs(parked[0][1] - parked[1][1]) <= 0.5:
        return ir, []
    values = sorted(v for _d, v in parked)
    if abs(values[0] - min(px, py)) <= 0.5 and abs(values[1] - max(px, py)) <= 0.5:
        return ir, []                                   # the grid already is the spacing read

    def fits(vx: float, vy: float) -> bool:
        return (w - vx) / 2.0 - dia / 2.0 > 0 and (h - vy) / 2.0 - dia / 2.0 > 0

    options = [(a, b) for a, b in ((values[1], values[0]), (values[0], values[1])) if fits(a, b)]
    if len(options) == 2:
        if abs(px - py) <= 0.5:
            return ir, []                               # a square guess says nothing about which is which
        options = [options[0] if px > py else options[1]]
    if len(options) != 1:
        return ir, []
    vx, vy = options[0]
    cx, cy = x0 + w / 2.0, y0 + h / 2.0
    for f in group:
        fx, fy = float(f["center"][0]), float(f["center"][1])
        f["center"] = [round(cx + (vx / 2.0 if fx > (xs[0] + xs[1]) / 2.0 else -vx / 2.0), 3),
                       round(cy + (vy / 2.0 if fy > (ys[0] + ys[1]) / 2.0 else -vy / 2.0), 3)]
        f["position_source"] = "pitch_centred"
    ordered = sorted(group, key=lambda f: (f["center"][1], f["center"][0]))
    ids = [str(f.get("id") or "") for f in ordered]
    for d, v in parked:
        d["type"], d["dim_type"] = "dimension", "pitch"
        d["target"] = f"{ids[0]},{ids[1]}" if abs(v - vx) <= 0.5 else f"{ids[0]},{ids[2]}"
    out = dict(ir)
    out["features"], out["dimensions"] = features, dims
    meta = dict(out.get("metadata") or {})
    meta["hole_grid_reconciled"] = {"pitch_x": vx, "pitch_y": vy, "was": [round(px, 3), round(py, 3)]}
    out["metadata"] = meta
    return out, [{
        "code": "hole_position",
        "message_en": (f"The four Ø{dia:g} holes were placed {px:g} x {py:g} apart, but the drawing's spacings read "
                       f"{vx:g} x {vy:g}; they were centred on the plate at those. Confirm the hole positions."),
        "message_ja": (f"Ø{dia:g} の穴4個は {px:g} x {py:g} 間隔で配置されていましたが、図面の寸法は {vx:g} x {vy:g} です。"
                       "その間隔で板の中心に配置しました。穴位置を確認してください。"),
    }]


def _hole_target_linears(dims: list[Any], hole_ids: set[str]) -> list[float]:
    values: list[float] = []
    for dim in dims:
        if not isinstance(dim, dict):
            continue
        if str(dim.get("type") or "").strip().lower() != "linear":
            continue
        root = str(dim.get("target") or "").strip().split(".", 1)[0]
        if root not in hole_ids:
            continue
        try:
            value = float(dim.get("value"))
        except (TypeError, ValueError):
            continue
        if value > 0:
            values.append(value)
    return values


def _axis_tagged_values(dims: list[Any], hole_ids: set[str], axis: str) -> list[float]:
    """Linears bound to a hole's ``.x`` or ``.y`` coordinate, in the order the model listed them."""
    wanted = ("x", "center.x", "cx") if axis == "x" else ("y", "center.y", "cy")
    out: list[float] = []
    for dim in dims:
        if not isinstance(dim, dict) or str(dim.get("type") or "").strip().lower() != "linear":
            continue
        root, _, prop = str(dim.get("target") or "").strip().partition(".")
        if root not in hole_ids or prop.strip().lower() not in wanted:
            continue
        try:
            value = float(dim.get("value"))
        except (TypeError, ValueError):
            continue
        if value > 0:
            out.append(value)
    return out


def _tagged_chain_stations(tagged: list[float], extent: float, pool: list[float]) -> list[float]:
    """Stations of an axis chain the model tagged term by term, completed by ONE printed number.

    MEASURED 2026-10-21 on a customer sheet (a plate, rows 16 from the bottom and
    24 apart, 10 to the top). The model tagged `16 -> h1.y` and `24 -> h2.y`; the 10 of the
    top margin was filed under the x chain, whose own margin is also 10. Reading the pool
    UNTAGGED, `10 | 16 | 24` sums to 50 and reads as a chain whose rows sit at 10 and 26 --
    a coincidence of the numbers, not of the drawing. The tags say which numbers are this
    axis's; they sum to 40 of 50, and the missing 10 is a number the sheet really printed,
    which is what makes the completed chain 16 | 24 | 10 a reading rather than a guess.

    Returns the running totals of the tagged terms (the far term is the edge, not a
    station), or ``[]`` when the tags do not make a chain: fewer than two, a sum that
    already meets or passes the extent (the plain chain reader's case), or a missing term
    the sheet never printed.
    """
    if len(tagged) < 2 or extent <= 0:
        return []
    missing = extent - sum(tagged)
    if missing <= 0.5 or not any(abs(missing - v) <= 0.5 for v in pool):
        return []
    out: list[float] = []
    running = 0.0
    for v in tagged:
        running += v
        out.append(round(running, 3))
    return out


def _stations_from_values(values: list[float], extent: float) -> tuple[list[float], int, int]:
    """Interior stations of the first contiguous run that sums to ``extent``.

    Returns ``(stations, start, end)`` so the caller can peel that run off and
    ask the rest for the other axis. Empty stations mean no chain.
    """
    if extent <= 0 or len(values) < 3:
        return [], 0, 0
    n = len(values)
    for i in range(n):
        total = 0.0
        for j in range(i, n):
            total += values[j]
            length = j - i + 1
            if length >= 3 and abs(total - extent) <= CHAIN_SUM_TOL_MM:
                pos = 0.0
                stations: list[float] = []
                for v in values[i:j]:
                    pos += v
                    st = round(pos, 3)
                    if 0 < st < extent:
                        stations.append(st)
                return stations, i, j + 1
            if total > extent + CHAIN_SUM_TOL_MM and length >= 3:
                break
    return [], 0, 0


def _stated_length_mm(ocr_text: str) -> float | None:
    match = _STATED_LENGTH.search(ocr_text or "")
    if match is None:
        return None
    raw = next((g for g in match.groups() if g is not None), None)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _end_margin_pitch_row(values: list[float], span: float) -> list[float] | None:
    """``31, 420, 31`` on span 2582 → seven stations. ``None`` when it does not balance."""
    if span <= 0 or len(values) < 2:
        return None
    pitch = max(values)
    if pitch <= 0 or pitch >= span:
        return None
    margins = [v for v in values if abs(v - pitch) > 0.5]
    if not margins:
        return None
    # The first and last margin as listed are the answer when the values are ONE axis's.
    # `values` is every linear bound to a hole, though, so a plate with two rows hands
    # this its y numbers as well: MEASURED 2026-10-21 on a customer sheet, `10, 143, 10,
    # 16, 24` on a span of 306 took 10 and 24 as the ends, found 272 / 143 not a whole
    # number and gave up -- when 10 + 2 x 143 + 10 is the span exactly. So when the listed
    # ends do not balance, the ends are a margin the sheet states TWICE (symmetric ends,
    # which is what a plate's two edges are); anything else would balance by coincidence.
    pairs = [(margins[0], margins[-1])]
    for m in margins:
        if sum(1 for v in margins if abs(v - m) <= 0.5) >= 2 and (m, m) not in pairs:
            pairs.append((m, m))
    for first, last in pairs:
        remaining = span - first - last
        if remaining <= 0:
            continue
        steps = remaining / pitch
        n = round(steps)
        if n < 1 or abs(steps - n) > 0.02:
            continue
        return [round(first + pitch * i, 3) for i in range(n + 1)]
    return None


def _two_rows_from_margin_pitch(
    values: list[float], height: float, diameter: float
) -> list[float] | None:
    """Smallest bound number is an edge inset; the largest that still fits is the row pitch.

    Metalman page 1 labels 16 from the TOP and 80 between the two rows on a 145
    plate: y = 49 and 129 (origin at the bottom). A width chain already consumed
    the 74|80|80|74 run; what remains for height does not sum, so this is the
    row the labels still state.
    """
    if height <= 0:
        return None
    radius = max(diameter / 2.0, 0.0)
    candidates = sorted({v for v in values if 0 < v < height})
    if len(candidates) < 2:
        return None
    margin = candidates[0]
    for pitch in reversed(candidates[1:]):
        y_high = height - margin
        y_low = y_high - pitch
        if y_low >= radius and y_high <= height - radius and y_low < y_high - radius:
            return [round(y_low, 3), round(y_high, 3)]
    return None


def _hole_at_plate_edge(hole: dict[str, Any], rect: dict[str, Any]) -> bool:
    """Whether a hole's centre lies within one diameter of the plate's outline (inside or out)."""
    try:
        cx, cy = [float(v) for v in hole.get("center")[:2]]
        d = float(hole.get("diameter") or 0)
        x0, y0 = [float(v) for v in (rect.get("corner") or [0.0, 0.0])[:2]]
        w, h = float(rect.get("width") or 0), float(rect.get("height") or 0)
    except (TypeError, ValueError, IndexError):
        return False
    return (x0 - d <= cx <= x0 + w + d) and (y0 - d <= cy <= y0 + h + d)


def _placeholder_source(hole: dict[str, Any]) -> bool:
    return str(hole.get("position_source") or "") in _PLACEHOLDER_POSITIONS


def layout_placeholder_holes_from_pitch_dims(
    ir: dict[str, Any], *, ocr_text: str = ""
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Lay midline placeholders onto the sheet's own pitch chain.

    Measured 2026-09-13 on Metalman FAX 452-260702, job 5bf52856: nine Ø13
    holes evenly along the 308×145 midline. The model had already read
    `74 | 80 | 80 | 74` (sums to the width) and `16` / `80` (the two rows).
    Even spacing is a placeholder, not a reading — this spends those numbers.
    """
    entities = [dict(e) if isinstance(e, dict) else e for e in (ir.get("entities") or [])]
    features = [dict(f) if isinstance(f, dict) else f for f in (ir.get("features") or [])]
    dims = [d for d in (ir.get("dimensions") or []) if isinstance(d, dict)]
    holes = [f for f in features if isinstance(f, dict) and f.get("kind") == "hole"]
    if not holes:
        return ir, []

    notes: list[dict[str, Any]] = []
    laid = 0
    laid_ids: set[str] = set()
    grew: dict[str, float] = {}

    for rect in entities:
        if rect.get("kind") != "rect":
            continue
        try:
            x0, y0 = [float(v) for v in (rect.get("corner") or [0.0, 0.0])[:2]]
            width, height = float(rect.get("width") or 0), float(rect.get("height") or 0)
        except (TypeError, ValueError, IndexError):
            continue
        if width <= 0 or height <= 0:
            continue
        # A hole the model put ON the edge (or a diameter past it) is its attempt to place a
        # hole on THIS plate, not a hole of some other body: MEASURED 2026-10-21 on a 500 mm
        # strip whose last hole the model put at y = 500, the edge itself. Counted off the
        # plate it was left behind as a stray while the rest of the column was laid out.
        on_plate = [h for h in holes if hole_inside_plate(h, rect) or _hole_at_plate_edge(h, rect)]
        if not on_plate:
            continue
        if any(not _placeholder_source(h) for h in on_plate):
            continue
        ids = {str(h.get("id") or "") for h in on_plate}
        values = _hole_target_linears(dims, ids)
        if not values:
            continue
        dia = float(on_plate[0].get("diameter") or 0)
        xs, start, end = _stations_from_values(values, width)
        rest = values[:start] + values[end:] if xs else list(values)
        ys, _, _ = _stations_from_values(rest, height) if rest else ([], 0, 0)
        # The model's own axis tags are better evidence than a run of numbers that
        # happens to add up (see `_tagged_chain_stations`).
        _tagged_ys = _tagged_chain_stations(
            _axis_tagged_values(dims, ids, "y"), height, values
        )
        if _tagged_ys:
            ys = _tagged_ys
        new_width = None
        if not xs:
            stated = _stated_length_mm(ocr_text)
            if stated is not None and stated > width + 1:
                row = _end_margin_pitch_row(values, stated)
                if row:
                    xs = row
                    new_width = stated
                    width = stated
        if not xs:
            xs = _end_margin_pitch_row(values, width) or []
        # A COLUMN THAT FILLS THE LENGTH IS A COLUMN. When the margin and pitch the model read
        # make an exact whole number of steps along the plate (10 + 6 x 80 + 10 on 500), that
        # balance is the evidence -- far stronger than guessing two rows from the same
        # numbers, which is what the next line used to do (410 and 490, on a column of seven).
        if not ys and not xs:
            ys = _end_margin_pitch_row(rest or values, height) or []
        if not ys:
            ys = _two_rows_from_margin_pitch(rest or values, height, dia) or []
        if xs and not ys:
            ys = [round(height / 2.0, 3)]
        if ys and not xs:
            xs = [round(width / 2.0, 3)]
        if not xs or not ys:
            continue
        grid = [
            [round(x0 + x, 3), round(y0 + y, 3)]
            for y in ys
            for x in xs
        ]
        if not grid:
            continue
        # Keep holes inside the (possibly grown) plate, with their own radius.
        radius = max(dia / 2.0, 0.0)
        span_w = new_width if new_width is not None else width
        grid = [
            c for c in grid
            if x0 + radius <= c[0] <= x0 + span_w - radius
            and y0 + radius <= c[1] <= y0 + height - radius
        ]
        if len(grid) < 2:
            continue
        # A GRID SMALLER THAN THE HOLES THE MODEL READ IS NOT AN ANSWER. The loop below
        # deletes every hole past the grid's length. That is right for the pipeline's own
        # `midline_default` placeholders -- their COUNT is not evidence, nine evenly spaced
        # stand-ins for a six-hole grid -- and wrong for holes the model enumerated with
        # no label, whose count IS its reading: a chain that accounts for two cells turned
        # six read holes into two (MEASURED 2026-10-21, a customer sheet, a a plate).
        # A chain that cannot place every hole it was not told to discard has not
        # explained the pattern; those holes stay as they were read.
        # The model's holes are stamped `vlm_proposed` by the normalizer every lane shares, so "no label"
        # alone never fired here again: MEASURED 2026-11-26 on 182-260302-1823-NAM page 2, a Ø30 centre
        # hole and four Ø5.5 corner holes the model placed right were laid onto a 2-cell "chain" built
        # from the small numbers bound to h1/h2 (7, 5, 5.5) -- three holes deleted, one moved onto the
        # centre bore. Only the pipeline's own `midline_default` stand-ins have a count that is not a reading.
        if len(grid) < len(on_plate) and any(
            str(h.get("position_source") or "") in ("", "vlm_proposed") for h in on_plate
        ):
            continue
        if new_width is not None:
            rect["width"] = new_width
            grew[str(rect.get("id") or "")] = new_width
        on_plate_sorted = sorted(on_plate, key=lambda h: str(h.get("id") or ""))
        # TWO CHAINS CROSSED ARE NOT TWO CHAINS READ. `grid` is a Cartesian product, so
        # with stations on both axes it asserts a hole at every intersection -- which is
        # arithmetic, not a reading, and `chain_grid` says so. A single row or column
        # (the 1-D cases above fill the other axis with one station) really is located
        # by its chain, and keeps `margin_pitch_chain`.
        crossed = len(xs) >= 2 and len(ys) >= 2
        placed_source = (
            "chain_grid" if crossed
            else "margin_pitch_chain" if new_width is not None
            else "pitch_centred"
        )
        for hole, centre in zip(on_plate_sorted, grid):
            hole["center"] = centre
            hole["position_source"] = placed_source
        leftover_ids = {str(h.get("id")) for h in on_plate_sorted[len(grid):]}
        extra: list[dict[str, Any]] = []
        if len(grid) > len(on_plate_sorted):
            template = on_plate_sorted[-1]
            for i, centre in enumerate(grid[len(on_plate_sorted):], start=1):
                item = dict(template)
                item["id"] = f"{template.get('id') or 'h'}_p{i}"
                item["center"] = centre
                item["position_source"] = placed_source
                extra.append(item)
        if leftover_ids or extra:
            features = [
                f for f in features
                if not (isinstance(f, dict) and str(f.get("id")) in leftover_ids)
            ]
            features.extend(extra)
            holes = [f for f in features if isinstance(f, dict) and f.get("kind") == "hole"]
        laid += len(grid)
        laid_ids |= {str(h.get("id") or "") for h in on_plate_sorted} | {
            str(h.get("id") or "") for h in extra
        }

    if not laid:
        return ir, []
    out = dict(ir)
    out["features"] = features
    out["entities"] = entities
    added = [f for f in features if isinstance(f, dict) and str(f.get("id") or "").count("_p") and f.get("position_source") in ("chain_grid", "margin_pitch_chain", "pitch_centred")]
    # THE NUMBERS THE GRID WAS BUILT FROM ARE NO LONGER COORDINATES. The model bound each
    # chain term to a hole (`143 -> h2.x`, `24 -> h2.y`) as if it were that hole's position;
    # the layout has now put the holes where the chain really places them, so those
    # bindings assert positions that no longer hold and `dimension_mismatch` reports the
    # drawing's own correct numbers as wrong (MEASURED 2026-10-21, a customer sheet: 3 of them, on
    # a plate whose holes were exactly right). Re-typed as carried chain dimensions, as
    # `reconcile_pitch_bound_as_coordinate` does for a pitch -- the number is kept, it just
    # stops claiming to be a centre.
    retyped: list[Any] = []
    for d in ir.get("dimensions") or []:
        if (
            isinstance(d, dict)
            and str(d.get("type") or "").strip().lower() == "linear"
            and str(d.get("target") or "").strip().partition(".")[0] in laid_ids
            and str(d.get("target") or "").strip().partition(".")[2].strip().lower()
            in ("x", "y", "center.x", "center.y", "cx", "cy")
        ):
            d = dict(d)
            d["type"] = "dimension"
            d["dim_type"] = "chain"
        retyped.append(d)
    out["dimensions"] = retyped
    notes.append(
        {
            "code": "hole_position",
            "message_en": (
                f"{laid} hole(s) were laid out from the drawing's pitch chain instead of "
                "an even midline. Confirm the pattern before generating."
            ),
            "message_ja": (
                f"{laid}個の穴を等間隔の中線ではなく、図面のピッチ連鎖から配置しました。"
                "生成前にパターンを確認してください。"
            ),
        }
    )
    meta = dict(out.get("metadata") or {})
    meta["hole_pitch_layout"] = {"holes": laid, "grew": grew}
    # Holes the layout ADDED were given a neighbour's diameter: the chain says where a hole
    # is, not how big. Recorded so the operator is asked, rather than assuming it is right.
    if added:
        meta["hole_diameters_copied"] = {
            "count": len(added),
            "diameters": sorted({float(f.get("diameter") or 0) for f in added}),
            "ids": [str(f.get("id") or "") for f in added],
        }
    out["metadata"] = meta
    return out, notes


def normalize_holes_in_plate(
    ir: dict[str, Any], *, ocr_text: str = ""
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Snap off-plate hole centers onto the plate midline when VLM used drawing-space coords."""
    # A pitch the model bound as a coordinate is settled first: it moves holes to where
    # the sheet's own spacing puts them, which may take them OFF the midline lay-out
    # below would otherwise impose.
    ir, pitch_notes = reconcile_pitch_bound_as_coordinate(ir)
    ir, grid_notes = reconcile_grid_pitches(ir)
    ir, chain_notes = layout_placeholder_holes_from_pitch_dims(ir, ocr_text=ocr_text)
    ir, relaid_notes = relay_off_plate_holes(ir)
    return ir, list(pitch_notes) + list(grid_notes) + list(chain_notes) + list(relaid_notes)


def relay_off_plate_holes(ir: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Holes that lie off the one plate are re-spaced on its midline (only the ones nothing on the sheet located,
    unless every hole is off).

    Also run after a step that RESIZES the plate (`apply_chain_cross_check`): MEASURED 2026-11-26 on normaldrawing_2
    page 2, the model's 130 x 130 plate had its holes laid out, the sheet's chains then made it 110 x 110, and two Ø4
    holes laid out at y = 116 and 125 were left off the part (`holes_off_plate`).
    """
    notes: list[dict[str, Any]] = []
    entities = list(ir.get("entities") or [])
    features = list(ir.get("features") or [])
    holes = [f for f in features if isinstance(f, dict) and f.get("kind") == "hole"]
    rect = _primary_rect(entities)
    if not rect or not holes:
        return ir, notes

    outside = [h for h in holes if not hole_inside_any_outline(h, entities)]
    if not outside:
        return ir, notes
    n_bodies = sum(
        1 for e in entities
        if isinstance(e, dict) and e.get("kind") in ("rect", "polygon", "path")
    )
    if n_bodies > 1:
        # A hole on page 3 is "outside" plate 1 and must not be re-laid onto it.
        return ir, notes

    # EVERY hole off the plate is the case this was written for: the model used
    # drawing-space coordinates, so none of them means anything in the part's frame and
    # the whole set is re-laid. SOME off the plate is a different case, and re-laying all
    # of them moved located holes -- read, chain-located -- onto a midline row because one
    # other hole touched the edge (audit 2026-09-24, E5; the rule `_repair_hole_count`
    # already keeps: "a row of guesses is not worth a located hole"). Then only the
    # outside holes nothing located are re-laid; a located one that is outside stays
    # where it was read, for verify to report as `holes_off_plate`.
    if len(outside) == len(holes):
        to_move = holes
    else:
        outside_ids = {id(h) for h in outside}
        to_move = [
            h for h in holes
            if id(h) in outside_ids
            and str(h.get("position_source") or "read") not in _SHEET_LOCATED_SOURCES
        ]
    if not to_move:
        return ir, notes
    moving = {id(h) for h in to_move}
    relaid = iter(redistribute_linear_holes(to_move, rect))
    ir = dict(ir)
    ir["features"] = [
        next(relaid) if isinstance(f, dict) and id(f) in moving else f
        for f in features
    ]
    moved = len(to_move)
    notes.append(
        {
            "code": "hole_position_adjusted",
            "message_en": (
                f"{moved} hole center(s) were re-spaced on the plate midline because they "
                f"fell outside the plate outline ({len(outside)} outside). Confirm in the viewer."
            ),
            "message_ja": (
                f"平板外の穴中心（{len(outside)}個）のうち{moved}個を中線上に再配置しました。"
                "ビューアで確認してください。"
            ),
        }
    )
    ir.setdefault("metadata", {})
    if isinstance(ir["metadata"], dict):
        ir["metadata"]["hole_normalize"] = {
            "adjusted": moved, "outside": len(outside), "pattern": "linear_midline",
        }
    return ir, notes


#: Positions the SHEET gave: never moved because some other hole fell off the plate.
_SHEET_LOCATED_SOURCES: frozenset[str] = frozenset({"read", "margin_pitch_chain", "pitch_centred"})


def holes_off_plate_count(ir: dict[str, Any]) -> int:
    """Count holes still outside every body after normalization.

    Circle-only flanges used to return len(holes) whenever no rect existed, which
    false-blocked every disk drawing even when holes sat on the disk center.
    Combined multi-page IRs used to test only the first rectangle.
    """
    entities = [e for e in (ir.get("entities") or []) if isinstance(e, dict)]
    holes = [f for f in (ir.get("features") or []) if isinstance(f, dict) and f.get("kind") == "hole"]
    if not holes:
        return 0
    if not entities:
        return len(holes)
    return sum(1 for h in holes if not hole_inside_any_outline(h, entities))
