"""Stage 7 feature tree. CadQuery and build123d always attempted. Missing import is ().

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Unknown feature_type is not a realiser. MODE is REALIZED_FEATURE_TYPES plus
outline. N parts are a nest, never an assembly.

**THE OPS ARE THE FEATURE TREE AND BOTH EMITTERS NOW BUILD IT.** They used
to construct `.box(w, h, t)` from the outline and drop every other op, so a
306x50x3.2 plate with three M12 holes measured 48960 mm3 — the plain block,
to the milligram. §11.0's "a feature tree: profile, extrudes, cuts, bends,
in order" was one extrude. Cuts are now applied in order, on both kernels,
from the SAME `_centres` reading `cam.py` and `dxf.py` use — so the solid,
the CAM record and the flat pattern cannot disagree about where a hole is.

A bend is still not formed: `mode: "bend"` is carried and skipped, because
forming needs the bend LINE position that §11.3 does not yet supply.
"""
from __future__ import annotations

from drawing_pipeline.ir.features import REALIZED_FEATURE_TYPES

MODE = {
    **dict.fromkeys(REALIZED_FEATURE_TYPES, "cut"),
    "bend": "bend",
    "outline": "add",
}


def features(ir=None, package=None, points=None, standards=(), **_k):
    body = ir or {}
    # A feature `mark_unresolved` could not tie to any measured geometry
    # stays in the IR as a record and is NOT extruded. Widening what the
    # record keeps must never widen what the solid contains — a reading
    # whose only citation is a name copied out of an example has no
    # position, and a cut op without one lands wherever `_centres` guesses.
    feats = tuple(row for row in (body.get("features") or ()) if row.get("resolved") is not False)
    pts = points or {}
    taps = tuple(row for row in (standards or ()) if row.get("kind") == "thread" and row.get("tap_drill_mm") is not None)
    by_id = _linked(body, tuple(standards or ()))
    ops = tuple(op for op in (_op(item, taps, by_id, pts) for item in feats) if op)
    rows = tuple(_run(fn, ops) for _name, fn in EMITTERS)
    kept = tuple(row for row in rows if row is not None)
    solids = tuple(row for row in kept if row.get("solid"))
    return {
        "ops": ops,
        "emitters": kept,
        "solids": solids,
        "disagreement": _disagree(kept),
        "points": pts,
        "nest": _nest(ops),
    }


def _linked(body, rows):
    dims = tuple(body.get("dimensions") or ())
    pairs = tuple(
        (ref, row)
        for dim in dims
        for row in rows
        for ref in tuple(dim.get("geometry_refs") or ())
        if row.get("callout") and row["callout"] in str(dim.get("original_text") or dim.get("text") or "")
    )
    return {ref: row for ref, row in pairs}


def _op(item, taps=(), by_id=None, pts=None):
    name = item.get("feature_type")
    mode = MODE.get(name)
    extra = {True: lambda: {"part_id": item["part_id"]}, False: lambda: {}}[bool(item.get("part_id"))]()
    xy = (pts or {}).get(item.get("id"))
    at = {True: lambda: {"center": xy}, False: lambda: {}}[xy is not None]()
    params = {**(item.get("params") or {}), **_tap(item, taps, by_id or {})}
    stamped = {True: lambda: {"params": params}, False: lambda: {}}[bool(params)]()
    return {True: lambda: {"id": item.get("id"), "feature_type": name, "mode": mode, **extra, **at, **stamped}, False: lambda: None}[mode is not None]()


def _tap(item, taps, by_id):
    params = item.get("params") or {}
    nominal = params.get("nominal_mm")
    by_nom = tuple(row for row in taps if row.get("nominal_mm") == nominal)
    picked = {True: lambda: by_nom, False: lambda: taps}[nominal is not None and len(by_nom) > 0]()
    from_type = {True: lambda: _stamp(picked[0]), False: lambda: {}}[item.get("feature_type") == "thread" and len(picked) > 0]()
    linked = by_id.get(item.get("id"))
    from_ref = {True: lambda: _stamp(linked), False: lambda: {}}[linked is not None]()
    return {**from_type, **from_ref}


def _stamp(row):
    tap = row.get("tap_drill_mm")
    dia = row.get("diameter_mm")
    sized = {
        True: lambda: {"tap_drill_mm": tap, "diameter_mm": tap},
        False: lambda: {True: lambda: {"diameter_mm": dia}, False: lambda: {}}[dia is not None](),
    }[tap is not None]()
    return {**sized, "annotation": row.get("callout")}


def _nest(ops):
    ids = tuple(dict.fromkeys(item["part_id"] for item in ops if item.get("part_id")))
    return {pid: tuple(item for item in ops if item.get("part_id") == pid) for pid in ids}


def _run(fn, ops):
    try:
        return fn(ops)
    except ImportError:
        return None


def _cadquery(ops):
    import cadquery as cq

    extra = _try_solid(lambda: _cq_solid(cq, ops))
    return {"name": "cadquery", "status": "proposed", "imported": True, "op_count": len(ops), **extra}


def _build123d(ops):
    import build123d as b123

    extra = _try_solid(lambda: _b123_solid(b123, ops))
    return {"name": "build123d", "status": "proposed", "imported": True, "op_count": len(ops), **extra}


def _try_solid(fn):
    """A failed build is RECORDED, not erased. The bare swallow here is what
    kept a KeyError invisible through every test run: the row still said
    `imported: True`, which reads exactly like a success."""
    try:
        return fn()
    except Exception as exc:
        return {"solid": False, "solid_error": f"{type(exc).__name__}: {exc}"}


ROUND_CUTS = frozenset({"hole", "hole_pattern", "thread", "semicircular_notch",
                        "counterbore", "countersink"})
