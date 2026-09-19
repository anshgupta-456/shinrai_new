"""Stage 7 join: solve · standards · sheetmetal · feature tree.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

`cad.cam` is not called here. Solids stay whatever the tree contributed.
"""
from __future__ import annotations

from drawing_pipeline.cad.features import features as features_fn
from drawing_pipeline.cad.sheetmetal import sheetmetal as sheetmetal_fn
from drawing_pipeline.cad.solve import dof as dof_fn, solve as solve_fn
from drawing_pipeline.cad.standards import standards as standards_fn


def build(ir=None, package=None, **_k):
    body = ir or {}
    pkg = package or {}
    solved = solve_fn(body, package=pkg)
    std = standards_fn(body)
    tree = features_fn(body, package=pkg, points=solved.get("points"), standards=std)
    return {
        "solve": solved,
        "standards": {"resolved": std},
        "sheetmetal": sheetmetal_fn(body, package=pkg),
        "tree": tree,
        "solids": tree.get("solids") or (),
        "dof": dof_fn(ir=body, points=solved.get("points"), constraints=tuple(body.get("constraints") or ())),
    }
