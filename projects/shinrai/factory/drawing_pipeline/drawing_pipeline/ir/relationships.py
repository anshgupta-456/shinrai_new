"""Stage 6 Relationship rows. Spatial evidence always contributes.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`type` is open. Members are ids. A hole_pattern stays a feature.
"""
from __future__ import annotations

from drawing_pipeline.evidence.provenance import mint

RELATIONSHIP_TYPES = frozenset(
    {
        "same_radius",
        "rectangular_arrangement",
        "concentric",
        "aligned",
        "collinear",
        "touches",
        "intersects",
        "same_orientation",
        "symmetric",
        "equal",
        "parallel",
        "tangent",
        "pattern",
    }
)
# Pairwise KD-tree hits. They are spatial evidence, not features and not IR
# constraints — 76k of them made Sketch fetch a 99 MB job and show vision-failed.
PAIRWISE_TYPES = frozenset({"near", "inside"})


def relationships(package, features=(), **_k):
    pages = tuple((package or {}).get("pages") or ())
    spatial = tuple(
        _from_spatial(item, index)
        for page in pages
        for index, item in enumerate(page.get("spatial") or (), 1)
        if (item.get("type") or "") not in PAIRWISE_TYPES
    )
    proposals = tuple(
        _from_proposal(item, index)
        for index, item in enumerate(features or (), 1)
        if (item.get("feature_type") or item.get("type")) in RELATIONSHIP_TYPES
    )
    return spatial + proposals


def _from_spatial(item, index):
    members = _refs(item.get("members") or item.get("geometry_refs") or ())
    return {
        "kind": "relationship",
        "id": item.get("id") or mint("rel", index),
        "type": item.get("type") or "relationship",
        "members": members,
        "geometry_refs": members,
        "source": "spatial",
        "status": "proposed",
    }


def _from_proposal(item, index):
    members = _refs(item.get("geometry_refs") or item.get("members") or ())
    return {
        "kind": "relationship",
        "id": item.get("id") or mint("relp", index),
        "type": item.get("feature_type") or item.get("type"),
        "members": members,
        "geometry_refs": members,
        "source": item.get("source") or "cpu",
        "status": "proposed",
    }


def _refs(rows):
    return tuple(ref for item in rows or () for ref in (_as_id(item),) if ref)


def _as_id(item):
    return _AS_ID.get(type(item), _no_id)(item)


def _from_str(item):
    return item


def _from_dict(item):
    return item.get("id")


def _no_id(_item):
    return None


_AS_ID = {str: _from_str, dict: _from_dict}
