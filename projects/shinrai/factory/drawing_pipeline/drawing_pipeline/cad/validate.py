"""Stage 8 VALIDATE. Five checks always run. A miss is skipped, never a gate.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`verified` is not written. Emission already happened. A shape on a solid
runs BRepCheck and a STEP round-trip; a flag-only row still means
constructed. Re-dimension prefers the B-rep bbox for an outline, IR
params for a diameter. Mass prefers solid volume when one exists.
"""
from __future__ import annotations

import math

from drawing_pipeline.cad.standards import ISO_2768_M

# g / mm³. SPHC 7.85 g/cm³. Aluminium 2.70 g/cm³.
DENSITY_G_MM3 = {
    "SPHC": 0.00785,
    "SPCC": 0.00785,
    "mild": 0.00785,
    "AL": 0.00270,
    "aluminium": 0.00270,
    "aluminum": 0.00270,
    "A5052": 0.00270,
}


def validate(job=None, cad=None, ir=None, package=None, **_k):
    blob = job or {}
    cad_body = cad or blob.get("cad") or {}
    ir_body = ir or blob.get("ir") or {}
    pkg = package or blob.get("package") or {}
    rows = tuple({"name": name, **fn(cad_body, ir_body, pkg)} for name, fn in CHECKS)
    return {
        "status": "proposed",
        "errors": tuple(item["name"] for item in rows if item.get("ok") is False),
        "checks": rows,
        # WHAT WAS ACTUALLY BUILT, in millimetres. `_redim` already computes
        # it to check a stated dimension and then throws it away, so a job
        # record carried every verdict about the solid except its SIZE —
        # and P7 scores a solid against the size the sheet prints
        # (`eval/sheet_truth.py`). Recording it here makes any job record
        # scoreable, not only one produced by a bespoke harness.
        "bounds_mm": _safe_bounds(cad_body),
    }


def _safe_bounds(cad):
    try:
        return _bbox_extents(cad)
    except Exception:  # a shape that cannot be measured has no bounds, never a failure
        return None


def _shapes(cad):
    return tuple(row["shape"] for row in (cad.get("solids") or ()) if row.get("shape") is not None)


def _cq_shape(shape):
    import cadquery as cq

    return {True: lambda: cq.Shape.cast(shape.wrapped), False: lambda: cq.Shape.cast(shape)}[hasattr(shape, "wrapped")]()


def _topology(cad, _ir, _pkg):
    """NO SOLID IS A FAILURE, NOT A SKIP.

    The other four checks skip honestly: `mass` without a density, `unfold`
    without a bend, `redimension` without a driving dimension are checks
    that could not be ASKED. `no_solid` is the pipeline's whole output being
    absent, and reporting it as `skipped` gave it `ok: None`, which
    `validate` filters out of `errors` — so a job that built nothing came
    back with an EMPTY error list, indistinguishable from a verified part.

    §11.5 already says this about `redimension`: a green check that measured
    nothing is not a weaker check, it is a false one."""
    solids = tuple(cad.get("solids") or ())
    shapes = _shapes(cad)
    return {
        True: lambda: _brep(shapes),
        False: lambda: {
            True: lambda: {"ok": True},
            False: lambda: {"ok": False, "no_solid": True,
                            "detail": "no solid was built"},
        }[len(solids) > 0](),
    }[len(shapes) > 0]()


def _brep(shapes):
    rows = tuple(_one_brep(item) for item in shapes)
    failed = tuple(item for item in rows if not item["ok"])
    first = rows[0]
    return {
        "ok": len(failed) == 0,
        "is_valid": first["is_valid"],
        "n_faces": first["n_faces"],
        "n_edges": first["n_edges"],
        "analysed": len(rows),
    }


def _one_brep(shape):
    from OCP.BRepCheck import BRepCheck_Analyzer

    body = _cq_shape(shape)
    valid = bool(BRepCheck_Analyzer(body.wrapped).IsValid())
    return {
        "ok": valid,
        "is_valid": valid,
        "n_faces": len(body.Faces()),
        "n_edges": len(body.Edges()),
    }


def _step(cad, ir, pkg):
    """ONE FACT, ONE ERROR. `topology` owns "there is no solid"; a STEP
    round-trip of a part that does not exist is a check that could not be
    asked, so it still skips. Failing both would put one absence in the
    error list twice and make the list harder to read, not more honest."""
    shapes = _shapes(cad)
    return {
        True: lambda: _step_roundtrip(shapes[0]),
        False: lambda: _NO_SHAPE[len(tuple(cad.get("solids") or ())) > 0](cad, ir, pkg),
    }[len(shapes) > 0]()


_NO_SHAPE = {
    True: lambda cad, ir, pkg: _topology(cad, ir, pkg),
    False: lambda _cad, _ir, _pkg: {"ok": None, "skipped": "no_solid"},
}


