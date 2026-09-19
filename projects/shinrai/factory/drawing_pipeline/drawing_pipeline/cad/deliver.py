"""Stage 9 DELIVER. cam_records is primary. Missing OCCT / ezdxf is ().

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

§11.7 is explicit that "everything above is emitted PER PART, because the
shop quotes and cuts per part", with a document level above it. Quantity
stays on the document BOM: four identical plates are one row at qty 4.

`parts.json` carries §4.4a's assignment WITH `union_evidence`. Files land
under `parts/<part_id>/` when `out_dir` is set; a missing blob is skipped
rather than written as a zero-byte success.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from drawing_pipeline.cad.cam import cam as cam_fn
from drawing_pipeline.cad.dfm import dfm as dfm_fn
from drawing_pipeline.cad.drawing import drawing as drawing_fn
from drawing_pipeline.cad.dxf import flat_dxf as flat_dxf_fn
from drawing_pipeline.cad.dxf import write as write_dxf_fn
from drawing_pipeline.cad.features import features as features_fn
from drawing_pipeline.cad.nest import nest_step as nest_step_fn
from drawing_pipeline.cad.preview import preview as preview_fn
from drawing_pipeline.cad.sheetmetal import sheetmetal as sheetmetal_fn
from drawing_pipeline.cad.step import model_step as model_step_fn
from drawing_pipeline.cad.stl import model_stl as model_stl_fn


def deliver(job=None, ir=None, package=None, cad=None, out_dir=None, **_k):
    blob = job or {}
    ir_body = ir or blob.get("ir") or blob
    pkg = package or blob.get("package") or {}
    cad_body = cad or blob.get("cad") or {}
    dest = out_dir or blob.get("out_dir")
    records = cam_fn(ir_body, package=pkg)
    sm = cad_body.get("sheetmetal") or sheetmetal_fn(ir_body, package=pkg)
    base = {
        "material": sm.get("material") or pkg.get("material"),
        "thickness_mm": sm.get("thickness_mm") or pkg.get("thickness_mm"),
        "blank_length_mm": sm.get("flat_length_mm"),
        "bend_count": len(tuple(sm.get("bends") or ())),
    }
    parts = _parts(pkg)
    pmi = _resolved(cad_body.get("standards"))
    bom = {**base, "cut_length_mm": _cut_length(ir_body)}
    document_bom = tuple(
        {**base, "part_id": row["part_id"], "label": row["label"],
         "quantity": row["quantity"], "cut_length_mm": bom["cut_length_mm"]}
        for row in parts
    )
    payloads = tuple(_part_payload(row, ir_body, pkg, cad_body, pmi, base) for row in parts)
    part_files = {row["part_id"]: row["files"] for row in payloads}
    step = _primary(payloads, lambda: model_step_fn(cad=cad_body), "model.step")
    drawn = drawing_fn(ir_body, cad=cad_body)
    nest_drawn = drawing_fn(_nest_ir(payloads), cad=None)
    artifacts = {
        "cam_records.json": records,
        "model.step": step,
        "formed.step": _formed(cad_body, step),
        "flat.dxf": _primary(payloads, lambda: flat_dxf_fn(ir_body, sheetmetal=sm), "flat.dxf"),
        "pmi.json": pmi,
        "bom.json": bom,
        "parts.json": parts,
        "document.bom.json": document_bom,
        "document.step": _document_step(payloads, cad_body),
        "drawing.svg": _pick(drawn, "svg"),
        "drawing.pdf": _pick(drawn, "pdf"),
        "document.drawing.pdf": _pick(nest_drawn, "pdf") or _pick(drawn, "pdf"),
        "model.stl": _primary(payloads, lambda: model_stl_fn(cad=cad_body), "model.stl"),
        "preview.png": _pick(preview_fn(ir_body, cad=cad_body), "png"),
        "ir.json": ir_body,
        "verify_report.json": blob.get("verify_report") or {},
        "job.json": {
            "id": blob.get("document_id"),
            "status": "proposed",
            "pipeline": "drawing_pipeline",
            "pipeline_mode": "drawing_pipeline",
            "readiness": "review_required",
            "quote_ready": False,
        },
        "parts": part_files,
    }
    _ = {True: lambda: _persist(artifacts, dest), False: lambda: None}[dest not in (None, (), "")]()
    return {
        "cam_records": records,
        "bom": bom,
        "parts": parts,
        "document_bom": document_bom,
        "pmi": pmi,
        "dfm": dfm_fn({"ir": ir_body, "cad": {**cad_body, "sheetmetal": sm}, "package": pkg}),
        "artifacts": artifacts,
    }


def _primary(payloads, fallback, name):
    return {True: lambda: payloads[0]["files"][name], False: fallback}[len(payloads) > 0]()


def _document_step(payloads, cad_body):
    return {
        True: lambda: nest_step_fn(items=payloads),
        False: lambda: model_step_fn(cad=cad_body),
    }[len(payloads) > 0]()


def _formed(cad_body, step):
    extra = cad_body.get("formed")
    return {True: lambda: model_step_fn(cad=extra), False: lambda: step}[isinstance(extra, dict)]()


def _pick(blob, key):
    return {True: lambda: blob.get(key) or (), False: lambda: ()}[isinstance(blob, dict)]()


def _part_payload(row, ir_body, pkg, cad_body, pmi, base):
    pid = row["part_id"]
    sliced = _slice_ir(ir_body, pid, len(tuple(pkg.get("parts") or ())))
    tree = features_fn(
        sliced,
        package=pkg,
        points=(cad_body.get("solve") or {}).get("points") or (cad_body.get("tree") or {}).get("points"),
        standards=tuple((_resolved(cad_body.get("standards"))) or ()),
    )
    part_cad = {"solids": tree.get("solids") or (), "tree": tree, "sheetmetal": sheetmetal_fn(sliced, package=pkg)}
    step = model_step_fn(cad=part_cad)
    drawn = drawing_fn(sliced, cad=part_cad)
    return {
        "part_id": pid,
        "ir": sliced,
        "cad": part_cad,
        "width_mm": _extent(sliced)[0],
        "height_mm": _extent(sliced)[1],
        "files": {
            "model.step": step,
            "formed.step": _formed(part_cad, step),
            "flat.dxf": flat_dxf_fn(sliced, sheetmetal=part_cad["sheetmetal"]),
            "model.stl": model_stl_fn(cad=part_cad),
            "drawing.svg": _pick(drawn, "svg"),
            "drawing.pdf": _pick(drawn, "pdf"),
            "preview.png": _pick(preview_fn(sliced, cad=part_cad), "png"),
            "cam_records.json": cam_fn(sliced, package=pkg),
            "pmi.json": pmi,
            "bom.json": {**base, "cut_length_mm": _cut_length(sliced), "part_id": pid, "quantity": row["quantity"]},
        },
    }


def _slice_ir(ir_body, part_id, part_count):
    feats = tuple((ir_body or {}).get("features") or ())
    stamped = tuple(item for item in feats if item.get("part_id"))
    lone = part_count <= 1
    picked = {
        True: lambda: tuple(item for item in feats if item.get("part_id") == part_id),
        False: lambda: {True: lambda: feats, False: lambda: ()}[lone](),
    }[len(stamped) > 0]()
    ids = frozenset(item.get("id") for item in picked)
    dims = tuple(dim for dim in tuple((ir_body or {}).get("dimensions") or ()) if _dim_hits(dim, ids))
    return {
        "features": picked,
        "dimensions": dims,
        "constraints": tuple((ir_body or {}).get("constraints") or ()),
        "relationships": tuple((ir_body or {}).get("relationships") or ()),
    }


def _dim_hits(dim, ids):
    refs = tuple(dim.get("geometry_refs") or ())
    return {True: lambda: True, False: lambda: any(ref in ids for ref in refs)}[len(refs) == 0]()


def _extent(ir_body):
    outlines = tuple(
        item for item in tuple((ir_body or {}).get("features") or ())
        if item.get("feature_type") == "outline"
    )
    params = (outlines + ({"params": {}},))[0].get("params") or {}
    return (
        float(params.get("width_mm") or params.get("XL") or 0.0),
        float(params.get("height_mm") or params.get("YL") or 0.0),
    )


def _shift_feature(item, dx):
    params = dict(item.get("params") or {})
    origin = float(params.get("origin_x_mm") or 0.0) + dx
    offset = float(params.get("offset_x_mm") or 0.0) + dx
    updated = {
        "outline": lambda: {**params, "origin_x_mm": origin},
        "hole": lambda: {**params, "offset_x_mm": offset},
        "hole_pattern": lambda: {**params, "offset_x_mm": offset},
        "thread": lambda: {**params, "offset_x_mm": offset},
        "semicircular_notch": lambda: {**params, "offset_x_mm": offset},
        "cutout": lambda: {**params, "offset_x_mm": offset},
        "slot": lambda: {**params, "offset_x_mm": offset},
        "bend": lambda: {**params, "origin_x_mm": origin},
    }
    return {**item, "params": updated.get(item.get("feature_type"), lambda: {**params, "offset_x_mm": offset})()}


def _nest_ir(payloads):
    cursor = [0.0]

    def take(row):
        dx = cursor[0]
        cursor[0] = dx + float(row.get("width_mm") or 0.0) + 10.0
        feats = tuple(_shift_feature(item, dx) for item in tuple((row.get("ir") or {}).get("features") or ()))
        dims = tuple((row.get("ir") or {}).get("dimensions") or ())
        return feats, dims

    chunks = tuple(take(row) for row in payloads)
    feats = tuple(item for chunk in chunks for item in chunk[0])
    dims = tuple(item for chunk in chunks for item in chunk[1])
    return {"features": feats, "dimensions": dims}


def _persist(artifacts, dest):
    root = Path(dest)
    flat = _flatten(artifacts)
    for name, blob in flat.items():
        _save(root / name, blob)


def _flatten(artifacts):
    parts = artifacts.get("parts") or {}
    nested = {f"parts/{pid}/{fname}": blob for pid, files in parts.items() for fname, blob in files.items()}
    top = {key: value for key, value in artifacts.items() if key != "parts"}
    return {**top, **nested}


def _save(path, blob):
    empty = blob in (None, (), "")
    return {True: lambda: None, False: lambda: _write_blob(path, blob)}[empty]()


def _write_blob(path, blob):
    path.parent.mkdir(parents=True, exist_ok=True)
    return _DISK.get(path.name, _skip)(path, blob)


def _skip(_path, _blob):
    return None


def _text_of(blob, key):
    return {True: lambda: blob, False: lambda: {True: lambda: blob.get(key) or "", False: lambda: ""}[isinstance(blob, dict)]()}[isinstance(blob, str)]()


def _bytes_of(blob, key):
    return {
        True: lambda: bytes(blob),
        False: lambda: {True: lambda: blob.get(key) or b"", False: lambda: b""}[isinstance(blob, dict)](),
    }[isinstance(blob, (bytes, bytearray))]()


def _step_file(path, blob):
    text = {True: lambda: blob.get("step") or "", False: lambda: ""}[isinstance(blob, dict)]()
    return {True: lambda: path.write_text(text, encoding="utf-8"), False: lambda: None}[text.startswith("ISO-10303-21;")]()


def _dxf_file(path, blob):
    return write_dxf_fn(blob, path)


def _svg_file(path, blob):
    text = _text_of(blob, "svg")
    return {True: lambda: path.write_text(text, encoding="utf-8"), False: lambda: None}["<svg" in text]()


def _pdf_file(path, blob):
    raw = _bytes_of(blob, "pdf")
    return {True: lambda: path.write_bytes(raw), False: lambda: None}[raw.startswith(b"%PDF")]()


def _png_file(path, blob):
    raw = _bytes_of(blob, "png")
    return {True: lambda: path.write_bytes(raw), False: lambda: None}[raw.startswith(b"\x89PNG")]()


def _stl_file(path, blob):
    raw = _bytes_of(blob, "stl")
    return {True: lambda: path.write_bytes(raw), False: lambda: None}[len(raw) > 80]()


def _json_file(path, blob):
    path.write_text(json.dumps(_jsonable(blob), indent=2), encoding="utf-8")
    return path


def _jsonable(blob):
    return _JSON.get(type(blob), lambda value: value)(blob)


def _json_tuple(blob):
    return [_jsonable(item) for item in blob]


def _json_dict(blob):
    return {str(key): _jsonable(value) for key, value in blob.items() if key not in {"doc", "shape"}}


_JSON = {
    tuple: _json_tuple,
    list: _json_tuple,
    dict: _json_dict,
}

_DISK = {
    "model.step": _step_file,
    "formed.step": _step_file,
    "document.step": _step_file,
    "flat.dxf": _dxf_file,
    "drawing.svg": _svg_file,
    "drawing.pdf": _pdf_file,
    "document.drawing.pdf": _pdf_file,
    "preview.png": _png_file,
    "model.stl": _stl_file,
    "cam_records.json": _json_file,
    "pmi.json": _json_file,
    "bom.json": _json_file,
    "parts.json": _json_file,
    "document.bom.json": _json_file,
    "ir.json": _json_file,
    "verify_report.json": _json_file,
    "job.json": _json_file,
}


def _resolved(blob):
    rows = blob or ()
    return {True: lambda: tuple(rows.get("resolved") or ()), False: lambda: tuple(rows)}[isinstance(rows, dict)]()


def _parts(pkg):
    """§4.4a's assignment, `union_evidence` included — the spec keeps it so
    a wrong grouping can be inspected instead of guessed at."""
    rows = tuple(pkg.get("parts") or ())
    return tuple(
        {
            "part_id": row.get("part_id") or f"part_{index}",
            "label": row.get("label"),
            "quantity": int(row.get("quantity") or 1),
            "pages": tuple(row.get("pages") or ()),
            "handed": bool(row.get("handed")),
            "union_evidence": tuple(row.get("union_evidence") or ()),
        }
        for index, row in enumerate(rows, 1)
    )


def _cut_length(ir_body):
    """Outline perimeter plus every hole's circumference — what the laser
    actually travels, and a quoting input the BOM had no field for."""
    features = tuple((ir_body or {}).get("features") or ())
    return round(sum(_feature_cut(item) for item in features), 3)


def _perimeter(params):
    width = float(params.get("width_mm") or params.get("XL") or 0.0)
    height = float(params.get("height_mm") or params.get("YL") or 0.0)
    return 2.0 * (width + height)


def _circumference(params):
    dia = float(params.get("diameter_mm") or 0.0)
    return math.pi * dia * max(int(params.get("count") or 1), 1)


_CUT = {
    "outline": _perimeter,
    "cutout": _perimeter,
    "slot": _perimeter,
    "hole": _circumference,
    "hole_pattern": _circumference,
    "thread": _circumference,
    "semicircular_notch": _circumference,
}


def _feature_cut(item):
    return _CUT.get(item.get("feature_type"), lambda _p: 0.0)(item.get("params") or {})
