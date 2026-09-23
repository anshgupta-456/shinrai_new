"""§4.4 provenance — mint ids, resolve references, drop the unresolvable.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

COLLECTIONS = ("page_notes", "ocr", "holes", "spatial", "links")


def mint(kind, index):
    return f"{kind}_{int(index):03d}"


def _one(item):
    return {True: (item,), False: ()}[isinstance(item, dict) and bool(item.get("id"))]


#: Geometry pools whose items can be REFERENCED by a feature. A pool that is
#: missing here cannot be referred to at all: `drop_unresolvable` removes any
#: feature pointing into it, so the producer runs, measures, and dead-ends.
#: `slots`, `cutouts` and `scallops` were absent, which is why a measured
#: rectangular aperture (§6.5) could never become a CAM record.
REFERENCEABLE = ("holes", "slots", "cutouts", "scallops")


def _from_geometry(geom):
    geom = geom or {}
    outline = geom.get("outline")
    items = _one(outline) + tuple(item for row in (geom.get("outlines") or ()) for item in _one(row))
    pooled = tuple(
        item for key in REFERENCEABLE for row in (geom.get(key) or ()) for item in _one(row)
    )
    return items + pooled


def _from_page(page):
    rows = tuple(item for key in COLLECTIONS for row in (page.get(key) or ()) for item in _one(row))
    return _one({"id": page["page_id"]} if page.get("page_id") else {}) + rows + _from_geometry(page.get("geometry"))


def index(package):
    items = tuple(item for page in (package.get("pages") or ()) for item in _from_page(page))
    out = {}
    for item in items:
        out.setdefault(item["id"], item)
    return out


def resolve(index, refs):
    return tuple(ref for ref in (refs or ()) if ref in index)


def _kept(feature, idx):
    geo = resolve(idx, feature.get("geometry_refs") or ())
    ocr = resolve(idx, feature.get("linked_ocr") or ())
    row = {**feature, "geometry_refs": geo, "linked_ocr": ocr}
    return {True: (row,), False: ()}[len(geo) + len(ocr) > 0]


def drop_unresolvable(features, index):
    return tuple(row for feature in features for row in _kept(feature, index))


def _asked(feature):
    return tuple(feature.get("geometry_refs") or ()) + tuple(feature.get("linked_ocr") or ())


def _no_refs(_missing):
    return {"resolved": False, "unresolved_refs": ()}


def _none_resolved(missing):
    return {"resolved": False, "unresolved_refs": missing}


def _partly(missing):
    return {"unresolved_refs": missing}


def _clean(_missing):
    return {}


#: (did anything resolve, is anything missing) → what to stamp.
_MARK = {
    (True, False): _clean,
    (True, True): _partly,
    (False, True): _none_resolved,
    (False, False): _no_refs,
}


def mark_unresolved(features, index):
    """Keep every reading; record which of its references do not exist.

    `drop_unresolvable` DELETED a feature whose refs could not be found,
    and on this corpus that is the common case and not the rare one: 29 of
    40 stored extractions cite an id they never declared. A reader that
    read `t2.0` correctly off the sheet and then cited `plate.t` — a name
    copied out of an example — lost the READING along with the bad
    reference, and the record then showed a sheet with no thickness rather
    than a thickness whose citation was wrong. Those are different defects
    and only one of them belongs to the reader.

    A marked row keeps its own values and carries `resolved: False` plus
    `unresolved_refs`. Stage 7 does not build it — a feature with no
    geometry to point at has no geometry to realise — so this widens the
    RECORD without widening what gets extruded.

    `builder.py`'s link features keep `drop_unresolvable`: a link between
    two ids that do not exist is not a reading, it is a dangling edge."""
    return tuple(_marked(feature, index) for feature in (features or ()))


def _marked(feature, idx):
    geo = resolve(idx, feature.get("geometry_refs") or ())
    ocr = resolve(idx, feature.get("linked_ocr") or ())
    missing = tuple(ref for ref in _asked(feature) if ref not in idx)
    stamp = _MARK[(len(geo) + len(ocr) > 0, len(missing) > 0)](missing)
    return {**feature, "geometry_refs": geo, "linked_ocr": ocr, **stamp}
