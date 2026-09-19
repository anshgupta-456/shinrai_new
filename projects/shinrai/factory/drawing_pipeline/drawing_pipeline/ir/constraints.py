"""Stage 6 constraints. Relationships plus driving dimensions. Not a solver.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`(46)` and struck text are not driving, so they never become constraints.
The Stage 7 GCS consumes this collection; this stage only names it.
"""
from __future__ import annotations

from drawing_pipeline.evidence.provenance import mint
from drawing_pipeline.ir.dimensions import driving


def constraints(relationships=(), dimensions=(), **_k):
    geo = tuple(_from_rel(item, index) for index, item in enumerate(relationships or (), 1))
    dims = tuple(_from_dim(item, index) for index, item in enumerate(driving({"dimensions": dimensions}), 1))
    return geo + dims


def _from_rel(item, index):
    members = tuple(item.get("members") or item.get("geometry_refs") or ())
    return {
        "kind": "constraint",
        "id": mint("cst", index),
        "type": item.get("type") or "relationship",
        "members": members,
        "relationship_id": item.get("id"),
        "status": "proposed",
    }


def _from_dim(item, index):
    return {
        "kind": "constraint",
        "id": mint("cstd", index),
        "type": "dimension",
        "members": tuple(item.get("geometry_refs") or ()),
        "dimension_id": item.get("id"),
        "status": "proposed",
        "driving": True,
    }
