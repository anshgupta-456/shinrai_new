"""Deterministic CadQuery Python emitter from resolved FACTORY models.

The generated script is executed by the compile sidecar to produce STEP (B-Rep).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from factory_kernel.emit_support import UnsupportedOp, plan_ops, side_cut_solids
from factory_kernel.ir import ArcSegment, LineSegment, PathEntity, SketchIR
from factory_kernel.paths import PathGeometryError, arc_midpoint
from factory_kernel.resolve import ResolvedModel, ResolvedOp, resolve
from factory_kernel.sheet_form import aligned_section, normalize_formed, outline_path


# The STEP prelude the generated script carries.
#
# §3.6. AP242 is not an argument to CadQuery's exporter — ``export(..., schema=
# 'AP242')`` raises TypeError, and the emitter caught that and re-exported without
# it. The fallback was silent and unconditional, so the schema kwarg had never once
# taken effect: every STEP this pipeline has produced said AP242 in the plan and
# AP214 in the file. The schema is an OCCT STATIC, set before the writer exists.
#
# Asking is not writing, so the script reads FILE_SCHEMA back out of the file it
# just wrote and reports what is ACTUALLY there. A downstream gate that trusts our
# intent instead of the header is the same bug one layer up.
STEP_PRELUDE = [
    "AP242_SCHEMA = 'AP242'",
    "",
    "",
    "def request_ap242() -> str:",
    "    \"\"\"Ask OCCT for AP242. Returns how the request landed, never whether it took.\"\"\"",
    "    try:",
    "        from OCP.Interface import Interface_Static",
    "    except ImportError:",
    "        Interface_Static = None",
    "    if Interface_Static is not None:",
    "        for name in ('SetCVal_s', 'SetCVal'):",
    "            setter = getattr(Interface_Static, name, None)",
    "            if setter is not None:",
    "                setter('write.step.schema', AP242_SCHEMA)",
    "                return 'requested'",
    "    try:",
    "        from OCC.Core.Interface import Interface_Static_SetCVal",
    "    except ImportError:",
    "        return 'unavailable'",
    "    Interface_Static_SetCVal('write.step.schema', AP242_SCHEMA)",
    "    return 'requested'",
    "",
    "",
    "def step_schema_of(path: str) -> str:",
    "    \"\"\"The schema the FILE declares. Asking is not writing, so we read it back.\"\"\"",
    "    try:",
    "        with open(path, 'r', encoding='utf-8', errors='ignore') as fh:",
    "            head = fh.read(4096)",
    "    except OSError:",
    "        return ''",
    r'''    m = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", head)''',
    "    return m.group(1) if m else ''",
]

STEP_PRELUDE_SOURCE = "\n".join(STEP_PRELUDE)

# What the generated script writes into OUT_METRICS. ``ap242`` is derived from the
# header that was read back, not from the request that was made.
AP242_METRICS = (
    "'volume_mm3': solid.Volume(), "
    "'bounds_mm': [bbox.xlen, bbox.ylen, bbox.zlen], "
    "'step_schema': step_schema, "
    "'ap242': 'AP242' in (step_schema or '').upper()"
)

#: The part's top face as a workplane whose origin is the DRAWING's origin, so `.center(x, y)` is a position on the
#: drawing. A bare `workplane()` starts at the previous workplane's origin -- after the first hole, at that hole's
#: centre -- so every hole after the first was cut at the sum of the offsets. MEASURED 2026-11-26 on the box's
#: CadQuery 2.4: a 100 × 50 × 5 plate with Ø10 at x = 20, 50, 80 built as 24,214.6 mm³ (two holes, one of them in
#: the wrong place) instead of 23,821.9; a cut-corner plate with three Ø8.2 cut one.
TOP_FACE = "faces('>Z').workplane(centerOption='ProjectedOrigin', origin=(0, 0, 0))"


def _var_name(prefix: str, eid: str) -> str:
    safe = "".join(c if c.isalnum() else "_" for c in eid)
    return f"{prefix}_{safe}"


def _fmt_num(value: float) -> str:
    if value == int(value):
        return str(int(value))
    return repr(float(value))


def _emit_semantic_features(lines: list[str], model, pcx: str, pcy: str, ehn: str) -> None:
    """Append fail-soft CadQuery ops for realized engineering features on the top
    face (`TOP_FACE`: positions on the drawing, less ``pcx``/``pcy``, which are "0"). Each op
    is wrapped in try/except so one un-applicable feature never breaks the solid."""
    for sf in model.semantic_features:
        if not getattr(sf, "realized", False):
            continue
        p = sf.params
        cx = f"{_fmt_num(sf.cx)} - ({pcx})"
        cy = f"{_fmt_num(sf.cy)} - ({pcy})"
        ft = sf.feature_type
        op: str | None = None
        try:
            if ft == "counterbore":
                op = (
                    f"part.{TOP_FACE}.center({cx}, {cy}).cboreHole("
                    f"{_fmt_num(float(p['thru_dia']))}, {_fmt_num(float(p['cbore_dia']))}, "
                    f"{_fmt_num(float(p['cbore_depth']))})"
                )
            elif ft == "countersink":
                op = (
                    f"part.{TOP_FACE}.center({cx}, {cy}).cskHole("
                    f"{_fmt_num(float(p['thru_dia']))}, {_fmt_num(float(p['csk_dia']))}, "
                    f"{_fmt_num(float(p.get('csk_angle', 82)))})"
                )
            elif ft in ("slot", "obround"):
                op = (
                    f"part.{TOP_FACE}.center({cx}, {cy}).slot2D("
                    f"{_fmt_num(float(p['length']))}, {_fmt_num(float(p['width']))}, "
                    f"{_fmt_num(float(p.get('angle', 0)))}).cutThruAll()"
                )
            elif ft == "pocket":
                op = (
                    f"part.{TOP_FACE}.center({cx}, {cy}).rect("
                    f"{_fmt_num(float(p['width']))}, {_fmt_num(float(p['height']))})"
                    f".cutBlind(-{_fmt_num(float(p['depth']))})"
                )
        except (KeyError, TypeError, ValueError):
            op = None
        if op is None:
            continue
        lines.append(f"    try:  # feature {sf.id} ({ft})")
        lines.append(f"        part = {op}")
        lines.append("    except Exception:")
        lines.append("        pass")


def _path_wire_expr(path: PathEntity, plane: str = "XY") -> str:
    """A CadQuery wire for a v2 edge loop, with its arcs kept as ARCS (§4.1).

    OpenSCAD gets the flattened polyline because OpenSCAD has no arcs. This lane must
    not: the STEP file is the manufacturing truth, and a 6°-per-chord tessellation of a
    fillet is a part with thirty flats where the drawing shows one curve — it measures
    almost right, machines wrong, and looks perfect in every preview.

    ``threePointArc`` through the EXACT arc midpoint reproduces the same circle for all
    four sweep/large combinations, which ``radiusArc`` (sagitta-signed) does not.
    """
    cursor = (float(path.start[0]), float(path.start[1]))
    parts = [f"cq.Workplane('{plane}').moveTo({_fmt_num(cursor[0])}, {_fmt_num(cursor[1])})"]
    for seg in path.segments:
        end = (float(seg.to[0]), float(seg.to[1]))
        # A SEGMENT THAT GOES NOWHERE IS NOT AN EDGE. OpenCascade refuses a zero-length
        # line (`BRep_API: command not done`), and the whole STEP goes with it. MEASURED
        # 2026-09-25: 233-260519-9689-TN-YO repeated (685, 80), 179-260302-3634-FD repeated
        # (320, 178) sixty times -- both shipped `step_compile_unavailable`. OpenCascade's
        # own confusion tolerance is 1e-7; a micron is far below any drawn dimension.
        if abs(end[0] - cursor[0]) <= 1e-6 and abs(end[1] - cursor[1]) <= 1e-6:
            continue
        if isinstance(seg, LineSegment):
            parts.append(f".lineTo({_fmt_num(end[0])}, {_fmt_num(end[1])})")
        elif isinstance(seg, ArcSegment):
            try:
                mx, my = arc_midpoint(cursor, seg)
            except PathGeometryError:
                # An arc that describes no circle becomes its chord, exactly as the
                # polyline lane flattens it, so the STEP and the preview are one part.
                # `path_geometry_invalid` on the job says the segment was never read.
                parts.append(f".lineTo({_fmt_num(end[0])}, {_fmt_num(end[1])})")
                cursor = end
                continue
            parts.append(
                f".threePointArc(({_fmt_num(mx)}, {_fmt_num(my)}), "
                f"({_fmt_num(end[0])}, {_fmt_num(end[1])}))"
            )
        else:  # pragma: no cover — the discriminated union admits nothing else
            raise UnsupportedOp("cadquery", "path", f"unknown segment {seg!r}")
        cursor = end
    if path.closed:
        parts.append(".close()")
    return "".join(parts)


def _prism_expr(prism: dict) -> str:
    """A box with its own axes (a window through a leg that need not be axis-aligned)."""
    (ox, oy, oz) = prism["origin"]
    u, v, n = prism["axes"]
    su, sv, sn = prism["size"]
    # cq.Plane(origin, xDir, normal) builds y = normal x xDir; when that is -v the box is
    # started from the far side so it covers the same region.
    y = (n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0])
    if sum(a * b for a, b in zip(y, v)) < 0:
        ox, oy, oz = ox + v[0] * sv, oy + v[1] * sv, oz + v[2] * sv
    f = lambda t: ", ".join(_fmt_num(round(c, 6)) for c in t)  # noqa: E731
    return (
        f"cq.Workplane(cq.Plane(cq.Vector({f((ox, oy, oz))}), cq.Vector({f(u)}), cq.Vector({f(n)})))"
        f".rect({_fmt_num(round(su, 6))}, {_fmt_num(round(sv, 6))}, centered=False)"
        f".extrude({_fmt_num(round(sn, 6))}).val()"
    )


def _emit_side_cuts(lines: list[str], model: ResolvedModel) -> None:
    """Cuts through one face of an extruded section (`ir.SideCut`), as CadQuery booleans."""
    for solid in side_cut_solids(model):
        if solid.get("prism") is not None:
            lines.append(f"    part = part.cut({_prism_expr(solid['prism'])})")
            continue
        cyl = solid["cyl"]
        px, py, pz = (_fmt_num(round(v, 4)) for v in cyl["p"])
        dx, dy, dz = (_fmt_num(round(v, 6)) for v in cyl["dir"])
        tool = (
            f"cq.Solid.makeCylinder({_fmt_num(round(cyl['r'], 4))}, {_fmt_num(round(cyl['h'], 4))}, "
            f"cq.Vector({px}, {py}, {pz}), cq.Vector({dx}, {dy}, {dz}))"
        )
        box = solid["box"]
        if box is not None:
            x0, y0, z0, x1, y1, z1 = (round(v, 4) for v in box)
            tool = (
                f"cq.Solid.makeBox({_fmt_num(round(x1 - x0, 4))}, {_fmt_num(round(y1 - y0, 4))}, "
                f"{_fmt_num(round(z1 - z0, 4))}, cq.Vector({_fmt_num(x0)}, {_fmt_num(y0)}, {_fmt_num(z0)}))"
                f".cut({tool})"
            )
        lines.append(f"    part = part.cut({tool})")


def _op_solid_expr(ir: SketchIR, model: ResolvedModel, op: ResolvedOp) -> str:
    """A standalone CadQuery expression for one non-base op's solid (§4.3)."""
    pid = op.profile
    rect = next((r for r in model.rects if r.id == pid), None)
    circle = next((c for c in model.circles if c.id == pid), None)
    poly = next((p for p in model.polygons if p.id == pid), None)
    path = next((e for e in ir.entities if e.id == pid and isinstance(e, PathEntity)), None)

    if rect is not None:
        wire = (
            f"cq.Workplane('XY').center({_fmt_num(rect.x)} + {_fmt_num(rect.width)} / 2, "
            f"{_fmt_num(rect.y)} + {_fmt_num(rect.height)} / 2)"
            f".rect({_fmt_num(rect.width)}, {_fmt_num(rect.height)})"
        )
    elif circle is not None:
        wire = (
            f"cq.Workplane('XY').center({_fmt_num(circle.cx)}, {_fmt_num(circle.cy)})"
            f".circle({_fmt_num(circle.diameter)} / 2)"
        )
    elif poly is not None:
        wire = _section_wire_expr(ir, poly)
    elif path is not None:
        wire = _path_wire_expr(path)
    else:
        raise UnsupportedOp(
            "cadquery", op.kind, f"profile {pid!r} resolved to no geometry"
        )

    if op.kind == "revolve":
        return f"{wire}.revolve({_fmt_num(op.angle or 360.0)}, (0, 0, 0), (0, 1, 0))"
    if op.kind == "extrude":
        return f"{wire}.extrude({_fmt_num(op.height or 0.0)})"
    raise UnsupportedOp("cadquery", op.kind, "not an extrude or a revolve")


