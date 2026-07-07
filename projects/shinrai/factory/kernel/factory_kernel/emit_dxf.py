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


def emit_dxf(ir: SketchIR, *, layer_profile: str = "PROFILE", layer_holes: str = "HOLES") -> str:
    """Generate a 2D DXF of the plate profile, holes, and rectangular cutouts."""
    model = resolve(ir)
    entities: list[str] = []

    profile_rect = None
    if model.extrude_profile:
        profile_rect = next((r for r in model.rects if r.id == model.extrude_profile), None)
    if profile_rect is None and model.rects:
        profile_rect = model.rects[0]

    if profile_rect:
        entities.append(
            _lwpolyline_rect(profile_rect.x, profile_rect.y, profile_rect.width, profile_rect.height, layer_profile)
        )
    elif model.circles:
        c = model.circles[0]
        entities.append(_circle(c.cx, c.cy, c.diameter, layer_profile))

    for h in model.holes:
        entities.append(_circle(h.cx, h.cy, h.diameter, layer_holes))

    for cut in model.cutouts:
        entities.append(_lwpolyline_rect(cut.x, cut.y, cut.width, cut.height, layer_holes))

    for p in model.polygons:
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
        + _dxf_pair(70, 2)
        + _dxf_pair(0, "LAYER")
        + _dxf_pair(2, layer_profile)
        + _dxf_pair(70, 0)
        + _dxf_pair(62, 7)
        + _dxf_pair(0, "LAYER")
        + _dxf_pair(2, layer_holes)
        + _dxf_pair(70, 0)
        + _dxf_pair(62, 1)
        + _dxf_pair(0, "ENDTAB"),
    )
    ents = _dxf_section("ENTITIES", "".join(entities))
    return header + tables + ents + _dxf_pair(0, "EOF")
