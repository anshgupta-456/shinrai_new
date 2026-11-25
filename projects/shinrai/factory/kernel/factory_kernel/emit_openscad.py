"""Deterministic OpenSCAD emitter from resolved FACTORY models.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import math

from factory_kernel.emit_support import OpPlan, UnsupportedOp, plan_ops, side_cut_solids
from factory_kernel.sheet_form import normalize_formed
from factory_kernel.ir import SketchIR
from factory_kernel.resolve import ResolvedModel, resolve


def _openscad_semantic_features(lines: list[str], features: list, extrude_hn: str) -> None:
    """Subtract realized engineering features (counterbore/countersink/slot/obround/
    pocket) inside the difference() block. cx/cy are already numeric (resolved)."""
    for sf in features:
        p = sf.params
        cx, cy = _fmt_num(sf.cx), _fmt_num(sf.cy)
        ft = sf.feature_type
        try:
            if ft == "counterbore":
                thru, cb, cd = float(p["thru_dia"]), float(p["cbore_dia"]), float(p["cbore_depth"])
                lines.append(f"  translate([{cx}, {cy}, -1]) cylinder(h={extrude_hn}+2, d={_fmt_num(thru)});")
                lines.append(
                    f"  translate([{cx}, {cy}, {extrude_hn}-{_fmt_num(cd)}]) "
                    f"cylinder(h={_fmt_num(cd)}+1, d={_fmt_num(cb)});"
                )
            elif ft == "countersink":
                thru, ck, ang = float(p["thru_dia"]), float(p["csk_dia"]), float(p.get("csk_angle", 82))
                depth = (ck - thru) / 2 / math.tan(math.radians(ang / 2)) if ang > 0 else (ck - thru) / 2
                depth = round(max(depth, 0.1), 3)
                lines.append(f"  translate([{cx}, {cy}, -1]) cylinder(h={extrude_hn}+2, d={_fmt_num(thru)});")
                lines.append(
                    f"  translate([{cx}, {cy}, {extrude_hn}-{_fmt_num(depth)}]) "
                    f"cylinder(h={_fmt_num(depth)}+0.01, d1={_fmt_num(thru)}, d2={_fmt_num(ck)});"
                )
            elif ft in ("slot", "obround"):
                length, width = float(p["length"]), float(p["width"])
                off = max((length - width) / 2, 0.0)
                # `angle` was ignored here while CadQuery's `slot2D` honours it, so a slot
                # the drawing runs vertically previewed horizontal -- the STEP and the
                # preview were different parts (2026-09-12). The hull is still built along
                # X and then turned, so nothing about the existing case changes.
                ang = float(p.get("angle", 0) or 0)
                rot = f"rotate([0,0,{_fmt_num(ang)}]) " if abs(ang) > 1e-9 else ""
                lines.append(
                    f"  translate([{cx}, {cy}, -1]) {rot}hull() {{ "
                    f"translate([{_fmt_num(-off)},0,0]) cylinder(h={extrude_hn}+2, d={_fmt_num(width)}); "
                    f"translate([{_fmt_num(off)},0,0]) cylinder(h={extrude_hn}+2, d={_fmt_num(width)}); }}"
                )
            elif ft == "pocket":
                w, h, d = float(p["width"]), float(p["height"]), float(p["depth"])
                lines.append(
                    f"  translate([{_fmt_num(sf.cx - w / 2)}, {_fmt_num(sf.cy - h / 2)}, "
                    f"{extrude_hn}-{_fmt_num(d)}]) cube([{_fmt_num(w)}, {_fmt_num(h)}, {_fmt_num(d)}+1]);"
                )
        except (KeyError, TypeError, ValueError):
            continue



def _profile_statement(model: ResolvedModel, pid: str) -> str | None:
    """The 2D statement that draws profile ``pid``, or None if it names no geometry.

    One place that knows how each profile family draws itself, so a path profile
    cannot be supported in the base solid and quietly missing from an added boss.
    """
    for r in model.rects:
        if r.id == pid:
            return (
                f"translate([{_var_name('x', pid)}, {_var_name('y', pid)}, 0]) "
                f"square([{_var_name('width', pid)}, {_var_name('height', pid)}], center=false);"
            )
    for c in model.circles:
        if c.id == pid:
            return (
                f"translate([{_var_name('cx', pid)}, {_var_name('cy', pid)}, 0]) "
                f"circle(d={_var_name('diameter', pid)});"
            )
    for poly in model.polygons:
        if poly.id == pid:
            pts = ", ".join(f"[{_fmt_num(x)}, {_fmt_num(y)}]" for x, y in poly.points)
            return f"polygon(points=[{pts}]);"
    for path in model.paths:
        if path.id == pid:
            pts = ", ".join(f"[{_fmt_num(x)}, {_fmt_num(y)}]" for x, y in path.points)
            return f"polygon(points=[{pts}]);"
    return None


def _emit_op_modules(lines: list[str], model: ResolvedModel, plan: OpPlan) -> list[str]:
    """One module per non-base op. Returns the module names, in IR order.

    Booleans are ordered, so the names come back in the order the document stated
    them; reordering here would build a different part from the same IR.
    """
    names: list[str] = []
    for i, op in enumerate([*plan.adds, *plan.cuts]):
        body = _profile_statement(model, op.profile)
        if body is None:
            raise UnsupportedOp(
                "openscad", op.kind, f"profile {op.profile!r} resolved to no geometry"
            )
        name = f"op_{i}_{op.mode}"
        lines.append(f"module {name}() {{  // {op.kind} on {op.profile}")
        if op.kind == "revolve":
            lines.append(f"  rotate_extrude(angle={_fmt_num(op.angle or 360.0)}) {body}")
        else:
            lines.append(f"  linear_extrude(height={_fmt_num(op.height or 0.0)}) {body}")
        lines.append("}")
        lines.append("")
        names.append(name)
    return names



def _cylinder_rotation(direction) -> str:
    """The rotate() that turns OpenSCAD's +Z cylinder onto ``direction`` (which lies in XY)."""
    if tuple(direction) == (1.0, 0.0, 0.0):
        return "rotate([0, 90, 0]) "
    if tuple(direction) == (0.0, 1.0, 0.0):
        return "rotate([-90, 0, 0]) "
    # +Z onto +X (about Y by 90), then +X onto the leg's normal (about Z).
    import math

    ang = math.degrees(math.atan2(float(direction[1]), float(direction[0])))
    return f"rotate([0, 90, {_fmt_num(round(ang, 6))}]) "


