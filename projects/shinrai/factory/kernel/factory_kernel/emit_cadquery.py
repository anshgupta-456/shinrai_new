"""Deterministic CadQuery Python emitter from resolved FACTORY models.

The generated script is executed by the compile sidecar to produce STEP (B-Rep).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from factory_kernel.ir import SketchIR
from factory_kernel.resolve import resolve


def _var_name(prefix: str, eid: str) -> str:
    safe = "".join(c if c.isalnum() else "_" for c in eid)
    return f"{prefix}_{safe}"


def _fmt_num(value: float) -> str:
    if value == int(value):
        return str(int(value))
    return repr(float(value))


def _emit_semantic_features(lines: list[str], model, pcx: str, pcy: str, ehn: str) -> None:
    """Append fail-soft CadQuery ops for realized engineering features on the top
    face. Positions are relative to the extruded profile centre (pcx/pcy). Each op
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
                    f"part.faces('>Z').workplane().center({cx}, {cy}).cboreHole("
                    f"{_fmt_num(float(p['thru_dia']))}, {_fmt_num(float(p['cbore_dia']))}, "
                    f"{_fmt_num(float(p['cbore_depth']))})"
                )
            elif ft == "countersink":
                op = (
                    f"part.faces('>Z').workplane().center({cx}, {cy}).cskHole("
                    f"{_fmt_num(float(p['thru_dia']))}, {_fmt_num(float(p['csk_dia']))}, "
                    f"{_fmt_num(float(p.get('csk_angle', 82)))})"
                )
            elif ft in ("slot", "obround"):
                op = (
                    f"part.faces('>Z').workplane().center({cx}, {cy}).slot2D("
                    f"{_fmt_num(float(p['length']))}, {_fmt_num(float(p['width']))}, "
                    f"{_fmt_num(float(p.get('angle', 0)))}).cutThruAll()"
                )
            elif ft == "pocket":
                op = (
                    f"part.faces('>Z').workplane().center({cx}, {cy}).rect("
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


def emit_cadquery(ir: SketchIR) -> str:
    """Generate parametric CadQuery Python source from SketchIR."""
    model = resolve(ir)
    lines: list[str] = [
        '"""FACTORY generated CadQuery — edit variables below and re-export STEP."""',
        "from __future__ import annotations",
        "",
        "import os",
        "import json",
        "",
        "import cadquery as cq",
        "",
        f"# units: {model.units}",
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

    bend = next((op for op in ir.ops if op.kind == "sheet_bend"), None)
    loft = next((op for op in ir.ops if op.kind == "loft"), None)
    tray = next((op for op in ir.ops if op.kind == "sheet_tray"), None)

    if bend is not None:
        poly = next((p for p in model.polygons if p.id == bend.profile), None)
        xs = [p[0] for p in poly.points] if poly else [0.0, 50.0]
        ys = [p[1] for p in poly.points] if poly else [0.0, 50.0]
        leg_a = float(getattr(bend, "leg_a", None) or (max(xs) - min(xs)))
        leg_b = float(getattr(bend, "leg_b", None) or (max(ys) - min(ys)))
        thickness = float(getattr(bend, "thickness", None) or min(
            (abs(a - b) for vals in (xs, ys) for a in vals for b in vals if abs(a - b) > 0.05),
            default=2.0,
        ))
        length = float(getattr(bend, "length", None) or model.extrude_height or 25.0)
        lines.extend(
            [
                f"    length = {_fmt_num(length)}",
                f"    leg_a = {_fmt_num(leg_a)}",
                f"    leg_b = {_fmt_num(leg_b)}",
                f"    thickness = {_fmt_num(thickness)}",
                "    horizontal = cq.Workplane('XY').box(length, leg_a, thickness, centered=(False, False, False))",
                "    vertical = cq.Workplane('XY').box(length, thickness, leg_b, centered=(False, False, False))",
                "    return horizontal.union(vertical)",
            ]
        )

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
                    "    bottom = cq.Workplane('XY').box(width, depth, thickness, centered=(False, False, False))",
                    "    front = cq.Workplane('XY').box(width, thickness, wall, centered=(False, False, False))",
                    "    back = cq.Workplane('XY').transformed(offset=(0, depth-thickness, 0)).box(width, thickness, wall, centered=(False, False, False))",
                    "    left = cq.Workplane('XY').box(thickness, depth, wall, centered=(False, False, False))",
                    "    right = cq.Workplane('XY').transformed(offset=(width-thickness, 0, 0)).box(thickness, depth, wall, centered=(False, False, False))",
                    "    return bottom.union(front).union(back).union(left).union(right)",
                ]
            )

    if model.revolve_profile and model.revolve_angle is not None:
        poly = next((p for p in model.polygons if p.id == model.revolve_profile), None)
        if poly:
            ang = _fmt_num(model.revolve_angle)
            lines.append(f"    pts = _poly_{poly.id}")
            lines.append("    wire = cq.Workplane('XZ').polyline(pts).close()")
            lines.append(f"    return wire.revolve({ang}, (0, 0, 0), (0, 1, 0))")

    if model.extrude_profile and model.extrude_height is not None:
        pid = model.extrude_profile
        ehn = _var_name("extrude_h", pid)
        lines.append(f"    {ehn} = {_fmt_num(model.extrude_height)}")
        rect = next((r for r in model.rects if r.id == pid), None)
        circle = next((c for c in model.circles if c.id == pid), None)
        poly = next((p for p in model.polygons if p.id == pid), None)
        if rect:
            wn = _var_name("width", rect.id)
            hn = _var_name("height", rect.id)
            xn = _var_name("x", rect.id)
            yn = _var_name("y", rect.id)
            lines.append(
                f"    part = cq.Workplane('XY').center({xn} + {wn} / 2, {yn} + {hn} / 2)"
                f".rect({wn}, {hn}).extrude({ehn})"
            )
            pcx = f"{xn} + {wn} / 2"
            pcy = f"{yn} + {hn} / 2"
        elif circle:
            dn = _var_name("diameter", circle.id)
            cxn = _var_name("cx", circle.id)
            cyn = _var_name("cy", circle.id)
            lines.append(
                f"    part = cq.Workplane('XY').center({cxn}, {cyn}).circle({dn} / 2).extrude({ehn})"
            )
            pcx, pcy = cxn, cyn
        elif poly:
            lines.append(f"    part = cq.Workplane('XY').polyline(_poly_{poly.id}).close().extrude({ehn})")
            pcx, pcy = "0", "0"
        else:
            lines.append("    raise RuntimeError('extrude profile not resolved')")
            pcx, pcy = "0", "0"

        if model.holes:
            for h in model.holes:
                hdn = _var_name("hole_d", h.id)
                cxn = _var_name("hcx", h.id)
                cyn = _var_name("hcy", h.id)
                lines.append(
                    f"    part = part.faces('>Z').workplane().center({cxn} - ({pcx}), {cyn} - ({pcy})).hole({hdn})"
                )
        for cut in model.cutouts:
            cwn = _var_name("cut_w", cut.id)
            chn = _var_name("cut_h", cut.id)
            cxn = _var_name("cut_x", cut.id)
            cyn = _var_name("cut_y", cut.id)
            lines.append(
                f"    part = part.faces('>Z').workplane().center({cxn} + {cwn} / 2 - ({pcx}), "
                f"{cyn} + {chn} / 2 - ({pcy})).rect({cwn}, {chn}).cutBlind(-{ehn})"
            )
        # Realized engineering features (counterbore/countersink/slot/obround/pocket).
        # Each is fail-soft in the generated script: a feature that cannot be applied
        # (e.g. bigger than the plate) is skipped rather than failing the whole solid;
        # verify.py still flags any feature that did not make it into geometry.
        _emit_semantic_features(lines, model, pcx, pcy, ehn)
        lines.append("    return part")

    lines.append("    raise RuntimeError('no extrude or revolve op in SketchIR')")
    lines.extend(
        [
            "",
            "",
            "result = build()",
            'out_step = os.environ.get("OUT_STEP", "model.step")',
            "try:",
            "    cq.exporters.export(result, out_step, exportType='STEP', schema='AP242')",
            "except TypeError:",
            "    cq.exporters.export(result, out_step, exportType='STEP')",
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
            "        json.dump({'volume_mm3': solid.Volume(), 'bounds_mm': [bbox.xlen, bbox.ylen, bbox.zlen]}, fh)",
            "",
        ]
    )
    return "\n".join(lines)
