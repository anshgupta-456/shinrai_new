"""10d CAM records. Stages 1–6 are enough. No solver, no OCCT, no STEP.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The shop dialog palette (§11.7), in full: circle · obround · square ·
rounded_rect · octagon · hexagon · cross · kidney · teardrop, patterned
as single · linear · grid · full/partial circular · staggered. A thread
is the tap-drill diameter, never the major diameter.

THE RECORD SHAPE IS ONE SHAPE. §11.7 fixes it at
`{primitive, XL, YL, dia, angle, count, pitch, offsetX, offsetY}`, so the
palette is a set of VALUES, not nine schemas. An area primitive fills
XL/YL; a round one fills dia. Nothing invents a field the dialog has no
box for.

A `cutout` picks its primitive from the shape `geometry/cutouts.py`
measured (§6.5: "a rectangular aperture, not a hole — a different
primitive"), and a `semicircular_notch` (§6.5 edge scallop) is the round
punch that actually cuts it, centred on the outline.
"""
from __future__ import annotations

from drawing_pipeline.cad.standards import standards as standards_fn

KIND = {
    "outline": "rectangle",
    "hole": "circle",
    "hole_pattern": "circle",
    "thread": "circle",
    "slot": "obround",
    "semicircular_notch": "circle",
    "octagon": "octagon",
    "hexagon": "hexagon",
    "cross": "cross",
    "kidney": "kidney",
    "teardrop": "teardrop",
}

#: `geometry/cutouts.py` reports the shape it measured; the dialog has a
#: box for each one. An unmeasured shape is the rectangle it was found as.
CUTOUT_SHAPE = {
    "square": "square",
    "rectangle": "rectangle",
    "rounded_rect": "rounded_rect",
}

PATTERNS = ("single", "linear", "grid", "full_circular", "partial_circular", "staggered")


def cam(ir=None, package=None, **_k):
    body = _ir(ir)
    std = standards_fn(body)
    return tuple(row for row in (_one(item, std, body) for item in body.get("features") or ()) if row)


def _ir(blob):
    blob = blob or {}
    return {True: lambda: blob.get("ir") or blob, False: lambda: blob}[isinstance(blob, dict) and "features" not in blob]()


def _one(item, std, body):
    kind = _primitive(item)
    return {True: lambda: _emit(kind, item, std, body), False: lambda: None}[kind is not None]()


def _cutout_primitive(item):
    shape = (item.get("params") or {}).get("shape") or "rectangle"
    return CUTOUT_SHAPE.get(shape, "rectangle")


_BY_TYPE = {"cutout": _cutout_primitive}


def _primitive(item):
    name = item.get("feature_type")
    return _BY_TYPE.get(name, lambda _item: KIND.get(name))(item)


def _emit(kind, item, std, body):
    params = item.get("params") or {}
    tap = _tap(item, std, body)
    dia = {True: lambda: tap["tap_drill_mm"], False: lambda: params.get("diameter_mm")}[tap is not None]()
    return {**EMIT[kind](params, dia), "pattern": _pattern(params)}


def _rows_cols(params):
    return int(params.get("rows") or 0), int(params.get("cols") or 0)


def _circular(params):
    """Stage 3 already measured this: `spatial.concentric` reports
    `pattern_class` from the MEASURED angles, never from a count."""
    return {
        "uniform_angular": "full_circular",
        "partial_circular": "partial_circular",
        "non_uniform_angular": "partial_circular",
    }.get(params.get("pattern_class"))


def _pattern(params):
    stated = params.get("pattern")
    return stated if stated in PATTERNS else _derived(params)


def _derived(params):
    rows, cols = _rows_cols(params)
    circular = _circular(params)
    staggered = bool(params.get("staggered"))
    count = int(params.get("count") or 1)
    table = (
        (circular is not None, lambda: circular),
        (staggered, lambda: "staggered"),
        (rows > 1 and cols > 1, lambda: "grid"),
        (count > 1, lambda: "linear"),
        (True, lambda: "single"),
    )
    return next(fn for fires, fn in table if fires)()


def _tap(item, std, body):
    dims = tuple(body.get("dimensions") or ())
    hits = tuple(
        row
        for dim in dims
        for row in std
        if row.get("kind") == "thread"
        and item.get("id") in tuple(dim.get("geometry_refs") or ())
        and row.get("callout") in str(dim.get("original_text") or "")
    )
    return {True: lambda: hits[0], False: lambda: None}[len(hits) > 0]()


def _rect(params, _dia):
    return {
        "primitive": "rectangle",
        "XL": float(params.get("width_mm") or params.get("XL") or 0.0),
        "YL": float(params.get("height_mm") or params.get("YL") or 0.0),
        "angle": float(params.get("angle_deg") or 0.0),
    }


def _circ(params, dia):
    return {
        "primitive": "circle",
        "dia": float(dia or 0.0),
        "count": int(params.get("count") or 1),
        "pitch": float(params.get("pitch_mm") or 0.0),
        "offsetX": float(params.get("offset_x_mm") or 0.0),
        "offsetY": float(params.get("offset_y_mm") or 0.0),
        "angle": float(params.get("angle_deg") or 0.0),
    }


def _ob(params, _dia):
    return {
        "primitive": "obround",
        "XL": float(params.get("width_mm") or params.get("XL") or 0.0),
        "YL": float(params.get("height_mm") or params.get("YL") or 0.0),
        "angle": float(params.get("angle_deg") or 0.0),
        "count": int(params.get("count") or 1),
        "pitch": float(params.get("pitch_mm") or 0.0),
        "offsetX": float(params.get("offset_x_mm") or 0.0),
        "offsetY": float(params.get("offset_y_mm") or 0.0),
    }


def _area(name):
    """Square, rounded_rect, cross, kidney and teardrop are all XL x YL in
    the dialog — one emitter, named per row."""

    def emit(params, _dia):
        return {**_ob(params, _dia), "primitive": name}

    return emit


def _round(name):
    """Octagon and hexagon are given across-corners, like a circle."""

    def emit(params, dia):
        return {**_circ(params, dia), "primitive": name}

    return emit


def _square(params, dia):
    side = params.get("width_mm") or params.get("XL") or params.get("height_mm") or 0.0
    return {**_ob({**params, "width_mm": side, "height_mm": params.get("height_mm") or side}, dia),
            "primitive": "square"}


EMIT = {
    "rectangle": _rect,
    "circle": _circ,
    "obround": _ob,
    "square": _square,
    "rounded_rect": _area("rounded_rect"),
    "cross": _area("cross"),
    "kidney": _area("kidney"),
    "teardrop": _area("teardrop"),
    "octagon": _round("octagon"),
    "hexagon": _round("hexagon"),
}