def _openscad_side_cuts(model: ResolvedModel) -> list[str]:
    """Cuts through one face of an extruded section (`ir.SideCut`), as OpenSCAD tool bodies."""
    out: list[str] = []
    for solid in side_cut_solids(model):
        prism = solid.get("prism")
        if prism is not None:
            (ox, oy, oz) = prism["origin"]
            u, v, n = prism["axes"]
            su, sv, sn = prism["size"]
            f = lambda x: _fmt_num(round(float(x), 6))  # noqa: E731
            m = (f"[[{f(u[0])}, {f(v[0])}, {f(n[0])}, {f(ox)}], [{f(u[1])}, {f(v[1])}, {f(n[1])}, {f(oy)}], "
                 f"[{f(u[2])}, {f(v[2])}, {f(n[2])}, {f(oz)}], [0, 0, 0, 1]]")
            out.append(f"  multmatrix({m}) cube([{f(su)}, {f(sv)}, {f(sn)}]);")
            continue
        cyl = solid["cyl"]
        rot = _cylinder_rotation(cyl["dir"])
        px, py, pz = (_fmt_num(round(v, 4)) for v in cyl["p"])
        tool = (
            f"translate([{px}, {py}, {pz}]) {rot}"
            f"cylinder(h={_fmt_num(round(cyl['h'], 4))}, r={_fmt_num(round(cyl['r'], 4))}, $fn=96);"
        )
        box = solid["box"]
        if box is None:
            out.append(f"  {tool}")
            continue
        x0, y0, z0, x1, y1, z1 = (round(v, 4) for v in box)
        out.append(
            "  difference() { "
            f"translate([{_fmt_num(x0)}, {_fmt_num(y0)}, {_fmt_num(z0)}]) "
            f"cube([{_fmt_num(round(x1 - x0, 4))}, {_fmt_num(round(y1 - y0, 4))}, {_fmt_num(round(z1 - z0, 4))}]); "
            f"{tool} }}"
        )
    return out


