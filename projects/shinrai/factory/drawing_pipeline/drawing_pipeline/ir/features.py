"""Stage 6 SemanticFeature rows. Coordinates come from evidence ids.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Kernel SemanticFeature is not in this checkout. Field names match the
§1.2 survey. Unknown feature_type is data. A look bbox is dropped.
"""
from __future__ import annotations

from drawing_pipeline.evidence.provenance import index as provenance_index, mark_unresolved, mint
from drawing_pipeline.ir.engineering_ir import parse_feature

from drawing_pipeline.ir.relationships import PAIRWISE_TYPES, RELATIONSHIP_TYPES

REALIZED_FEATURE_TYPES = frozenset(
    {
        "hole",
        "hole_pattern",
        "slot",
        "chamfer",
        "fillet",
        "counterbore",
        "countersink",
        "thread",
        "cutout",
        "bend",
    }
)

STRUCTURAL_FEATURE_TYPES = frozenset({"outline", "thickness"})

LOOK = frozenset(
    {
        "bbox",
        "center",
        "points",
        "x",
        "y",
        "cx",
        "cy",
        "width_px",
        "height_px",
        "radius_px",
        "diameter_mm",
    }
)

DIM_TYPES = frozenset({"dimension", "correction"})


def features(package, features=(), **_k):
    idx = provenance_index(package or {})
    rows = tuple(
        item
        for item in (features or ())
        if (
            item.get("feature_type") not in DIM_TYPES
            and item.get("feature_type") not in RELATIONSHIP_TYPES
            and item.get("feature_type") not in PAIRWISE_TYPES
        )
    )
    kept = mark_unresolved(rows, idx)
    return tuple(_one(row, idx, index) for index, row in enumerate(kept, 1))


def _one(row, idx, index):
    cleaned = {key: value for key, value in (row or {}).items() if key not in LOOK}
    refs = tuple(cleaned.get("geometry_refs") or ())
    ocr = tuple(cleaned.get("linked_ocr") or ())
    name = cleaned.get("feature_type") or "unknown"
    return parse_feature(
        {
            **cleaned,
            "kind": "feature",
            "id": cleaned.get("id") or mint("feature", index),
            "feature_type": name,
            "geometry_refs": refs,
            "linked_ocr": ocr,
            "status": cleaned.get("status") or "proposed",
            "source": cleaned.get("source") or "cpu",
            "realizable": name in REALIZED_FEATURE_TYPES,
            "structural": name in STRUCTURAL_FEATURE_TYPES,
            "params": {**(cleaned.get("params") or {}), **_params(refs, idx)},
            **_center(refs, idx),
            **_bbox(refs, idx),
            **_confidence(refs, idx),
        }
    )


#: (evidence key, param name). Measured values travel, AND the provenance of
#: a value that travels — the pixel fields stay behind in LOOK. Carrying
#: diameter alone meant an aperture reached §11.7 with no XL to fill, so its
#: CAM record was a zero-sized box.
#:
#: `extent_source` is here because a width with no account of where it came
#: from cannot be read back, which is the thing `wire._measured` already
#: warns about in the sentence above its own rank: "a span on the outline's
#: edges is `ink_span`, a number beside the edge is `ocr_positioned`, and a
#: job record that calls them the same thing cannot be read back."
#:
#: It was missing, and the shape of the gap hid it: `cad/repair.py` writes
#: `params` DIRECTLY, so a repaired part stamped `hole_handshake` /
#: `nominal_scale` / `ink_span` and `test_pipeline` asserted it — while
#: every part that needed no repair came through this allowlist and lost
#: the field. MEASURED on the 2026-09-22 corpus rerun: both drawings
#: shipped `extent_source: [None]` beside a real extent, so the ledger
#: could not say whether a number was a measured span (rank 5) or the
#: outline's pixels over a scale (rank 4).
CARRIED = (
    ("diameter_mm", "diameter_mm"),
    ("width_mm", "width_mm"),
    ("height_mm", "height_mm"),
    ("thickness_mm", "thickness_mm"),
    ("shape", "shape"),
    ("angle", "angle_deg"),
    ("extent_source", "extent_source"),
)


def _params(refs, idx):
    rows = tuple(idx[ref] for ref in refs if ref in idx)
    return {
        name: _first(rows, key)
        for key, name in CARRIED
        if any(item.get(key) is not None for item in rows)
    }


def _first(rows, key):
    return next(item[key] for item in rows if item.get(key) is not None)


def _with_mm(mm):
    return {"diameter_mm": mm[0]}


def _no_mm(_mm):
    return {}


_MM = {True: _with_mm, False: _no_mm}


def _center(refs, idx):
    rows = tuple(idx[ref] for ref in refs if ref in idx)
    live = tuple(_xy(item) for item in rows if _xy(item) is not None)
    return _CENTER[len(live) > 0](live)


def _with_center(live):
    return {"center": live[0]}


def _no_center(_live):
    return {}


_CENTER = {True: _with_center, False: _no_center}


def _xy(item):
    value = item.get("center_px") or item.get("center")
    return _XY[value is not None](value)


def _xy_tuple(value):
    return tuple(float(c) for c in value)


def _xy_none(_value):
    return None


_XY = {True: _xy_tuple, False: _xy_none}


def _bbox(refs, idx):
    rows = tuple(idx[ref] for ref in refs if ref in idx)
    boxes = tuple(item.get("bbox") for item in rows if item.get("bbox") is not None)
    return _BOX[len(boxes) > 0](boxes)


def _with_box(boxes):
    return {"bbox": tuple(float(c) for c in boxes[0])}


def _no_box(_boxes):
    return {}


_BOX = {True: _with_box, False: _no_box}


def _confidence(refs, idx):
    rows = tuple(idx[ref] for ref in refs if ref in idx)
    hits = tuple(float(item["confidence"]) for item in rows if item.get("confidence") is not None)
    return _CONF[len(hits) > 0](hits)


def _with_conf(hits):
    return {"confidence": hits[0]}


def _no_conf(_hits):
    return {}


_CONF = {True: _with_conf, False: _no_conf}
