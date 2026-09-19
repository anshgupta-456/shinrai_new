"""IR surface for drawing_pipeline — re-export, no parallel schema.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every REPRESENT verb is a named function. Call it through `call(name, …)`
or `FUNCTIONS[name]`. A typo is KeyError — never a silent skip.
"""
from drawing_pipeline.ir.constraints import constraints as constraints_fn
from drawing_pipeline.ir.dimensions import dimensions as dimensions_fn, driving as driving_fn
from drawing_pipeline.ir.engineering_ir import parse_document, parse_feature
from drawing_pipeline.ir.features import features as features_fn
from drawing_pipeline.ir.relationships import relationships as relationships_fn
from drawing_pipeline.ir.represent import represent as represent_fn


FUNCTIONS = {
    "ir.represent": represent_fn,
    "ir.features": features_fn,
    "ir.dimensions": dimensions_fn,
    "ir.relationships": relationships_fn,
    "ir.parse_document": parse_document,
    "ir.parse_feature": parse_feature,
    "ir.driving": driving_fn,
    "ir.constraints": constraints_fn,
}


def call(name: str, *args, **kwargs):
    return FUNCTIONS[name](*args, **kwargs)


__all__ = ["FUNCTIONS", "call", "parse_document", "parse_feature"]
