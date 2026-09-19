"""Stage 6 join: features + dimensions + relationships.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Coordinates come from the Stage 4 package. This function does not interpret.
"""
from __future__ import annotations

from drawing_pipeline.ir.constraints import constraints as constraints_fn
from drawing_pipeline.ir.dimensions import dimensions as dimensions_fn
from drawing_pipeline.ir.engineering_ir import parse_document
from drawing_pipeline.ir.features import features as features_fn
from drawing_pipeline.ir.relationships import relationships as relationships_fn


def represent(package, features=(), assignment=None, **_k):
    rows = _ROWS.get(type(assignment), _from_features)(assignment, features)
    patched = _PATCH[isinstance(assignment, dict)](rows, assignment or {})
    body = package or {}
    feats = features_fn(body, features=patched)
    dims = dimensions_fn(body, features=patched)
    rels = relationships_fn(body, features=patched)
    parsed = parse_document(
        {
            "features": _link_dims(feats, dims),
            "dimensions": dims,
            "relationships": rels,
            "constraints": constraints_fn(relationships=rels, dimensions=dims),
        }
    )
    return {
        "features": tuple(parsed["features"]),
        "dimensions": tuple(parsed["dimensions"]),
        "relationships": tuple(parsed["relationships"]),
        "constraints": tuple(parsed["constraints"]),
    }


def _link_dims(feats, dims):
    return tuple(_with_links(feat, dims) for feat in feats)


def _with_links(feat, dims):
    refs = frozenset(feat.get("geometry_refs") or ())
    linked = tuple(item["id"] for item in dims if refs & frozenset(item.get("geometry_refs") or ()))
    selected = {
        ROLE_PARAMS[item["role"]]: float(item["value_mm"])
        for item in dims
        if refs & frozenset(item.get("geometry_refs") or ())
        and item.get("role") in ROLE_PARAMS
        and item.get("value_mm") is not None
    }
    return {
        **feat,
        "linked_dimensions": linked,
        "params": {**(feat.get("params") or {}), **selected},
    }


ROLE_PARAMS = {
    "width": "width_mm",
    "height": "height_mm",
    "thickness": "thickness_mm",
}


def _from_seq(assignment, _features):
    return tuple(assignment or ())


def _from_features(_assignment, features):
    return features or ()


def _apply_dict(rows, assignment):
    return tuple(_one_patch(item, assignment) for item in rows)


def _keep(rows, _assignment):
    return rows


def _one_patch(item, assignment):
    patch = assignment.get(item.get("id")) or {}
    return {**item, **patch, **_STAMP[len(patch) > 0](patch)}


def _operator(patch):
    return {"source": patch.get("source") or "operator"}


def _no_stamp(_patch):
    return {}


_ROWS = {tuple: _from_seq, list: _from_seq}
_PATCH = {True: _apply_dict, False: _keep}
_STAMP = {True: _operator, False: _no_stamp}
