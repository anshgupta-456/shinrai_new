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
    mine = tuple(item for item in dims if refs & frozenset(item.get("geometry_refs") or ()))
    linked = tuple(item["id"] for item in mine)
    return {
        **feat,
        "linked_dimensions": linked,
        "params": _params_from(feat, mine),
    }


def _claims(rows, declared):
    return {
        ROLE_PARAMS[item["role"]]: float(item["value_mm"])
        for item in rows
        if item.get("role") in ROLE_PARAMS
        and item.get("value_mm") is not None
        and bool(item.get("value_source")) is declared
    }


def _params_from(feat, mine):
    """A dimension may FILL a param; only one that says where its value came
    from may OVERRIDE a measured one.

    These params were `{**feat_params, **selected}`, so ANY linked dimension
    naming a role replaced what the ink and the OCR had already established.

    MEASURED on `easy_drawing_1`: the sheet states `t8` in its material row,
    `wire._gauge` reads 8.0 and the package carries it through assemble,
    interpret and bind intact -- and then a dimension with
    `role: thickness, value_mm: 10.0, value_source: null`, whose only
    `linked_ocr` is the FAX HEADER region (`2026年 2月28日 10時52分`, where the
    10 comes from `10時`), overwrote it. Both pages shipped a solid extruded
    at 10 mm against a stated 8.

    `value_source` is not decoration -- `bind/resolve._read_value` says so in
    those words: a magnitude with no declared provenance is a number
    something produced, not one it read. So an undeclared dimension fills a
    gap and a declared one may still correct a measurement, which is what
    "prefer the reader's role" asks for."""
    return {
        **_claims(mine, declared=False),
        **(feat.get("params") or {}),
        **_claims(mine, declared=True),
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
