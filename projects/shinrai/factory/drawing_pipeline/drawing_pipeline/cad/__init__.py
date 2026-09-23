"""Spec §5 name for Stage 7 BUILD.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every BUILD verb is a named function. Call it through `call(name, …)`
or `FUNCTIONS[name]`. A typo is KeyError — never a silent skip.

`cad.cam` is 10d. `cad.validate` / `cad.dfm` are Stage 8. `cad.deliver` is Stage 9.
`cad.crop` is still KeyError.
"""
from __future__ import annotations

from drawing_pipeline.cad.build import build as build_fn
from drawing_pipeline.cad.cam import cam as cam_fn
from drawing_pipeline.cad.deliver import deliver as deliver_fn
from drawing_pipeline.cad.dfm import dfm as dfm_fn
from drawing_pipeline.cad.dxf import flat_dxf as flat_dxf_fn
from drawing_pipeline.cad.features import features as features_fn
from drawing_pipeline.cad.sheetmetal import sheetmetal as sheetmetal_fn
from drawing_pipeline.cad.solve import dof as dof_fn, solve as solve_fn
from drawing_pipeline.cad.drawing import drawing as drawing_fn
from drawing_pipeline.cad.nest import nest_step as nest_step_fn
from drawing_pipeline.cad.preview import preview as preview_fn
from drawing_pipeline.cad.repair import (
    answered_the_check as answered_the_check_fn,
    hole_handshake as hole_handshake_fn,
    keeps_every_body as keeps_every_body_fn,
    verify_and_repair as verify_and_repair_fn,
)
from drawing_pipeline.cad.step import model_step as model_step_fn
from drawing_pipeline.cad.stl import model_stl as model_stl_fn
from drawing_pipeline.cad.standards import standards as standards_fn
from drawing_pipeline.cad.validate import validate as validate_fn


FUNCTIONS = {
    "cad.build": build_fn,
    "cad.solve": solve_fn,
    "cad.standards": standards_fn,
    "cad.sheetmetal": sheetmetal_fn,
    "cad.features": features_fn,
    "cad.dof": dof_fn,
    "cad.cam": cam_fn,
    "cad.validate": validate_fn,
    "cad.verify_and_repair": verify_and_repair_fn,
    "cad.repair_keeps_every_body": keeps_every_body_fn,
    "cad.repair_hole_handshake": hole_handshake_fn,
    "cad.repair_answered_the_check": answered_the_check_fn,
    "cad.dfm": dfm_fn,
    "cad.deliver": deliver_fn,
    "cad.flat_dxf": flat_dxf_fn,
    "cad.model_step": model_step_fn,
    "cad.drawing": drawing_fn,
    "cad.preview": preview_fn,
    "cad.model_stl": model_stl_fn,
    "cad.nest_step": nest_step_fn,
}


def call(name: str, *args, **kwargs):
    return FUNCTIONS[name](*args, **kwargs)


__all__ = ["FUNCTIONS", "call"]