def _compose(plan: OpPlan, op_names: list[str], cut_bodies: list[str]) -> list[str]:
    """The boolean chain: union(base, adds…) minus (cuts…, holes, cutouts, features).

    Called ONLY when the document has more than one op. A v1 part still takes the
    original ``part();`` / ``difference() { part(); … }`` lines verbatim, which is what
    keeps the existing goldens byte-identical rather than merely equivalent.
    """
    add_names = op_names[: len(plan.adds)]
    cut_names = op_names[len(plan.adds):]
    out: list[str] = []
    solid = ["  part();"] + [f"  {name}();" for name in add_names]
    if not cut_names and not cut_bodies:
        if len(solid) == 1:
            return ["part();"]
        return ["union() {", *solid, "}"]
    out.append("difference() {")
    if len(solid) == 1:
        out.append("  part();")
    else:
        out.append("  union() {")
        out.extend(f"  {line}" for line in solid)
        out.append("  }")
    out.extend(f"  {name}();" for name in cut_names)
    out.extend(cut_bodies)
    out.append("}")
    return out


def _var_name(prefix: str, eid: str) -> str:
    safe = "".join(c if c.isalnum() else "_" for c in eid)
    return f"{prefix}_{safe}"


def _fmt_num(value: float) -> str:
    if value == int(value):
        return str(int(value))
    return str(value)


def _through_h_expr(model: ResolvedModel, base_ehn: str) -> str:
    """Pierce every body. A cylinder as tall as the first plate stops inside a thicker
    second page and the hole vanishes in the preview."""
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
        return f"{base_ehn}+2"
    return f"max({base_ehn}, {', '.join(extras)})+2"


