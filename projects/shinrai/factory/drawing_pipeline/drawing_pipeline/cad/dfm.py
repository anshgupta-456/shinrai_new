"""Stage 8 DFM. Versioned rules. Named findings. Silent on a clean part.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

VERSION = "2026-09-18"


def dfm(job=None, ir=None, cad=None, package=None, **_k):
    blob = job or {}
    ir_body = ir or blob.get("ir") or blob
    cad_body = cad or blob.get("cad") or {}
    thickness = float((cad_body.get("sheetmetal") or {}).get("thickness_mm") or 0.0)
    feats = tuple(ir_body.get("features") or ())
    findings = tuple(row for fn in RULES for row in fn(feats, thickness, cad_body))
    return {"findings": findings, "status": "proposed", "version": VERSION}


def _hole_dia(feats, thickness, _cad):
    holes = tuple(item for item in feats if item.get("feature_type") in {"hole", "hole_pattern", "thread"})
    return tuple(
        {
            "code": "hole_smaller_than_material",
            "feature_id": item.get("id"),
            "diameter_mm": float((item.get("params") or {}).get("diameter_mm") or 0.0),
            "thickness_mm": thickness,
        }
        for item in holes
        if thickness > 0
        and float((item.get("params") or {}).get("diameter_mm") or 0.0) > 0
        and float((item.get("params") or {}).get("diameter_mm") or 0.0) < thickness
    )


def _hole_edge(feats, thickness, _cad):
    outlines = tuple(item for item in feats if item.get("feature_type") == "outline")
    params = {True: lambda: outlines[0].get("params") or {}, False: lambda: {}}[len(outlines) > 0]()
    width = float(params.get("width_mm") or 0.0)
    height = float(params.get("height_mm") or 0.0)
    need = 2.0 * thickness
    holes = tuple(item for item in feats if item.get("feature_type") in {"hole", "thread"} and item.get("center"))
    return tuple(
        {"code": "hole_to_edge", "feature_id": item.get("id"), "distance_mm": dist, "need_mm": need}
        for item in holes
        for dist in (_edge(item["center"], width, height),)
        if width > 0 and height > 0 and thickness > 0 and dist < need
    )


def _edge(center, width, height):
    x, y = float(center[0]), float(center[1])
    return min(x, y, width - x, height - y)


def _hole_bend(feats, thickness, cad):
    bends = tuple(
        item
        for item in ((cad.get("sheetmetal") or {}).get("bends") or ())
        if item.get("position_mm") is not None
    )
    holes = tuple(
        item
        for item in feats
        if item.get("feature_type") in {"hole", "thread", "slot"} and _anchor_x(item) is not None
    )
    return tuple(
        {
            "code": "hole_to_bend",
            "feature_id": hole.get("id"),
            "distance_mm": dist,
            "need_mm": need,
        }
        for bend in bends
        for hole in holes
        for radius in (float(bend.get("radius_mm") or thickness),)
        for need in (2.5 * thickness + radius,)
        for dist in (abs(_anchor_x(hole) - float(bend["position_mm"])),)
        if thickness > 0 and dist < need
    )


def _anchor_x(item):
    center = item.get("center")
    params = item.get("params") or {}
    from_c = {True: lambda: float(center[0]), False: lambda: None}[center is not None]()
    from_o = {True: lambda: float(params["offset_x_mm"]), False: lambda: None}[params.get("offset_x_mm") is not None]()
    return {True: lambda: from_c, False: lambda: from_o}[from_c is not None]()


def _flange(_feats, thickness, cad):
    sm = cad.get("sheetmetal") or {}
    bends = tuple(sm.get("bends") or ())
    radius = {True: lambda: float(bends[0].get("radius_mm") or 0.0), False: lambda: 0.0}[len(bends) > 0]()
    need = 4.0 * thickness + radius
    flanges = tuple(sm.get("flanges_mm") or ())
    return tuple(
        {"code": "minimum_flange_length", "length_mm": length, "need_mm": need}
        for length in flanges
        if thickness > 0 and length < need
    )


def _bend_r(feats, thickness, cad):
    bends = tuple((cad.get("sheetmetal") or {}).get("bends") or ())
    return tuple(
        {
            "code": "minimum_inside_bend_radius",
            "radius_mm": float(item.get("radius_mm") or 0.0),
            "thickness_mm": thickness,
        }
        for item in bends
        if thickness > 0 and float(item.get("radius_mm") or 0.0) > 0 and float(item.get("radius_mm") or 0.0) < thickness
    )


def _slot(feats, thickness, _cad):
    slots = tuple(item for item in feats if item.get("feature_type") == "slot")
    return tuple(
        {
            "code": "minimum_slot_width",
            "feature_id": item.get("id"),
            "width_mm": float((item.get("params") or {}).get("height_mm") or (item.get("params") or {}).get("width_mm") or 0.0),
            "thickness_mm": thickness,
        }
        for item in slots
        if thickness > 0
        and float((item.get("params") or {}).get("height_mm") or (item.get("params") or {}).get("width_mm") or 0.0) > 0
        and float((item.get("params") or {}).get("height_mm") or (item.get("params") or {}).get("width_mm") or 0.0) < thickness
    )


def _relief(feats, thickness, cad):
    bends = tuple(
        item
        for item in ((cad.get("sheetmetal") or {}).get("bends") or ())
        if item.get("position_mm") is not None
    )
    cuts = tuple(item for item in feats if item.get("feature_type") in {"slot", "cutout"})
    reliefs = tuple(item for item in feats if item.get("feature_type") in RELIEF_TYPES)
    return tuple(
        {
            "code": "bend_relief",
            "feature_id": cut.get("id"),
            "need_mm": thickness,
            "position_mm": float(bend["position_mm"]),
        }
        for bend in bends
        for cut in cuts
        if thickness > 0 and _crosses(cut, float(bend["position_mm"])) and not _has_relief(reliefs, float(bend["position_mm"]), thickness)
    )


def _crosses(item, position):
    params = item.get("params") or {}
    x = float(params.get("offset_x_mm") or 0.0)
    half = float(params.get("width_mm") or 0.0) / 2.0
    return abs(x - position) <= half


def _has_relief(reliefs, position, thickness):
    hits = tuple(
        item
        for item in reliefs
        if abs(float((item.get("params") or {}).get("offset_x_mm") or 0.0) - position) <= thickness
        and float((item.get("params") or {}).get("width_mm") or 0.0) >= thickness
    )
    return len(hits) > 0


RELIEF_TYPES = frozenset({"bend_relief", "relief", "notch", "semicircular_notch"})


RULES = (_hole_dia, _hole_edge, _hole_bend, _flange, _bend_r, _slot, _relief)