BOX_CUTS = frozenset({"cutout", "slot"})


def _centres(params):
    """A linear pattern is `count` copies pitched along X from the offset —
    the same reading `cam.py` and `dxf.py` give the identical params, so the
    solid, the CAM record and the flat pattern cannot disagree about where a
    hole is."""
    count = max(int(params.get("count") or 1), 1)
    pitch = float(params.get("pitch_mm") or 0.0)
    x0 = float(params.get("offset_x_mm") or 0.0)
    y0 = float(params.get("offset_y_mm") or 0.0)
    return tuple((x0 + index * pitch, y0) for index in range(count))


def _placements(op, size):
    """Offsets are measured from the blank's corner; both kernels centre a
    box on the origin, so the frames are reconciled once, here."""
    width, height, _thick = size
    given = op.get("center")
    params = op.get("params") or {}
    listed = {True: lambda: (tuple(given),), False: lambda: _centres(params)}[given is not None]()
    return tuple((x - width / 2.0, y - height / 2.0) for x, y in listed)


def _cut_ops(ops):
    return tuple(op for op in ops if op.get("mode") == "cut")


def _cq_solid(cq, ops):
    size = _box(ops)
    thick = size[2]
    solid = cq.Workplane("XY").box(*size)
    for op in _cut_ops(ops):
        solid = _cq_one_cut(cq, solid, op, size, thick)
    body = solid.val()
    return {"solid": True, "volume": float(body.Volume()), "cuts": len(_cut_ops(ops)), "shape": body}


def _cq_one_cut(cq, solid, op, size, thick):
    params = op.get("params") or {}
    kind = op.get("feature_type")
    tool = _CQ_TOOL.get(kind)
    return {True: lambda: solid.cut(tool(cq, params, _placements(op, size), thick)),
            False: lambda: solid}[tool is not None and _sized(kind, params)]()


def _sized(kind, params):
    round_ok = kind in ROUND_CUTS and float(params.get("diameter_mm") or 0.0) > 0.0
    box_ok = kind in BOX_CUTS and float(params.get("width_mm") or 0.0) > 0.0
    return round_ok or box_ok


def _cq_round(cq, params, places, thick):
    radius = float(params["diameter_mm"]) / 2.0
    return (
        cq.Workplane("XY")
        .pushPoints(list(places))
        .circle(radius)
        .extrude(thick * 2.0, both=True)
    )


def _cq_box_cut(cq, params, places, thick):
    width = float(params.get("width_mm") or 0.0)
    height = float(params.get("height_mm") or width)
    return (
        cq.Workplane("XY")
        .pushPoints(list(places))
        .rect(width, height)
        .extrude(thick * 2.0, both=True)
    )


_CQ_TOOL = {
    **dict.fromkeys(ROUND_CUTS, _cq_round),
    **dict.fromkeys(BOX_CUTS, _cq_box_cut),
}


def _b123_solid(b123, ops):
    size = _box(ops)
    thick = size[2]
    solid = b123.Box(*size)
    for op in _cut_ops(ops):
        solid = _b123_one_cut(b123, solid, op, size, thick)
    return {
        "solid": True,
        "volume": float(getattr(solid, "volume", 0.0) or 0.0),
        "cuts": len(_cut_ops(ops)),
        "shape": solid,
    }


def _b123_one_cut(b123, solid, op, size, thick):
    params = op.get("params") or {}
    kind = op.get("feature_type")
    tool = _B123_TOOL.get(kind)
    return {True: lambda: _b123_subtract(b123, solid, tool, params, _placements(op, size), thick),
            False: lambda: solid}[tool is not None and _sized(kind, params)]()


def _b123_subtract(b123, solid, tool, params, places, thick):
    for x, y in places:
        solid = solid - (b123.Pos(x, y, 0) * tool(b123, params, thick))
    return solid


def _b123_round(b123, params, thick):
    return b123.Cylinder(radius=float(params["diameter_mm"]) / 2.0, height=thick * 4.0)


def _b123_box_cut(b123, params, thick):
    width = float(params.get("width_mm") or 0.0)
    return b123.Box(width, float(params.get("height_mm") or width), thick * 4.0)


_B123_TOOL = {
    **dict.fromkeys(ROUND_CUTS, _b123_round),
    **dict.fromkeys(BOX_CUTS, _b123_box_cut),
}


def _box(ops):
    outlines = tuple(item for item in ops if item.get("feature_type") == "outline")
    picked = {True: lambda: outlines[0], False: lambda: {}}[len(outlines) > 0]()
    params = picked.get("params") or {}
    size = (params.get("width_mm"), params.get("height_mm"), params.get("thickness_mm") or 1.0)
    # `306.0 and 50.0` is 50.0, not True — Python's `and` returns the
    # OPERAND. Keyed into a {True: .., False: ..} table that is KeyError for
    # every realistic dimension, and it only ever "worked" for 1.0 and 0.0,
    # which hash-equal True and False. `_try_solid` then swallowed the
    # KeyError, so both emitters reported `imported: True` with no solid and
    # Stage 7 built nothing for any real drawing, silently.
    return {True: lambda: (float(size[0]), float(size[1]), float(size[2])), False: lambda: None}[
        bool(size[0] and size[1])
    ]()


def _disagree(rows):
    skip = frozenset({"name", "shape"})
    bodies = tuple(tuple(sorted((key, value) for key, value in row.items() if key not in skip)) for row in rows)
    return {
        True: lambda: {"names": tuple(row["name"] for row in rows), "bodies": bodies},
        False: lambda: (),
    }[len(frozenset(bodies)) > 1]()


EMITTERS = (
    ("cadquery", _cadquery),
    ("build123d", _build123d),
)
