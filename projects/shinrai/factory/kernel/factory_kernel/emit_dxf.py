"""Deterministic DXF emitter — 2D profile for sheet-metal / laser CAM.

Writes minimal ASCII DXF (R12-compatible entities) from the resolved top profile.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

from factory_kernel.ir import SketchIR
from factory_kernel.resolve import resolve


def _dxf_pair(code: int, value: str | int | float) -> str:
    return f"{code}\n{value}\n"


def _dxf_section(name: str, body: str) -> str:
    return _dxf_pair(0, "SECTION") + _dxf_pair(2, name) + body + _dxf_pair(0, "ENDSEC")


def _lwpolyline_rect(x: float, y: float, w: float, h: float, layer: str = "0") -> str:
    pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    out = _dxf_pair(0, "LWPOLYLINE") + _dxf_pair(8, layer) + _dxf_pair(90, len(pts)) + _dxf_pair(70, 1)
    for px, py in pts:
        out += _dxf_pair(10, px) + _dxf_pair(20, py)
    return out


def _circle(cx: float, cy: float, diameter: float, layer: str = "HOLES") -> str:
    r = diameter / 2.0
    return (
        _dxf_pair(0, "CIRCLE")
        + _dxf_pair(8, layer)
        + _dxf_pair(10, cx)
        + _dxf_pair(20, cy)
        + _dxf_pair(40, r)
    )


def _lwpolyline_points(points: list[tuple[float, float]], layer: str, *, closed: bool = True) -> str:
    out = (
        _dxf_pair(0, "LWPOLYLINE")
        + _dxf_pair(8, layer)
        + _dxf_pair(90, len(points))
        + _dxf_pair(70, 1 if closed else 0)
    )
    for px, py in points:
        out += _dxf_pair(10, px) + _dxf_pair(20, py)
    return out


def emit_dxf(ir: SketchIR, *, layer_profile: str = "PROFILE", layer_holes: str = "HOLES") -> str:
    """Generate a 2D DXF of the plate profile, holes, and rectangular cutouts."""
    model = resolve(ir)
    entities: list[str] = []
    bend_layer = "BEND"

    bend = next((op for op in ir.ops if op.kind == "sheet_bend"), None)
    loft = next((op for op in ir.ops if op.kind == "loft"), None)
    tray = next((op for op in ir.ops if op.kind == "sheet_tray"), None)

    flat_done = False
    if bend is not None:
        # THE BLANK OF ANY SECTION. Developed from the same forming record the solid is built
        # from (`sheet_form`), so an L, a channel, a Z or a hat all unfold, every bend gets its
        # line, and every hole through a leg lands on the blank where the leg will be.
        from factory_kernel.sheet_form import (
            aligned_section, developed, flat_position, leg_frames, locate_cut, section_from_op,
        )

        poly = next((p for p in model.polygons if p.id == bend.profile), None)
        found = aligned_section(bend, poly.points) if poly is not None else None
        sec, at = found if found else (section_from_op(bend), None)
        length = float(getattr(bend, "length", None) or model.extrude_height or 0.0)
        if sec is not None and length > 0:
            dev = developed(sec)
            entities.append(_lwpolyline_rect(0, 0, dev["width"], length, layer_profile))
            for line in dev["bend_lines"]:
                entities.append(_lwpolyline_points([(line["at"], 0), (line["at"], length)], bend_layer, closed=False))
            frames = leg_frames(sec, at)
            for cut in getattr(model, "side_cuts", None) or []:
                where = locate_cut(frames, sec.thickness, cut.model_dump() if hasattr(cut, "model_dump") else dict(cut))
                if where is None:
                    continue
                leg, a, z = where
                fx = flat_position(sec, leg, a)
                if cut.kind == "hole":
                    entities.append(_circle(fx, z, float(cut.diameter), layer_holes))
                elif cut.kind == "rect" and cut.size:
                    su, sv = float(cut.size[0]), float(cut.size[1])
                    entities.append(_lwpolyline_rect(fx - su / 2, z - sv / 2, su, sv, layer_holes))
            flat_done = True
    if bend is not None and not flat_done:
        poly = next((p for p in model.polygons if p.id == bend.profile), None)
        xs = [p[0] for p in poly.points] if poly else [0.0, 50.0]
        ys = [p[1] for p in poly.points] if poly else [0.0, 50.0]
        leg_a = float(getattr(bend, "leg_a", None) or (max(xs) - min(xs)))
        leg_b = float(getattr(bend, "leg_b", None) or (max(ys) - min(ys)))
        thickness = float(getattr(bend, "thickness", None) or 2.0)
        radius = float(getattr(bend, "radius", thickness))
        angle = float(getattr(bend, "angle_deg", 90.0))
        length = float(getattr(bend, "length", None) or model.extrude_height or 25.0)
        import math

        bend_allowance = math.radians(angle) * (radius + 0.33 * thickness)
        flat_width = max(thickness, leg_a + leg_b - 2 * (radius + thickness) + bend_allowance)
        bend_x = max(0.0, leg_a - (radius + thickness))
        entities.append(_lwpolyline_rect(0, 0, flat_width, length, layer_profile))
        entities.append(_lwpolyline_points([(bend_x, 0), (bend_x, length)], bend_layer, closed=False))
    elif tray is not None:
        base = next((r for r in model.rects if r.id == tray.profile), None)
        if base:
            w, d, wall = base.width, base.height, float(tray.wall_height)
            entities.append(
                _lwpolyline_points(
                    [
                        (wall, 0), (wall + w, 0), (wall + w, wall),
                        (2 * wall + w, wall), (2 * wall + w, wall + d),
                        (wall + w, wall + d), (wall + w, 2 * wall + d),
                        (wall, 2 * wall + d), (wall, wall + d),
                        (0, wall + d), (0, wall), (wall, wall),
                    ],
                    layer_profile,
                )
            )
            entities.extend(
                [
                    _lwpolyline_points([(wall, wall), (wall + w, wall)], bend_layer, closed=False),
                    _lwpolyline_points([(wall, wall + d), (wall + w, wall + d)], bend_layer, closed=False),
                    _lwpolyline_points([(wall, wall), (wall, wall + d)], bend_layer, closed=False),
                    _lwpolyline_points([(wall + w, wall), (wall + w, wall + d)], bend_layer, closed=False),
                ]
            )
    elif loft is not None:
        bottom = next((r for r in model.rects if r.id == loft.profile), None)
        top = next((r for r in model.rects if r.id == loft.top_profile), None)
        if bottom and top:
            import math

            slant_y = math.hypot(float(loft.height), abs(top.height - bottom.height) / 2)
            slant_x = math.hypot(float(loft.height), abs(top.width - bottom.width) / 2)
            bx, by = bottom.width, bottom.height
            tx, ty = top.width, top.height
            entities.append(_lwpolyline_rect(0, 0, bx, by, layer_profile))
            entities.append(_lwpolyline_points([(0, 0), (bx, 0), ((bx + tx) / 2, -slant_y), ((bx - tx) / 2, -slant_y)], layer_profile))
            entities.append(_lwpolyline_points([(0, by), (bx, by), ((bx + tx) / 2, by + slant_y), ((bx - tx) / 2, by + slant_y)], layer_profile))
            entities.append(_lwpolyline_points([(0, 0), (0, by), (-slant_x, (by + ty) / 2), (-slant_x, (by - ty) / 2)], layer_profile))
            entities.append(_lwpolyline_points([(bx, 0), (bx, by), (bx + slant_x, (by + ty) / 2), (bx + slant_x, (by - ty) / 2)], layer_profile))
            entities.append(_lwpolyline_rect(0, 0, bx, by, bend_layer))

    profile_rect = None
    if model.extrude_profile:
        profile_rect = next((r for r in model.rects if r.id == model.extrude_profile), None)
    if profile_rect is None and model.rects:
        profile_rect = model.rects[0]

    if not (bend or loft or tray) and profile_rect:
        entities.append(
            _lwpolyline_rect(profile_rect.x, profile_rect.y, profile_rect.width, profile_rect.height, layer_profile)
        )
    elif not (bend or loft or tray) and model.circles:
        c = model.circles[0]
        entities.append(_circle(c.cx, c.cy, c.diameter, layer_profile))

    for h in model.holes:
        entities.append(_circle(h.cx, h.cy, h.diameter, layer_holes))

    for cut in model.cutouts:
        entities.append(_lwpolyline_rect(cut.x, cut.y, cut.width, cut.height, layer_holes))

    for p in ([] if (bend or loft or tray) else model.polygons):
        if profile_rect and p.id == profile_rect.id:
            continue
        if len(p.points) >= 3:
            out = _dxf_pair(0, "LWPOLYLINE") + _dxf_pair(8, layer_profile) + _dxf_pair(90, len(p.points)) + _dxf_pair(70, 1)
            for px, py in p.points:
                out += _dxf_pair(10, px) + _dxf_pair(20, py)
            entities.append(out)

    header = _dxf_section("HEADER", _dxf_pair(9, "$ACADVER") + _dxf_pair(1, "AC1009"))
    tables = _dxf_section(
        "TABLES",
        _dxf_pair(0, "TABLE")
        + _dxf_pair(2, "LAYER")
        + _dxf_pair(70, 3)
        + _dxf_pair(0, "LAYER")
        + _dxf_pair(2, layer_profile)
        + _dxf_pair(70, 0)
        + _dxf_pair(62, 7)
        + _dxf_pair(0, "LAYER")
        + _dxf_pair(2, layer_holes)
        + _dxf_pair(70, 0)
        + _dxf_pair(62, 1)
        + _dxf_pair(0, "LAYER")
        + _dxf_pair(2, bend_layer)
        + _dxf_pair(70, 0)
        + _dxf_pair(62, 3)
        + _dxf_pair(0, "ENDTAB"),
    )
    ents = _dxf_section("ENTITIES", "".join(entities))
    return header + tables + ents + _dxf_pair(0, "EOF")