def _through_h_expr(model: ResolvedModel, base_ehn: str) -> str:
    """A cut that has to pierce every body, not just the first plate.

    Extra ops inline their heights (see ``_op_solid_expr``), so the max is taken
    against those literals plus the base extrude variable the operator can still edit.
    """
    extras: list[str] = []
    seen = {base_ehn}
    for op in model.ops:
        if getattr(op, "kind", None) != "extrude":
            continue
        height = getattr(op, "height", None)
        if height is None:
            continue
        lit = _fmt_num(float(height))
        if lit in seen:
            continue
        extras.append(lit)
        seen.add(lit)
    if not extras:
        return f"{base_ehn} + 2"
    return f"max({base_ehn}, {', '.join(extras)}) + 2"


def _section_wire_expr(ir: SketchIR, poly) -> str:
    """A formed section's wire with its bends as TRUE arcs, when the IR's polygon is that section.

    The polygon tessellates each bend at 15 degrees; the STEP is the manufacturing truth and gets
    the cylindrical bend face the forming record describes (`sheet_form.outline_path`). Anything
    the record does not describe exactly (an edited profile, a moved part) is the polyline as drawn.
    """
    for op in ir.ops:
        if op.kind != "sheet_bend" or op.profile != poly.id:
            continue
        found = aligned_section(op, poly.points)
        if found is None:
            break
        sec, at = found
        segs = outline_path(sec, at)
        if not segs or not any(sg[0] == "arc" for sg in segs):
            break
        start = segs[0][1]
        parts = [f"cq.Workplane('XY').moveTo({_fmt_num(start[0])}, {_fmt_num(start[1])})"]
        for i, seg in enumerate(segs):
            end = seg[-1]
            if seg[0] == "arc":
                mid = seg[2]
                parts.append(
                    f".threePointArc(({_fmt_num(mid[0])}, {_fmt_num(mid[1])}), "
                    f"({_fmt_num(end[0])}, {_fmt_num(end[1])}))"
                )
            elif i == len(segs) - 1:
                continue                  # the closing line is .close()
            else:
                parts.append(f".lineTo({_fmt_num(end[0])}, {_fmt_num(end[1])})")
        parts.append(".close()")
        return "".join(parts)
    return f"cq.Workplane('XY').polyline(_poly_{poly.id}).close()"