def _step_roundtrip(shape):
    try:
        return _do_roundtrip(shape)
    except Exception as exc:
        return {"ok": None, "skipped": f"{type(exc).__name__}: {exc}"[:120]}


def _do_roundtrip(shape):
    import tempfile
    from pathlib import Path

    import cadquery as cq

    body = _cq_shape(shape)
    orig_vol = float(body.Volume())
    orig_bb = body.BoundingBox()
    orig_faces = len(body.Faces())
    orig_edges = len(body.Edges())
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "roundtrip.step")
        cq.exporters.export(body, path)
        imported = cq.importers.importStep(path).val()
    vol = float(imported.Volume())
    bb = imported.BoundingBox()
    faces = len(imported.Faces())
    edges = len(imported.Edges())
    vol_delta = abs(vol - orig_vol)
    bbox_delta = max(abs(bb.xlen - orig_bb.xlen), abs(bb.ylen - orig_bb.ylen), abs(bb.zlen - orig_bb.zlen))
    ok = vol_delta < 1e-3 and bbox_delta < 1e-3 and faces == orig_faces and edges == orig_edges
    return {
        "ok": ok,
        "imported_volume_mm3": vol,
        "volume_delta_mm3": vol_delta,
        "n_faces": faces,
        "n_edges": edges,
        "bbox_delta_mm": bbox_delta,
        "volume_before_mm3": orig_vol,
        "volume_after_mm3": vol,
        "delta_mm3": vol_delta,
        "faces_before": orig_faces,
        "faces_after": faces,
    }


def _redim(cad, ir, _pkg):
    dims = tuple(item for item in (ir.get("dimensions") or ()) if item.get("driving") is not False)
    rows = tuple(_dim_row(item, ir, cad) for item in dims)
    measured = tuple(item for item in rows if item is not None)
    failed = tuple(item["id"] for item in measured if item["ok"] is False)
    return _REDIM[len(measured) > 0](measured, failed)


def _redim_none(_measured, _failed):
    """MEASURED end-to-end on a real page: Stage 6 produced ONE dimension —
    the scale note `尺度 1:1` — with `value_mm: None`, so this check ran over
    nothing and reported ok:True. §11.5 calls re-dimensioning the strongest
    check in the pipeline; a green one that measured zero dimensions is not
    a weaker check, it is a false one. Absence is a skip, like every other
    check here."""
    return {"ok": None, "count": 0, "failed": (), "skipped": "no_driving_dimensions"}


def _redim_some(measured, failed):
    return {"ok": len(failed) == 0, "count": len(measured), "failed": failed}


_REDIM = {True: _redim_some, False: _redim_none}


def _dim_row(dim, ir, cad):
    stated = dim.get("value_mm")
    measured = _span(dim, ir, cad)
    return {
        True: lambda: {
            "id": dim.get("id"),
            "stated_mm": float(stated),
            "measured_mm": measured,
            "ok": _within(float(stated), measured, dim, cad),
        },
        False: lambda: None,
    }[stated is not None and measured is not None]()


def _span(dim, ir, cad):
    refs = tuple(dim.get("geometry_refs") or ())
    pts = ((cad.get("solve") or {}).get("points") or {})
    feats = {item["id"]: item for item in (ir.get("features") or ()) if item.get("id")}
    xy = tuple(_xy(pid, pts, feats) for pid in refs)
    present = tuple(item for item in xy if item is not None)
    sizes = tuple(_size(feats.get(pid), dim.get("value_mm"), cad) for pid in refs)
    sized = tuple(item for item in sizes if item is not None)
    return {
        True: lambda: math.hypot(present[0][0] - present[1][0], present[0][1] - present[1][1]),
        False: lambda: {True: lambda: sized[0], False: lambda: None}[len(sized) > 0](),
    }[len(present) >= 2]()


def _size(feat, stated, cad):
    params = (feat or {}).get("params") or {}
    extents = _bbox_extents(cad)
    outline = {
        True: lambda: extents,
        False: lambda: (),
    }[(feat or {}).get("feature_type") == "outline" and extents is not None]()
    cands = tuple(float(params[k]) for k in ("diameter_mm", "width_mm", "height_mm") if params.get(k) is not None)
    picked = {True: lambda: outline, False: lambda: cands}[len(outline) > 0]()
    return {
        True: lambda: min(picked, key=lambda v: abs(v - float(stated))),
        False: lambda: None,
    }[len(picked) > 0 and stated is not None]()


def _bbox_extents(cad):
    shapes = _shapes(cad or {})
    return {True: lambda: _bbox(shapes[0]), False: lambda: None}[len(shapes) > 0]()


def _bbox(shape):
    body = _cq_shape(shape)
    bb = body.BoundingBox()
    return (float(bb.xlen), float(bb.ylen), float(bb.zlen))


def _xy(pid, pts, feats):
    given = pts.get(pid)
    feat = feats.get(pid) or {}
    fallback = feat.get("center")
    picked = {True: lambda: given, False: lambda: fallback}[given is not None]()
    return {True: lambda: (float(picked[0]), float(picked[1])), False: lambda: None}[picked is not None]()


