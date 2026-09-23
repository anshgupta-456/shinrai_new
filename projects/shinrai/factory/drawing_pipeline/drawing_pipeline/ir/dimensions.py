"""Stage 6 SemanticDimension rows. Dimensions are not features.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`(46)` and struck text are recorded and are never driving.
"""
from __future__ import annotations

import re

from drawing_pipeline.evidence.provenance import index as provenance_index, mark_unresolved, mint
from drawing_pipeline.ir.engineering_ir import parse_feature
from drawing_pipeline.ir.features import DIM_TYPES, LOOK, _center

_DIM_TYPE = {
    "reference": "reference",
    "correction": "correction",
    "dimension": "linear",
    "struck": "linear",
}


def dimensions(package, features=(), **_k):
    idx = provenance_index(package or {})
    rows = tuple(item for item in (features or ()) if item.get("feature_type") in DIM_TYPES)
    kept = mark_unresolved(rows, idx)
    return tuple(_one(row, idx, index) for index, row in enumerate(kept, 1))


def driving(ir, **_k):
    """Recorded is not driving. A dimension `mark_unresolved` could not tie
    to any geometry keeps its value on the record and drives nothing: there
    is no entity for Stage 8 to re-measure it against."""
    dims = (ir or {}).get("dimensions") or ()
    return tuple(
        item for item in dims
        if item.get("driving") is not False and item.get("resolved") is not False
    )


def _one(row, idx, index):
    ocr_ids = tuple(row.get("linked_ocr") or ())
    ocr = tuple(idx[ref] for ref in ocr_ids if ref in idx)
    refs = tuple(row.get("geometry_refs") or ())
    role = row.get("role")
    return parse_feature(
        {
            **{key: value for key, value in (row or {}).items() if key not in LOOK},
            "kind": "dimension",
            "id": row.get("id") or mint("dimension", index),
            "dim_type": _DIM_TYPE.get(role) or _DIM_TYPE.get(row.get("feature_type"), "linear"),
            "source_ocr": _first_id(ocr_ids),
            "linked_ocr": ocr_ids,
            "geometry_refs": refs,
            "status": row.get("status") or "proposed",
            "driving": _drive(row),
            **_bbox(ocr),
            **_unit(ocr),
            **_tolerance(ocr),
            **_center(refs, idx),
            **_original(ocr),
            **_value(ocr),
        }
    )


def _drive(row):
    keys = (row.get("role"), row.get("driving"))
    hits = tuple(_DRIVE[key] for key in keys if key in _DRIVE)
    return _PICK[len(hits) > 0](hits)


def _first_drive(hits):
    return hits[0]


def _yes(_hits):
    return True


_PICK = {True: _first_drive, False: _yes}
_DRIVE = {"reference": False, "struck": False, False: False, True: True}


def _first_id(ids):
    return _ID[len(ids) > 0](ids)


def _take_id(ids):
    return ids[0]


def _no_id(_ids):
    return None


_ID = {True: _take_id, False: _no_id}


def _bbox(ocr):
    boxes = tuple(item.get("bbox") for item in ocr if item.get("bbox") is not None)
    return _BOX[len(boxes) > 0](boxes)


def _with_box(boxes):
    box = boxes[0]
    return {"bbox": tuple(float(c) for c in box)}


def _no_box(_boxes):
    return {}


_BOX = {True: _with_box, False: _no_box}

#: A ratio is not a length. `尺度 1:1` was classified as a dimension and
#: would otherwise parse to 1.0 — measured on a real page, where it was the
#: ONLY dimension Stage 6 produced.
_RATIO = re.compile(r"尺度|SCALE|[0-9]+\s*[:：]\s*[0-9]+", re.I)
#: JIS writes the count first: `3-M12` is three M12, not the number 3.
_COUNT_PREFIX = re.compile(r"^\s*[0-9]+\s*[-x×]\s*")
_MAGNITUDE = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_UNIT_MARK = re.compile(r"(mm|㎜|in)\b", re.I)
_BAND = re.compile(r"±\s*[0-9]+(?:\.[0-9]+)?")
_UNIT_NAME = {"mm": "mm", "㎜": "mm", "in": "in"}


def _reading(item):
    return item.get("original_text") or item.get("text") or ""


def _original(ocr):
    texts = tuple(
        item.get("original_text") or item.get("text")
        for item in ocr
        if item.get("original_text") or item.get("text")
    )
    return _FIELD[len(texts) > 0]("original_text", texts)


def _value(ocr):
    """The driving magnitude, in millimetres. A tolerance band is not the
    value (`12.5 ±0.2` is 12.5), a ratio is not a value at all, and a JIS
    count prefix is not the value (`3-M12` is 12)."""
    text = " ".join(_reading(item) for item in ocr).strip()
    return _VALUE[bool(text) and _RATIO.search(text) is None](text)


def _magnitude(text):
    head = _COUNT_PREFIX.sub("", text.split("±")[0])
    hits = _MAGNITUDE.findall(head)
    return {True: lambda: {"value_mm": float(hits[0])}, False: lambda: {}}[len(hits) > 0]()


_VALUE = {True: _magnitude, False: lambda _text: {}}


def _unit(ocr):
    stated = tuple(item.get("unit") for item in ocr if item.get("unit"))
    lifted = tuple(name for item in ocr for name in _unit_names(_reading(item)))
    return _FIELD[len(stated or lifted) > 0]("unit", stated or lifted)


def _unit_names(text):
    match = _UNIT_MARK.search(text or "")
    token = _MATCH[match is not None](match)
    name = _UNIT_NAME.get((token or "").lower()) or _UNIT_NAME.get(token or "")
    return _ONE[bool(name)](name)


def _one_name(name):
    return (name,)


def _no_names(_name):
    return ()


def _tolerance(ocr):
    stated = tuple(item.get("tolerance") for item in ocr if item.get("tolerance") is not None)
    lifted = tuple(item for row in ocr for item in (_band(_reading(row)),) if item)
    return _FIELD[len(stated or lifted) > 0]("tolerance", stated or lifted)


def _band(text):
    match = _BAND.search(text or "")
    return _MATCH[match is not None](match)


def _band_text(match):
    return match.group(0).replace(" ", "")


def _no_band(_match):
    return None


def _wrap(key, values):
    return {key: values[0]}


def _no_field(_key, _values):
    return {}


_MATCH = {True: _band_text, False: _no_band}
_FIELD = {True: _wrap, False: _no_field}
_ONE = {True: _one_name, False: _no_names}
