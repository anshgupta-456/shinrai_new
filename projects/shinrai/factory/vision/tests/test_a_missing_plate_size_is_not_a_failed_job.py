"""An ink lane with no plate size declines. It does not take the job down with it.

MEASURED 2026-09-13 on RK01-00-002. A run where the extent came back unset reached
`apply_cv_to_pipeline_ir` with `w_mm=None`, and three ink lanes -- the slot fitter, the
slot-length measurer and the corner reader -- were each called as `float(w_mm)`. The
first raised `TypeError: float() argument must be a string or a real number, not
'NoneType'`, which is not a declined lane: the job ended `status: failed`,
`entities: []`, and the operator got no geometry at all from a drawing that had been
read correctly on the previous run.

Every one of those lanes already declines on its own for a size of zero -- they measure
pixels against millimetres, and with no millimetres there is nothing to measure against.
The guard one block above them (`geom.holes and w_mm and h_mm`) asks exactly this
question before its own `float()`; these three were simply never asked it.

ALWAYS EMIT, NEVER CLAIM: a lane with nothing to do says so on the record
(`ink_lanes_skipped:no_plate_size`) and the part is still built.
"""
from __future__ import annotations

import ast
import inspect
import pathlib

import pytest

cv2 = pytest.importorskip("cv2")

from engineering_parser import cv_live  # noqa: E402

SRC = pathlib.Path(inspect.getfile(cv_live))


def _apply_body() -> ast.FunctionDef:
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "apply_cv_to_pipeline_ir":
            return node
    raise AssertionError("apply_cv_to_pipeline_ir not found")


def _guarded_calls() -> set[str]:
    """Ink lanes whose call sits inside a test of w_mm and h_mm."""
    out: set[str] = set()
    for node in ast.walk(_apply_body()):
        if not isinstance(node, ast.If):
            continue
        names = {n.id for n in ast.walk(node.test) if isinstance(n, ast.Name)}
        if not {"w_mm", "h_mm"} <= names:
            continue
        for call in ast.walk(node):
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name):
                out.add(call.func.id)
    return out


@pytest.mark.parametrize(
    "lane",
    ["fit_slots_from_ink", "measure_unread_slot_lengths", "round_corners_from_ink"],
)
def test_every_ink_lane_is_asked_for_a_size_first(lane: str) -> None:
    assert lane in _guarded_calls(), (
        f"{lane} is called without checking the plate size; float(None) ends the job"
    )


def test_each_lane_also_declines_on_its_own() -> None:
    """Defence in depth: the guard stops the call, and the lane stops itself. Neither
    alone is the contract -- a future caller will find these functions directly."""
    for lane in (cv_live.fit_slots_from_ink, cv_live.measure_unread_slot_lengths,
                 cv_live.round_corners_from_ink):
        src = inspect.getsource(lane)
        assert "w_mm <= 0" in src or "w_mm <= 0.0" in src, (
            f"{lane.__name__} must refuse a non-positive size itself"
        )


def test_the_skip_is_on_the_record() -> None:
    """A lane that did not run is a fact about the reading, not a silence."""
    src = inspect.getsource(cv_live.apply_cv_to_pipeline_ir)
    assert "ink_lanes_skipped:no_plate_size" in src, src[-1500:]