def emit_openscad(ir: SketchIR, *, preview_fn: int = 32) -> str:
    """Generate parametric OpenSCAD source from SketchIR."""
    # A formed part is its section extruded along its length (`sheet_form.normalize_formed`).
    ir = normalize_formed(ir)
    model = resolve(ir)
    lines: list[str] = [
        "// FACTORY generated OpenSCAD — edit variables below and re-render",
        f"// units: {model.units}",
        f"$fn = {preview_fn};",
        "",
    ]

    loft = next((op for op in ir.ops if op.kind == "loft"), None)
    if loft is not None:
        bottom = next((r for r in model.rects if r.id == loft.profile), None)
        top = next((r for r in model.rects if r.id == loft.top_profile), None)
        if bottom and top:
            lines.extend(
                [
                    f"bw={_fmt_num(bottom.width)}; bd={_fmt_num(bottom.height)};",
                    f"tw={_fmt_num(top.width)}; td={_fmt_num(top.height)};",
                    f"h={_fmt_num(loft.height)}; t={_fmt_num(loft.thickness)};",
                    "difference() {",
                    "  hull() { cube([bw,bd,0.1],center=true); translate([0,0,h]) cube([tw,td,0.1],center=true); }",
                    "  translate([0,0,t]) hull() {",
                    "    cube([bw-2*t,bd-2*t,0.1],center=true);",
                    "    translate([0,0,h]) cube([tw-2*t,td-2*t,0.1],center=true);",
                    "  }",
                    "}",
                ]
            )
            return "\n".join(lines) + "\n"

    tray = next((op for op in ir.ops if op.kind == "sheet_tray"), None)
    if tray is not None:
        base = next((r for r in model.rects if r.id == tray.profile), None)
        if base:
            body = [
                f"  translate([{_fmt_num(base.x)}, {_fmt_num(base.y)}, 0]) union() {{",
                "    cube([w,d,t],center=false);",
                "    cube([w,t,wall],center=false);",
                "    translate([0,d-t,0]) cube([w,t,wall],center=false);",
                "    cube([t,d,wall],center=false);",
                "    translate([w-t,0,0]) cube([t,d,wall],center=false);",
                "  }",
            ]
            # The tray's BOTTOM is the plan view: its holes and windows go through it. The
            # five-cube tray returned before any of them was cut.
            cuts = [
                f"  translate([{_fmt_num(h.cx)}, {_fmt_num(h.cy)}, -1]) cylinder(h=t+2, d={_fmt_num(h.diameter)});"
                for h in model.holes
            ] + [
                f"  translate([{_fmt_num(c.x)}, {_fmt_num(c.y)}, -1]) cube([{_fmt_num(c.width)}, {_fmt_num(c.height)}, t+2]);"
                for c in model.cutouts
            ] + _openscad_side_cuts(model)
            lines.extend([
                f"w={_fmt_num(base.width)}; d={_fmt_num(base.height)};",
                f"wall={_fmt_num(tray.wall_height)}; t={_fmt_num(tray.thickness)};",
            ])
            if cuts:
                lines.extend(["difference() {", *body, *cuts, "}"])
            else:
                lines.extend(["union() {", *[ln[2:] for ln in body[1:-1]], "}"] if not (base.x or base.y)
                             else body)
            return "\n".join(lines) + "\n"

    var_lines: list[str] = []
    profile_module: str | None = None

    for r in model.rects:
        wn, hn, xn, yn = (
            _var_name("width", r.id),
            _var_name("height", r.id),
            _var_name("x", r.id),
            _var_name("y", r.id),
        )
        var_lines.extend(
            [
                f"{wn} = {_fmt_num(r.width)};  // entity {r.id}",
                f"{hn} = {_fmt_num(r.height)};",
                f"{xn} = {_fmt_num(r.x)};",
                f"{yn} = {_fmt_num(r.y)};",
            ]
        )
        if model.extrude_profile == r.id:
            profile_module = r.id
            lines.extend(var_lines)
            var_lines = []
            lines.append("")
            lines.append(f"module profile_{r.id}() {{")
            lines.append(f"  translate([{xn}, {yn}, 0]) square([{wn}, {hn}], center=false);")
            lines.append("}")
            lines.append("")

    for c in model.circles:
        dn = _var_name("diameter", c.id)
        cxn, cyn = _var_name("cx", c.id), _var_name("cy", c.id)
        var_lines.extend(
            [
                f"{dn} = {_fmt_num(c.diameter)};  // entity {c.id}",
                f"{cxn} = {_fmt_num(c.cx)};",
                f"{cyn} = {_fmt_num(c.cy)};",
            ]
        )
        if model.extrude_profile == c.id:
            profile_module = c.id
            lines.extend(var_lines)
            var_lines = []
            lines.append("")
            lines.append(f"module profile_{c.id}() {{")
            lines.append(f"  translate([{cxn}, {cyn}, 0]) circle(d={dn});")
            lines.append("}")
            lines.append("")

    for p in model.polygons:
        if model.extrude_profile == p.id:
            profile_module = p.id
            pts = ", ".join(f"[{_fmt_num(x)}, {_fmt_num(y)}]" for x, y in p.points)
            lines.append(f"module profile_{p.id}() {{")
            lines.append(f"  polygon(points=[{pts}]);")
            lines.append("}")
            lines.append("")

    # §4.1 — a v2 edge loop, already flattened by resolve(). It reaches OpenSCAD as a
    # polygon because OpenSCAD has no arcs; the STEP lane keeps the arc as an arc
    # (emit_cadquery), so the manufacturing truth is never the tessellation.
    for pth in model.paths:
        if model.extrude_profile == pth.id:
            profile_module = pth.id
            pts = ", ".join(f"[{_fmt_num(x)}, {_fmt_num(y)}]" for x, y in pth.points)
            lines.append(f"module profile_{pth.id}() {{")
            lines.append(f"  polygon(points=[{pts}]);")
            lines.append("}")
            lines.append("")

    if var_lines:
        lines.extend(var_lines)
        lines.append("")

    if model.holes:
        lines.append("// holes")
        for h in model.holes:
            hn = _var_name("hole_d", h.id)
            cxn, cyn = _var_name("hcx", h.id), _var_name("hcy", h.id)
            lines.extend(
                [
                    f"{hn} = {_fmt_num(h.diameter)};  // hole {h.id}",
                    f"{cxn} = {_fmt_num(h.cx)};",
                    f"{cyn} = {_fmt_num(h.cy)};",
                ]
            )
        lines.append("")

    if model.cutouts:
        lines.append("// rectangular cutouts")
        for c in model.cutouts:
            cwn = _var_name("cut_w", c.id)
            chn = _var_name("cut_h", c.id)
            cxn, cyn = _var_name("cut_x", c.id), _var_name("cut_y", c.id)
            lines.extend(
                [
                    f"{cwn} = {_fmt_num(c.width)};  // cutout {c.id}",
                    f"{chn} = {_fmt_num(c.height)};",
                    f"{cxn} = {_fmt_num(c.x)};",
                    f"{cyn} = {_fmt_num(c.y)};",
                ]
            )
        lines.append("")

    # §4.3 — split the ordered op list into base / adds / cuts. For a v1 document
    # this is (base, (), ()) and every branch below runs exactly as it did before.
    plan = plan_ops(model, emitter="openscad")

    if model.revolve_profile and model.revolve_angle is not None:
        pid = model.revolve_profile
        poly = next((p for p in model.polygons if p.id == pid), None)
        # §4.1 — a path half-profile (a stepped shaft) revolves too. It reaches
        # OpenSCAD flattened, because OpenSCAD has no arcs; the STEP lane keeps the
        # shoulder fillets as arcs.
        rpath = next((p for p in model.paths if p.id == pid), None)
        points = poly.points if poly is not None else (rpath.points if rpath else None)
        if points is None:
            raise UnsupportedOp(
                "openscad",
                "revolve",
                f"profile {pid!r} is neither a polygon nor a path — a revolve needs a "
                "half-profile",
            )
        pts = ", ".join(f"[{_fmt_num(x)}, {_fmt_num(y)}]" for x, y in points)
        ang = _fmt_num(model.revolve_angle)
        lines.append("module part() {")
        lines.append(f"  rotate_extrude(angle={ang}) polygon(points=[{pts}]);")
        lines.append("}")
        lines.append("")
        if plan.is_single_op:
            lines.append("part();")
        else:
            op_names = _emit_op_modules(lines, model, plan)
            lines.extend(_compose(plan, op_names, cut_bodies=[]))
        return "\n".join(lines) + "\n"

    if model.extrude_profile and model.extrude_height is not None:
        pid = model.extrude_profile
        hn = _var_name("extrude_h", pid)
        height_note = (
            "preview thin solid (2D sketch → 3D viewer)"
            if model.preview_solidified
            else "extrude height"
        )
        lines.append(f"{hn} = {_fmt_num(model.extrude_height)};  // {height_note}")
        lines.append("")
        if profile_module is None:
            # Fallback: first rect
            if model.rects:
                r = model.rects[0]
                wn, hn2, xn, yn = (
                    _var_name("width", r.id),
                    _var_name("height", r.id),
                    _var_name("x", r.id),
                    _var_name("y", r.id),
                )
                lines.append(f"module profile_{pid}() {{")
                lines.append(f"  translate([{xn}, {yn}, 0]) square([{wn}, {hn2}], center=false);")
                lines.append("}")
                lines.append("")
                profile_module = pid
        lines.append("module part() {")
        lines.append(f"  linear_extrude(height={hn}) profile_{pid}();")
        lines.append("}")
        lines.append("")
        realized_sf = [sf for sf in model.semantic_features if getattr(sf, "realized", False)]
        extrude_hn = _var_name("extrude_h", pid)
        hole_h = f"{extrude_hn}+2" if plan.is_single_op else _through_h_expr(model, extrude_hn)
        cut_bodies: list[str] = []
        for h in model.holes:
            hdn = _var_name("hole_d", h.id)
            cxn, cyn = _var_name("hcx", h.id), _var_name("hcy", h.id)
            cut_bodies.append(
                f"  translate([{cxn}, {cyn}, -1]) cylinder(h={hole_h}, d={hdn}, center=false);"
            )
        for c in model.cutouts:
            cwn = _var_name("cut_w", c.id)
            chn = _var_name("cut_h", c.id)
            cxn, cyn = _var_name("cut_x", c.id), _var_name("cut_y", c.id)
            cut_bodies.append(
                f"  translate([{cxn}, {cyn}, -1]) cube([{cwn}, {chn}, {hole_h}], center=false);"
            )
        _openscad_semantic_features(cut_bodies, realized_sf, extrude_hn)
        cut_bodies.extend(_openscad_side_cuts(model))

        if plan.is_single_op:
            # The v1 path, unchanged — the existing goldens are byte-identical here.
            if cut_bodies:
                lines.append("difference() {")
                lines.append("  part();")
                lines.extend(cut_bodies)
                lines.append("}")
            else:
                lines.append("part();")
        else:
            op_names = _emit_op_modules(lines, model, plan)
            lines.extend(_compose(plan, op_names, cut_bodies))
    else:
        # 2D only
        if profile_module:
            lines.append(f"profile_{profile_module}();")
        elif model.circles:
            c = model.circles[0]
            dn = _var_name("diameter", c.id)
            cxn, cyn = _var_name("cx", c.id), _var_name("cy", c.id)
            if f"{dn} =" not in "\n".join(lines):
                lines.extend(
                    [
                        f"{dn} = {_fmt_num(c.diameter)};  // entity {c.id}",
                        f"{cxn} = {_fmt_num(c.cx)};",
                        f"{cyn} = {_fmt_num(c.cy)};",
                        "",
                    ]
                )
            lines.append(f"translate([{cxn}, {cyn}, 0]) circle(d={dn});")
        elif model.polygons:
            p = model.polygons[0]
            pts = ", ".join(f"[{_fmt_num(x)}, {_fmt_num(y)}]" for x, y in p.points)
            lines.append(f"polygon(points=[{pts}]);")
        elif model.rects:
            r = model.rects[0]
            wn, hn, xn, yn = (
                _var_name("width", r.id),
                _var_name("height", r.id),
                _var_name("x", r.id),
                _var_name("y", r.id),
            )
            if f"{wn} =" not in "\n".join(lines):
                lines.extend([f"{wn} = {_fmt_num(r.width)};", f"{hn} = {_fmt_num(r.height)};", f"{xn} = {_fmt_num(r.x)};", f"{yn} = {_fmt_num(r.y)};", ""])
            if model.holes:
                lines.append("difference() {")
                lines.append(f"  translate([{xn}, {yn}, 0]) square([{wn}, {hn}], center=false);")
                for h in model.holes:
                    hdn = _var_name("hole_d", h.id)
                    cxn, cyn = _var_name("hcx", h.id), _var_name("hcy", h.id)
                    lines.append(f"  translate([{cxn}, {cyn}, 0]) circle(d={hdn});")
                lines.append("}")
            else:
                lines.append(f"translate([{xn}, {yn}, 0]) square([{wn}, {hn}], center=false);")

    return "\n".join(lines) + "\n"
