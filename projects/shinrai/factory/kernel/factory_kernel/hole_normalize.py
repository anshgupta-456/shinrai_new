"""Normalize hole centers into plate-local coordinates for SketchIR.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from typing import Any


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


def promote_inner_circles_to_holes(ir: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """A circle drawn inside the part, that nothing extrudes, is a BORE.

    MEASURED 2026-09-12 on an 80 x 80 flange uploaded from the UI. Its Ø12 centre hole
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
        features.append({
            "kind": "hole", "id": eid, "center": [cx, cy], "diameter": d,
            "position_source": "read",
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


def _primary_path_points(entities: list[dict[str, Any]]) -> list[tuple[float, float]]:
    """The largest path/polygon outline, flattened. ``[]`` when there is none."""
    from factory_kernel.ir import parse_sketch_ir
    from factory_kernel.paths import path_points

    best: list[tuple[float, float]] = []
    best_area = 0.0
    for e in entities:
        if not isinstance(e, dict):
            continue
        pts: list[tuple[float, float]] = []
        if e.get("kind") == "polygon":
            pts = [(float(p[0]), float(p[1])) for p in (e.get("points") or []) if len(p) >= 2]
        elif e.get("kind") == "path":
            parsed = parse_sketch_ir({
                "units": "mm", "view": "front", "entities": [e],
                "features": [], "dimensions": [], "ops": [],
            })
            ent = parsed.ir.entities[0] if parsed.ir and parsed.ir.entities else None
            if ent is None:
                continue
            try:
                pts = path_points(ent, on_impossible="chord")
            except Exception:  # noqa: BLE001
                continue
        if len(pts) < 3:
            continue
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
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


def normalize_holes_in_plate(ir: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Snap off-plate hole centers onto the plate midline when VLM used drawing-space coords."""
    # A pitch the model bound as a coordinate is settled first: it moves holes to where
    # the sheet's own spacing puts them, which may take them OFF the midline lay-out
    # below would otherwise impose.
    ir, pitch_notes = reconcile_pitch_bound_as_coordinate(ir)
    entities = list(ir.get("entities") or [])
    features = list(ir.get("features") or [])
    holes = [f for f in features if isinstance(f, dict) and f.get("kind") == "hole"]
    rect = _primary_rect(entities)
    if not rect or not holes:
        return ir, pitch_notes

    notes: list[dict[str, Any]] = list(pitch_notes)
    outside = [h for h in holes if not hole_inside_plate(h, rect)]
    if not outside:
        return ir, notes

    fixed = redistribute_linear_holes(holes, rect)
    ir = dict(ir)
    non_holes = [f for f in features if not (isinstance(f, dict) and f.get("kind") == "hole")]
    ir["features"] = non_holes + fixed
    notes.append(
        {
            "code": "hole_position_adjusted",
            "message_en": (
                f"{len(outside)} hole center(s) were outside the plate outline — "
                "re-spaced on the plate midline from the drawing hole count. Confirm in the viewer."
            ),
            "message_ja": (
                f"{len(outside)}個の穴中心が平板外でした — "
                "図面の穴数から中線上に再配置しました。ビューアで確認してください。"
            ),
        }
    )
    ir.setdefault("metadata", {})
    if isinstance(ir["metadata"], dict):
        ir["metadata"]["hole_normalize"] = {"adjusted": len(outside), "pattern": "linear_midline"}
    return ir, notes


def holes_off_plate_count(ir: dict[str, Any]) -> int:
    """Count holes still outside the primary plate/disk outline after normalization.

    Circle-only flanges used to return len(holes) whenever no rect existed, which
    false-blocked every disk drawing even when holes sat on the disk center.
    """
    entities = ir.get("entities") or []
    holes = [f for f in (ir.get("features") or []) if isinstance(f, dict) and f.get("kind") == "hole"]
    if not holes:
        return 0
    rect = _primary_rect(entities)
    if rect:
        return sum(1 for h in holes if not hole_inside_plate(h, rect))
    # A TRACED PROFILE OUTRANKS A LONE CIRCLE. `_primary_disk` answers with the biggest
    # circle ENTITY, which on a plate is very often a bore rather than the outline -- so
    # asking it before the path meant the flange's 80 x 80 rounded profile lost to its own
    # Ø12 centre hole and all eight correctly-placed holes counted as off the plate
    # (MEASURED 2026-09-12, the moment the rebuilt outline stopped being a rect). A path
    # or polygon is an explicit boundary; a circle is only the outline when nothing else is.
    poly = _primary_path_points(entities)
    if poly:
        return sum(1 for h in holes if not hole_inside_path(h, poly))
    disk = _primary_disk(entities)
    if disk:
        return sum(1 for h in holes if not hole_inside_disk(h, disk))
    return len(holes)