def emit_cadquery(ir: SketchIR) -> str:
    """Generate parametric CadQuery Python source from SketchIR."""
    # A formed part is its section extruded along its length; an old record on the flat
    # rectangle gets the section its own numbers describe (`sheet_form.normalize_formed`).
    ir = normalize_formed(ir)
    model = resolve(ir)
    lines: list[str] = [
        '"""FACTORY generated CadQuery — edit variables below and re-export STEP."""',
        "from __future__ import annotations",
        "",
        "import os",
        "import json",
        "import re",
        "",
        "import cadquery as cq",
        "",
        f"# units: {model.units}",
        "",
        *STEP_PRELUDE,
        "",
    ]

    for r in model.rects:
        wn, hn, xn, yn = (
            _var_name("width", r.id),
            _var_name("height", r.id),
            _var_name("x", r.id),
            _var_name("y", r.id),
        )
        lines.extend(
            [
                f"{wn} = {_fmt_num(r.width)}  # entity {r.id}",
                f"{hn} = {_fmt_num(r.height)}",
                f"{xn} = {_fmt_num(r.x)}",
                f"{yn} = {_fmt_num(r.y)}",
            ]
        )

    for c in model.circles:
        dn = _var_name("diameter", c.id)
        cxn, cyn = _var_name("cx", c.id), _var_name("cy", c.id)
        lines.extend(
            [
                f"{dn} = {_fmt_num(c.diameter)}  # entity {c.id}",
                f"{cxn} = {_fmt_num(c.cx)}",
                f"{cyn} = {_fmt_num(c.cy)}",
            ]
        )

    for p in model.polygons:
        pts = ", ".join(f"({_fmt_num(x)}, {_fmt_num(y)})" for x, y in p.points)
        lines.append(f"_poly_{p.id} = [{pts}]  # polygon {p.id}")

    for h in model.holes:
        hn = _var_name("hole_d", h.id)
        cxn, cyn = _var_name("hcx", h.id), _var_name("hcy", h.id)
        lines.extend(
            [
                f"{hn} = {_fmt_num(h.diameter)}  # hole {h.id}",
                f"{cxn} = {_fmt_num(h.cx)}",
                f"{cyn} = {_fmt_num(h.cy)}",
            ]
        )

    for cut in model.cutouts:
        cwn = _var_name("cut_w", cut.id)
        chn = _var_name("cut_h", cut.id)
        cxn, cyn = _var_name("cut_x", cut.id), _var_name("cut_y", cut.id)
        lines.extend(
            [
                f"{cwn} = {_fmt_num(cut.width)}  # cutout {cut.id}",
                f"{chn} = {_fmt_num(cut.height)}",
                f"{cxn} = {_fmt_num(cut.x)}",
                f"{cyn} = {_fmt_num(cut.y)}",
            ]
        )

    lines.extend(["", "", "def build() -> cq.Workplane:", '    """Build the solid from parametric variables above."""'])

    plan = plan_ops(model, emitter="cadquery")

    loft = next((op for op in ir.ops if op.kind == "loft"), None)
    tray = next((op for op in ir.ops if op.kind == "sheet_tray"), None)

    if loft is not None:
        bottom = next((r for r in model.rects if r.id == loft.profile), None)
        top = next((r for r in model.rects if r.id == loft.top_profile), None)
        if bottom and top:
            lines.extend(
                [
                    f"    bw, bd = {_fmt_num(bottom.width)}, {_fmt_num(bottom.height)}",
                    f"    tw, td = {_fmt_num(top.width)}, {_fmt_num(top.height)}",
                    f"    height, thickness = {_fmt_num(loft.height)}, {_fmt_num(loft.thickness)}",
                    "    outer = cq.Workplane('XY').rect(bw, bd).workplane(offset=height).rect(tw, td).loft(combine=True)",
                    "    inner = cq.Workplane('XY').workplane(offset=thickness).rect(bw - 2*thickness, bd - 2*thickness)"
                    ".workplane(offset=height).rect(tw - 2*thickness, td - 2*thickness).loft(combine=True)",
                    "    return outer.cut(inner)",
                ]
            )

    if tray is not None:
        base = next((r for r in model.rects if r.id == tray.profile), None)
        if base:
            lines.extend(
                [
                    f"    width, depth = {_fmt_num(base.width)}, {_fmt_num(base.height)}",
                    f"    wall, thickness = {_fmt_num(tray.wall_height)}, {_fmt_num(tray.thickness)}",
                    f"    bx, by = {_fmt_num(base.x)}, {_fmt_num(base.y)}",
                    "",
                    "    def _slab(x, y, w, d, h):",
                    "        return cq.Workplane('XY').box(w, d, h, centered=(False, False, False)).translate((bx + x, by + y, 0))",
                    "",
                    "    part = _slab(0, 0, width, depth, thickness)",
                    "    part = part.union(_slab(0, 0, width, thickness, wall))",
                    "    part = part.union(_slab(0, depth - thickness, width, thickness, wall))",
                    "    part = part.union(_slab(0, 0, thickness, depth, wall))",
                    "    part = part.union(_slab(width - thickness, 0, thickness, depth, wall))",
                ]
            )
            # The tray's BOTTOM is the plan view: every hole and window the plan shows goes
            # through it. The five-box tray returned before any of them was cut.
            for h in model.holes:
                lines.append(
                    f"    part = part.cut(cq.Workplane('XY').center({_fmt_num(h.cx)}, {_fmt_num(h.cy)})"
                    f".circle({_fmt_num(h.diameter)} / 2).extrude(thickness + 2).translate((0, 0, -1)))"
                )
            for cut in model.cutouts:
                lines.append(
                    f"    part = part.cut(cq.Workplane('XY').center({_fmt_num(cut.x + cut.width / 2)}, "
                    f"{_fmt_num(cut.y + cut.height / 2)}).rect({_fmt_num(cut.width)}, {_fmt_num(cut.height)})"
                    f".extrude(thickness + 2).translate((0, 0, -1)))"
                )
            _emit_side_cuts(lines, model)
            lines.append("    return part")

    if model.revolve_profile and model.revolve_angle is not None:
        # §4.1 — a stepped shaft's half-profile is a PATH, because a polygon cannot
        # carry the shoulder fillets. Before this the branch looked only for a polygon,
        # so a path profile fell through to "no extrude or revolve op in SketchIR": a
        # shaft the IR described perfectly and the emitter dropped on the floor.
        poly = next((p for p in model.polygons if p.id == model.revolve_profile), None)
        revolve_path = next(
            (
                e for e in ir.entities
                if e.id == model.revolve_profile and isinstance(e, PathEntity)
            ),
            None,
        )
        if poly is None and revolve_path is None:
            raise UnsupportedOp(
                "cadquery",
                "revolve",
                f"profile {model.revolve_profile!r} is neither a polygon nor a path — "
                "a revolve needs a half-profile",
            )
        ang = _fmt_num(model.revolve_angle)
        if revolve_path is not None:
            lines.append(f"    wire = {_path_wire_expr(revolve_path, 'XZ')}")
        else:
            lines.append(f"    pts = _poly_{poly.id}")
            lines.append("    wire = cq.Workplane('XZ').polyline(pts).close()")
        lines.append(f"    part = wire.revolve({ang}, (0, 0, 0), (0, 1, 0))")
        for op in plan.adds:
            lines.append(f"    part = part.union({_op_solid_expr(ir, model, op)})")
        for op in plan.cuts:
            lines.append(f"    part = part.cut({_op_solid_expr(ir, model, op)})")
        lines.append("    return part")

    if model.extrude_profile and model.extrude_height is not None:
        pid = model.extrude_profile
        ehn = _var_name("extrude_h", pid)
        lines.append(f"    {ehn} = {_fmt_num(model.extrude_height)}")
        rect = next((r for r in model.rects if r.id == pid), None)
        circle = next((c for c in model.circles if c.id == pid), None)
        poly = next((p for p in model.polygons if p.id == pid), None)
        path_ent = next(
            (e for e in ir.entities if e.id == pid and isinstance(e, PathEntity)), None
        )
        if rect:
            wn = _var_name("width", rect.id)
            hn = _var_name("height", rect.id)
            xn = _var_name("x", rect.id)
            yn = _var_name("y", rect.id)
            lines.append(
                f"    part = cq.Workplane('XY').center({xn} + {wn} / 2, {yn} + {hn} / 2)"
                f".rect({wn}, {hn}).extrude({ehn})"
            )
            pcx, pcy = "0", "0"            # the top face's workplane is the drawing's (TOP_FACE)
        elif circle:
            dn = _var_name("diameter", circle.id)
            cxn = _var_name("cx", circle.id)
            cyn = _var_name("cy", circle.id)
            lines.append(
                f"    part = cq.Workplane('XY').center({cxn}, {cyn}).circle({dn} / 2).extrude({ehn})"
            )
            pcx, pcy = "0", "0"
        elif poly:
            lines.append(f"    part = {_section_wire_expr(ir, poly)}.extrude({ehn})")
            pcx, pcy = "0", "0"
        elif path_ent is not None:
            lines.append(f"    part = {_path_wire_expr(path_ent)}.extrude({ehn})")
            pcx, pcy = "0", "0"
        else:
            lines.append("    raise RuntimeError('extrude profile not resolved')")
            pcx, pcy = "0", "0"

        if plan.is_single_op:
            if model.holes:
                for h in model.holes:
                    hdn = _var_name("hole_d", h.id)
                    cxn = _var_name("hcx", h.id)
                    cyn = _var_name("hcy", h.id)
                    lines.append(
                        f"    part = part.{TOP_FACE}.center({cxn} - ({pcx}), {cyn} - ({pcy})).hole({hdn})"
                    )
            for cut in model.cutouts:
                cwn = _var_name("cut_w", cut.id)
                chn = _var_name("cut_h", cut.id)
                cxn = _var_name("cut_x", cut.id)
                cyn = _var_name("cut_y", cut.id)
                lines.append(
                    f"    part = part.{TOP_FACE}.center({cxn} + {cwn} / 2 - ({pcx}), "
                    f"{cyn} + {chn} / 2 - ({pcy})).rect({cwn}, {chn}).cutBlind(-{ehn})"
                )
            # Realized engineering features (counterbore/countersink/slot/obround/pocket).
            # Each is fail-soft in the generated script: a feature that cannot be applied
            # (e.g. bigger than the plate) is skipped rather than failing the whole solid;
            # verify.py still flags any feature that did not make it into geometry.
            _emit_semantic_features(lines, model, pcx, pcy, ehn)
            _emit_side_cuts(lines, model)
        else:
            # Union the other pages FIRST. Holes used to be drilled on the first plate's
            # top face, then the rest unioned on — a bore that belongs to page 2 never
            # touched page 2 (Metalman 切板 13φ sat in the IR and vanished from the STEP).
            for op in plan.adds:
                lines.append(f"    part = part.union({_op_solid_expr(ir, model, op)})")
            for op in plan.cuts:
                lines.append(f"    part = part.cut({_op_solid_expr(ir, model, op)})")
            through = _through_h_expr(model, ehn)
            if model.holes or model.cutouts:
                lines.append(f"    through_h = {through}")
            for h in model.holes:
                hdn = _var_name("hole_d", h.id)
                cxn = _var_name("hcx", h.id)
                cyn = _var_name("hcy", h.id)
                lines.append(
                    f"    part = part.cut(cq.Workplane('XY').center({cxn}, {cyn})"
                    f".circle({hdn} / 2).extrude(through_h))"
                )
            for cut in model.cutouts:
                cwn = _var_name("cut_w", cut.id)
                chn = _var_name("cut_h", cut.id)
                cxn = _var_name("cut_x", cut.id)
                cyn = _var_name("cut_y", cut.id)
                lines.append(
                    f"    part = part.cut(cq.Workplane('XY').center({cxn} + {cwn} / 2, "
                    f"{cyn} + {chn} / 2).rect({cwn}, {chn}).extrude(through_h))"
                )
            _emit_semantic_features(lines, model, "0", "0", ehn)
            _emit_side_cuts(lines, model)
        lines.append("    return part")

    lines.append("    raise RuntimeError('no extrude or revolve op in SketchIR')")
    lines.extend(
        [
            "",
            "",
            "result = build()",
            'out_step = os.environ.get("OUT_STEP", "model.step")',
            "request_ap242()",
            "cq.exporters.export(result, out_step, exportType='STEP')",
            "step_schema = step_schema_of(out_step)",
            'out_dxf = os.environ.get("OUT_DXF")',
            "if out_dxf:",
            "    try:",
            "        face = result.faces('>Z').vals()[0]",
            "        cq.exporters.export(face, out_dxf)",
            "    except Exception:",
            "        pass",
            'out_metrics = os.environ.get("OUT_METRICS")',
            "if out_metrics:",
            "    solid = result.val()",
            "    bbox = solid.BoundingBox()",
            "    with open(out_metrics, 'w', encoding='utf-8') as fh:",
            "        json.dump({" + AP242_METRICS + "}, fh)",
            "",
        ]
    )
    return "\n".join(lines)
