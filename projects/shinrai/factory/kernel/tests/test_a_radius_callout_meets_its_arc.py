"""A radius callout can be satisfied by the arc that satisfies it.

MEASURED 2026-09-13 on 596-260702-3147-BIN, whose sheet says `R4.5` and whose outline,
once re-seated, is built from arcs of exactly 4.5. The row still came back `unresolved`
and was counted as a hard `dimension_mismatch`: the resolved model flattens a path to
points, so the radius that IS in the shape had nowhere to be read from.

Only when every arc agrees. A profile carrying two different radii has no single answer
to "is R4.5 satisfied", and inventing one would hide the disagreement rather than report
it -- the same reason `resolve` declines to scale a path to fit a stated width.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.tolerance import build_tolerance_report


def _ir(radii, *, stated=4.5):
    segments = [
        {"kind": "line", "to": [9.0, 0.0]},
        {"kind": "line", "to": [9.0, 25.5]},
        {"kind": "arc", "to": [4.5, 30.0], "radius": radii[0], "sweep": "ccw"},
        {"kind": "arc", "to": [0.0, 25.5], "radius": radii[1], "sweep": "ccw"},
        {"kind": "line", "to": [0.0, 0.0]},
    ]
    return parse_sketch_ir({
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "path", "id": "outline", "start": [0.0, 0.0],
                      "closed": True, "segments": segments}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 9.0, "target": "outline.w"},
            {"type": "linear", "id": "h", "value": 30.0, "target": "outline.h"},
            {"type": "radius", "id": "r1", "value": stated, "target": "outline"},
        ],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 2.0}],
    }).ir


def _row(ir, rid="r1"):
    return next(r for r in build_tolerance_report(ir) if r["id"] == rid)


def test_the_arc_answers_the_callout() -> None:
    row = _row(_ir((4.5, 4.5)))
    assert row["resolved"] == 4.5
    assert row["ok"] is True, row


def test_an_arc_that_disagrees_is_reported() -> None:
    row = _row(_ir((6.0, 6.0), stated=4.5))
    assert row["resolved"] == 6.0
    assert row["ok"] is False, row


def test_two_different_radii_have_no_single_answer() -> None:
    """Neither arc may stand in for the pair: a shape that rounds two corners
    differently does not satisfy or refute one number."""
    row = _row(_ir((4.5, 2.0)))
    assert row["resolved"] is None, row


def test_a_dotted_target_is_left_to_the_resolver() -> None:
    """`outline.r` is a property lookup, not a whole-shape question, and this must not
    quietly answer for a spelling the resolver has its own rules about."""
    ir = _ir((4.5, 4.5))
    for dim in ir.dimensions:
        if dim.id == "r1":
            object.__setattr__(dim, "target", "outline.r")
    assert _row(ir)["resolved"] is None
