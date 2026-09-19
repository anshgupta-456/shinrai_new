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
