"""The drawing that comes back OUT — §9, 2-D from the 3-D we built.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The quote packet ends with a drawing. Until now the pipeline could read one and could
not produce one, so a part it understood completely still left the shop with the
customer's original sheet and a number.

TWO THINGS MAKE THIS HONEST, and they are what separate it from "render the solid and
add some text":

1. THE SAME PROJECTION ENGINE AS §6. ``reproject.project`` produces the views here and
   the views the verification compares. One implementation, two consumers — so the
   drawing we hand over cannot show a different part from the one we checked. A second
   projection path would eventually disagree with the first, and the disagreement would
   surface as a customer holding a drawing that does not match the STEP.

2. DIMENSIONS COME FROM THE FEATURE TREE, NOT FROM HEURISTICS. Every feature already
   knows the numbers that define it — a hole knows its diameter and its centre, an
   extrude knows its height, a counterbore knows its depth. Placing dimensions by
   inferring what looks important would be inventing an engineering opinion; reading
   them off the tree means the drawing states exactly what the model was built from,
   and a dimension that is missing from the drawing is a datum that was missing from
   the model — which is a finding, not a formatting problem.

PROJECTION CONVENTION. First-angle (JIS / ISO), and the title block SAYS SO. §5's view
segmentation deliberately refuses to guess which convention an incoming sheet uses;
that refusal is about reading. When we are the ones drawing, the convention is a choice
we have to make and declare, and unlabelled projection is how a part gets mirrored.

FORMAT. Minimal ASCII DXF, the same hand-written R12-compatible entities as
``emit_dxf`` — no new dependency, and every CAM package in a Japanese shop reads it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from factory_kernel.ir import SketchIR
from factory_kernel.reproject import VIEWS, Silhouette, project
from factory_kernel.resolve import ResolvedModel, resolve

#: Gap between views on the sheet, as a fraction of the part's largest span.
VIEW_GAP = 0.35
#: Text height for dimensions, likewise relative — a drawing of a 3 mm part and one of a
#: 3 m part must both be readable.
TEXT_RATIO = 0.045


@dataclass(frozen=True)
class DrawingDimension:
    """One dimension the drawing states, and the tree entry it came from."""

    label: str
    value: float
    kind: str            # overall_width | overall_height | thickness | diameter | position | depth
    source: str          # the entity/feature/op id it was read from
    view: str = "front"


@dataclass
class DrawingSheet:
    """A laid-out drawing: views placed on a sheet, plus what they state."""

    views: dict[str, Silhouette] = field(default_factory=dict)
    placements: dict[str, tuple[float, float]] = field(default_factory=dict)
    dimensions: list[DrawingDimension] = field(default_factory=list)
    title_block: dict[str, str] = field(default_factory=dict)
    projection: str = "first_angle"
    notes: list[str] = field(default_factory=list)


# ── dimensions, read off the feature tree ───────────────────────────────────


def auto_dimensions(ir: SketchIR, model: ResolvedModel | None = None) -> list[DrawingDimension]:
    """Every number the model was built from, as a dimension the drawing will state.

    Deliberately exhaustive rather than tasteful. A drafter leaves out what can be
    inferred; a generated drawing that leaves something out cannot be distinguished
    from one whose model never had it, and telling those two apart is the entire value
    of the round-trip gate in §11's P6.
    """
    model = model or resolve(ir)
    dims: list[DrawingDimension] = []

    front = project(model, "front")
    if front is not None:
        width, height = front.principal_dims
        dims.append(DrawingDimension("W", round(width, 3), "overall_width", model.extrude_profile or "profile"))
        dims.append(DrawingDimension("H", round(height, 3), "overall_height", model.extrude_profile or "profile"))

    if model.extrude_height:
        dims.append(
            DrawingDimension("t", round(float(model.extrude_height), 3), "thickness",
                             model.extrude_profile or "extrude", view="side")
        )
    if model.revolve_angle:
        dims.append(
            DrawingDimension("REV", round(float(model.revolve_angle), 3), "angle",
                             model.revolve_profile or "revolve")
        )

    for hole in model.holes:
        dims.append(DrawingDimension(f"Ø{_fmt(hole.diameter)}", round(hole.diameter, 3), "diameter", hole.id))
        dims.append(DrawingDimension(f"{hole.id}·X", round(hole.cx, 3), "position", hole.id))
        dims.append(DrawingDimension(f"{hole.id}·Y", round(hole.cy, 3), "position", hole.id))

    for cut in model.cutouts:
        dims.append(DrawingDimension(f"{cut.id}·W", round(cut.width, 3), "overall_width", cut.id))
        dims.append(DrawingDimension(f"{cut.id}·H", round(cut.height, 3), "overall_height", cut.id))

    for feature in model.semantic_features:
        for key, value in sorted((feature.params or {}).items()):
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                continue
            dims.append(
                DrawingDimension(f"{feature.feature_type}·{key}", round(float(value), 3),
                                 "depth" if "depth" in key else "diameter", feature.id)
            )

    for op in model.ops:
        if op.mode == "cut" and op.height:
            dims.append(
                DrawingDimension(f"cut·{op.profile}", round(float(op.height), 3), "depth", op.profile)
            )
    return dims


def uncovered_datums(ir: SketchIR, dimensions: list[DrawingDimension]) -> list[str]:
    """Feature-tree entries the drawing does NOT state. Empty is the P6 property.

    This is the round-trip gate in the cheapest form that still means something: a
    drawing that omits a datum cannot be re-ingested into the tree it came from, and
    the omission is detectable here without running the whole pipeline back over the
    generated sheet.
    """
    stated = {d.source for d in dimensions}
    missing: list[str] = []
    for entity in ir.entities:
        if any(op.profile == entity.id for op in ir.ops) and entity.id not in stated:
            missing.append(entity.id)
    for feature in ir.features:
        if feature.id not in stated:
            missing.append(feature.id)
    return missing


# ── layout ──────────────────────────────────────────────────────────────────


def lay_out(model: ResolvedModel) -> DrawingSheet:
    """Place the three orthographic views in first-angle arrangement.

    First angle (JIS/ISO): the view seen from ABOVE is drawn BELOW the front view, and
    the view seen from the LEFT is drawn to the RIGHT. That is the part everyone gets
    backwards, which is why the title block states the convention and why the placement
    is written once, here, rather than in the emitter.
    """
    sheet = DrawingSheet()
    for view in VIEWS:
        silhouette = project(model, view)
        if silhouette is not None:
            sheet.views[view] = silhouette
    if "front" not in sheet.views:
        sheet.notes.append("no front view could be projected")
        return sheet

    fw, fh = sheet.views["front"].principal_dims
    span = max(fw, fh, 1e-6)
    gap = span * VIEW_GAP
    sheet.placements["front"] = (0.0, 0.0)
    if "top" in sheet.views:
        _tw, th = sheet.views["top"].principal_dims
        sheet.placements["top"] = (0.0, -(th + gap))
    if "side" in sheet.views:
        sheet.placements["side"] = (fw + gap, 0.0)
    return sheet


def title_block(ir: SketchIR, *, locale: str = "en") -> dict[str, str]:
    """The title block, in the UI locale, from ``manufacturing`` — never invented.

    A blank field is left blank. A generated drawing that fills in "SS400" because most
    plates are SS400 is a drawing that states a material nobody specified, and it will
    be read as a specification by the shop that receives it.
    """
    mfg = ir.manufacturing
    ja = locale.lower().startswith("ja")
    labels = {
        "part_number": "部品番号" if ja else "PART No.",
        "material": "材質" if ja else "MATERIAL",
        "finish": "表面処理" if ja else "FINISH",
        "tolerance": "公差" if ja else "TOLERANCE",
        "revision": "改訂" if ja else "REV.",
        "units": "単位" if ja else "UNITS",
        "projection": "投影法" if ja else "PROJECTION",
        "producer": "作成" if ja else "PRODUCED BY",
    }
    units = ir.units.value if hasattr(ir.units, "value") else str(ir.units)
    values = {
        "part_number": mfg.part_number or "",
        "material": mfg.material or "",
        "finish": mfg.surface_finish or "",
        "tolerance": mfg.tolerance or "",
        "revision": mfg.revision or "",
        "units": units,
        "projection": "第一角法" if ja else "FIRST ANGLE",
        "producer": "スリスティバース合同会社" if ja else "SHRISTYVERSE G.K (JAPAN)",
    }
    return {labels[key]: values[key] for key in labels}


def build_sheet(ir: SketchIR, *, locale: str = "en") -> DrawingSheet:
    """The complete drawing: views, placements, dimensions, title block."""
    model = resolve(ir)
    sheet = lay_out(model)
    sheet.dimensions = auto_dimensions(ir, model)
    sheet.title_block = title_block(ir, locale=locale)
    missing = uncovered_datums(ir, sheet.dimensions)
    if missing:
        sheet.notes.append(
            "datums not stated on the drawing: " + ", ".join(sorted(missing))
        )
    return sheet


# ── DXF ─────────────────────────────────────────────────────────────────────


def _fmt(value: float) -> str:
    return str(int(value)) if float(value) == int(value) else f"{float(value):g}"


def _pair(code: int, value: str | int | float) -> str:
    return f"{code}\n{value}\n"


def _polyline(points: list[tuple[float, float]], layer: str, *, closed: bool = True) -> str:
    out = _pair(0, "LWPOLYLINE") + _pair(8, layer) + _pair(90, len(points)) + _pair(70, 1 if closed else 0)
    for x, y in points:
        out += _pair(10, round(x, 4)) + _pair(20, round(y, 4))
    return out


def _text(x: float, y: float, height: float, value: str, layer: str) -> str:
    return (
        _pair(0, "TEXT") + _pair(8, layer) + _pair(10, round(x, 4)) + _pair(20, round(y, 4))
        + _pair(40, round(height, 4)) + _pair(1, value)
    )


def emit_drawing_dxf(ir: SketchIR, *, locale: str = "en") -> str:
    """A multi-view dimensioned DXF of the finished part.

    Views on ``VIEWS``, dimensions on ``DIMS``, the title block on ``TITLE`` — separate
    layers so a shop can turn our annotations off and keep the geometry, which is the
    first thing anyone does with a generated drawing.
    """
    sheet = build_sheet(ir, locale=locale)
    if "front" not in sheet.views:
        raise ValueError("nothing to draw: the model has no projectable front view")

    body = ""
    span = max(max(s.principal_dims) for s in sheet.views.values())
    text_h = max(span * TEXT_RATIO, 1e-3)

    for view, silhouette in sheet.views.items():
        ox, oy = sheet.placements.get(view, (0.0, 0.0))
        x0, y0, _x1, _y1 = silhouette.bounds
        shift = (ox - x0, oy - y0)
        body += _polyline(
            [(x + shift[0], y + shift[1]) for x, y in silhouette.outer], "VIEWS"
        )
        for hole in silhouette.holes:
            body += _polyline([(x + shift[0], y + shift[1]) for x, y in hole], "HOLES")
        body += _text(ox, oy - text_h * 1.6, text_h, view.upper(), "VIEWS")

    # Dimensions are listed beside the views rather than leadered onto them. A leader
    # placed by an algorithm lands on top of the geometry it is describing about as
    # often as not; a legible list that states every datum is worth more to the shop
    # than a crowded drawing, and §11's P6 round-trip reads the values, not their
    # positions.
    dim_x = span * 1.5
    for i, dim in enumerate(sheet.dimensions):
        body += _text(dim_x, -i * text_h * 1.6, text_h, f"{dim.label} = {_fmt(dim.value)}", "DIMS")

    block_y = -(len(sheet.dimensions) + 2) * text_h * 1.6
    for i, (label, value) in enumerate(sheet.title_block.items()):
        body += _text(dim_x, block_y - i * text_h * 1.6, text_h, f"{label}: {value}", "TITLE")
    for i, note in enumerate(sheet.notes):
        body += _text(
            dim_x,
            block_y - (len(sheet.title_block) + 1 + i) * text_h * 1.6,
            text_h,
            f"NOTE: {note}",
            "TITLE",
        )

    return (
        _pair(0, "SECTION") + _pair(2, "ENTITIES") + body + _pair(0, "ENDSEC")
        + _pair(0, "EOF")
    )