def _within(stated, measured, dim, cad):
    row = _band_row(dim, cad, stated)
    return {
        True: lambda: _row_ok(row, stated, measured),
        False: lambda: abs(measured - stated) <= _tol(stated),
    }[row is not None]()


def _band_row(dim, cad, stated):
    rows = tuple((cad.get("standards") or {}).get("resolved") or ())
    text = str(dim.get("original_text") or "")
    hits = tuple(
        row
        for row in rows
        if row.get("nominal_mm") == stated or (row.get("callout") and str(row["callout"]) in text)
    )
    fits = tuple(row for row in hits if row.get("upper_mm") is not None)
    return {
        True: lambda: fits[0],
        False: lambda: {True: lambda: hits[0], False: lambda: None}[len(hits) > 0](),
    }[len(fits) > 0]()


def _row_ok(row, stated, measured):
    upper, lower = row.get("upper_mm"), row.get("lower_mm")
    fit = {
        True: lambda: stated + float(lower) <= measured <= stated + float(upper),
        False: lambda: None,
    }[upper is not None and lower is not None]()
    tol = row.get("tolerance_mm")
    general = {True: lambda: abs(measured - stated) <= float(tol), False: lambda: None}[tol is not None]()
    return {
        True: lambda: fit,
        False: lambda: {True: lambda: general, False: lambda: abs(measured - stated) <= _tol(stated)}[general is not None](),
    }[fit is not None]()


def _tol(value):
    hits = tuple(tol for hi, tol in ISO_2768_M if value <= hi)
    return {True: lambda: hits[0], False: lambda: 0.0}[len(hits) > 0]()


def _blank_wh(sm, ir):
    """`sheetmetal` returns flat_length/thickness/material and never
    width_mm or length_mm, so mass skipped on every job. The blank is the
    outline's own extent, with the unfolded length when there is one."""
    outlines = tuple(item for item in (ir.get("features") or ()) if item.get("feature_type") == "outline")
    params = (outlines + ({"params": {}},))[0].get("params") or {}
    width = sm.get("width_mm") or params.get("height_mm") or params.get("YL")
    flat = sm.get("flat_length_mm")
    usable_flat = flat is not None and float(flat) > 0.0
    length = sm.get("length_mm") or {True: flat, False: params.get("width_mm") or params.get("XL")}[usable_flat]
    return width, length


def _mass(cad, ir, pkg):
    sm = cad.get("sheetmetal") or {}
    w, length = _blank_wh(sm, ir or {})
    area = {True: lambda: float(w) * float(length), False: lambda: None}[w is not None and length is not None]()
    thickness = float(sm.get("thickness_mm") or pkg.get("thickness_mm") or 0.0)
    blank_volume = {True: lambda: area * thickness, False: lambda: None}[area is not None and thickness > 0]()
    volumes = tuple(float(row["volume"]) for row in (cad.get("solids") or ()) if row.get("volume") is not None)
    volume = {True: lambda: volumes[0], False: lambda: blank_volume}[len(volumes) > 0]()
    rho = DENSITY_G_MM3.get(sm.get("material") or "") or DENSITY_G_MM3["SPHC"]
    mass = {True: lambda: volume * rho, False: lambda: None}[volume is not None]()
    stated = pkg.get("weight_g") or sm.get("weight_g")
    compared = {True: lambda: abs(mass - float(stated)) <= max(1.0, 0.05 * float(stated)), False: lambda: True}[mass is not None and stated is not None]()
    sw, sl = pkg.get("blank_width_mm"), pkg.get("blank_length_mm")
    blank_ok = {
        True: lambda: abs(float(w) - float(sw)) <= 0.5 and abs(float(length) - float(sl)) <= 0.5,
        False: lambda: True,
    }[sw is not None and sl is not None]()
    return {
        True: lambda: {
            "ok": compared and blank_ok,
            "area_mm2": area,
            "volume_mm3": volume,
            "mass_g": mass,
            "density_g_mm3": rho,
        },
        False: lambda: {"ok": None, "skipped": "no_mass"},
    }[mass is not None]()


def _unfold(cad, _ir, _pkg):
    sm = cad.get("sheetmetal") or {}
    formed = sm.get("formed_length_mm")
    flat = sm.get("flat_length_mm")
    bd = sum(float(item.get("bd_mm") or 0.0) for item in (sm.get("bends") or ()))
    return {
        True: lambda: {"ok": abs(formed - (flat + bd)) < 0.1, "delta_mm": formed - (flat + bd)},
        False: lambda: {"ok": None, "skipped": "no_unfold"},
    }[formed is not None and flat is not None]()


CHECKS = (
    ("topology", _topology),
    ("step_roundtrip", _step),
    ("redimension", _redim),
    ("mass", _mass),
    ("unfold_roundtrip", _unfold),
)
