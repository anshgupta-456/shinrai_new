"""CADIMPROVEMENTPLAN20260828 §5.3 — using the views the pipeline had already recorded.

``SourceView.entity_ids`` was filled with an empty list at every call site. The pipeline
knew a sheet had a front view and a side view and could not use the second to learn
anything the first did not show — which is exactly why a stepped shaft came out as a
flat plate: the profile is in one view, the steps are in the other, and nothing joined
them.

The rule that matters is the second one. When two views disagree, that is a question,
not an arithmetic problem: the average of a right number and a wrong number is a third
number that appears on no drawing, which is precisely what the bbox-citation moat exists
to make impossible.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

KERNEL = Path(__file__).resolve().parents[1]
if str(KERNEL) not in sys.path:
    sys.path.insert(0, str(KERNEL))

from factory_kernel.emit_cadquery import emit_cadquery
from factory_kernel.emit_openscad import emit_openscad
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.paths import path_points
from factory_kernel.view_fusion import (
    ShaftGeometryError,
    ShaftStep,
    ViewMeasurement,
    canonical_members,
    fuse_measurements,
    shaft_half_profile,
    shaft_ir,
    steps_from_views,
)


def _m(view, member, kind, value):
    return ViewMeasurement(view_id=view, member=member, kind=kind, value=value)


# ── agreement ───────────────────────────────────────────────────────────────

def test_one_reading_is_the_value() -> None:
    result = fuse_measurements([_m("v1", "plate", "linear", 100)])
    assert result.values == {("plate", "linear"): 100}
    assert result.conflicts == []


def test_two_views_that_agree_collapse_to_the_reading_not_the_mean() -> None:
    """Even among agreeing readings, the mean is a number that appears on no view."""
    result = fuse_measurements([
        _m("v1", "plate", "linear", 100.0),
        _m("v2", "plate", "linear", 100.4),
    ])
    assert result.values[("plate", "linear")] == 100.0
    assert result.conflicts == []


def test_readings_of_different_kinds_are_not_compared() -> None:
    result = fuse_measurements([
        _m("v1", "boss", "diameter", 30),
        _m("v2", "boss", "depth", 12),
    ])
    assert len(result.values) == 2 and result.conflicts == []


# ── disagreement ────────────────────────────────────────────────────────────

def test_two_views_that_disagree_produce_a_conflict_and_no_value() -> None:
    result = fuse_measurements([
        _m("v1", "plate", "linear", 100),
        _m("v2", "plate", "linear", 180),
    ])
    assert result.values == {}, "never a pick"
    assert len(result.conflicts) == 1
    assert result.conflicts[0].readings == (("v1", 100.0), ("v2", 180.0))


def test_the_conflict_is_a_clarify_in_both_languages_naming_both_readings() -> None:
    result = fuse_measurements([
        _m("v1", "plate", "linear", 100),
        _m("v2", "plate", "linear", 180),
    ])
    item = result.clarify[0]
    assert item.code == "view_conflict"
    assert "v1=100" in item.message_en and "v2=180" in item.message_en
    assert "not averaged" in item.message_en
    assert item.message_ja and "平均値は使用していません" in item.message_ja


def test_the_tolerance_is_relative_not_absolute() -> None:
    """0.4mm on a 100mm plate is rounding; 0.4mm on a 2mm gauge is a different sheet."""
    assert fuse_measurements([_m("a", "p", "linear", 100), _m("b", "p", "linear", 101)]).conflicts == []
    assert fuse_measurements([_m("a", "t", "thickness", 2), _m("b", "t", "thickness", 3)]).conflicts


def test_three_views_with_one_outlier_conflict_as_a_group() -> None:
    result = fuse_measurements([
        _m("v1", "p", "linear", 100),
        _m("v2", "p", "linear", 100),
        _m("v3", "p", "linear", 160),
    ])
    assert len(result.conflicts) == 1
    assert len(result.conflicts[0].readings) == 3
    assert result.conflicts[0].spread == 60


# ── correspondences: knowing the readings are about one feature ─────────────

def test_a_correspondence_makes_two_names_one_feature() -> None:
    """Without it, a disagreement is invisible — just two numbers on one sheet."""
    measurements = [_m("v1", "p1", "linear", 100), _m("v2", "p1_depth", "linear", 180)]
    assert fuse_measurements(measurements).conflicts == []

    result = fuse_measurements(measurements, [("v1/p1", "v2/p1_depth")])
    assert len(result.conflicts) == 1


def test_the_canonical_name_is_stable_whatever_order_they_arrive_in() -> None:
    """A trace that renames a feature between runs is a trace nobody can diff."""
    forward = canonical_members([("v1/b", "v2/a"), ("v2/a", "v3/c")])
    backward = canonical_members([("v3/c", "v2/a"), ("v2/a", "v1/b")])
    assert forward == backward
    assert set(forward.values()) == {"a"}


def test_a_bare_member_id_is_accepted_as_well_as_a_view_qualified_one() -> None:
    assert canonical_members([("p1", "v2/p1_depth")]) == {"p1": "p1", "p1_depth": "p1"}


# ── the stepped shaft ───────────────────────────────────────────────────────

def _shaft(steps):
    res = parse_sketch_ir(shaft_ir(steps))
    assert res.ok, res.errors
    return res.ir


def test_a_step_stack_becomes_a_revolved_solid_not_a_plate() -> None:
    """The wrong-FAMILY solid in which every dimension is real."""
    ir = _shaft([ShaftStep(20, 30), ShaftStep(30, 15), ShaftStep(16, 25)])
    assert ir.ops[0].kind == "revolve"
    assert ir.entities[0].kind == "path"
    assert "rotate_extrude" in emit_openscad(ir)
    cq = emit_cadquery(ir)
    assert ".revolve(" in cq
    compile(cq, "generated", "exec")


def test_the_profile_reaches_the_largest_radius_and_the_full_length() -> None:
    pts = path_points(shaft_half_profile([ShaftStep(20, 30), ShaftStep(30, 15), ShaftStep(16, 25)]))
    assert max(p[0] for p in pts) == 15.0, "the Ø30 step is a radius of 15"
    assert max(p[1] for p in pts) == 70.0, "30 + 15 + 25"
    assert min(p[0] for p in pts) == 0.0, "closed back down the axis, so it is a solid"


def test_a_shoulder_fillet_becomes_a_real_arc_in_the_step_lane() -> None:
    ir = _shaft([ShaftStep(20, 30), ShaftStep(30, 15, fillet=2)])
    assert ".threePointArc(" in emit_cadquery(ir)


def test_the_fillet_rounds_the_smaller_cylinder_on_a_step_up() -> None:
    """Getting the side backwards gives a bulge instead of a relief — which passes
    every dimensional check."""
    pts = path_points(shaft_half_profile([ShaftStep(20, 30), ShaftStep(30, 15, fillet=2)]))
    assert max(p[0] for p in pts) == 15.0, "the fillet must not exceed the larger radius"
    # the Ø20 run stops short of the shoulder, and the arc starts there
    assert any(abs(x - 10.0) < 1e-9 and abs(y - 28.0) < 1e-9 for x, y in pts)


def test_the_fillet_rounds_the_smaller_cylinder_on_a_step_down() -> None:
    pts = path_points(shaft_half_profile([ShaftStep(30, 15), ShaftStep(20, 30, fillet=2)]))
    assert max(p[0] for p in pts) == 15.0
    # the shoulder face stops short of the small cylinder, and the arc lands on it
    assert any(abs(x - 12.0) < 1e-9 and abs(y - 15.0) < 1e-9 for x, y in pts)


def test_a_fillet_too_big_for_its_shoulder_is_refused() -> None:
    """A fillet silently shrunk to fit is a stress concentration nobody signed off on."""
    with pytest.raises(ShaftGeometryError):
        shaft_half_profile([ShaftStep(20, 30), ShaftStep(22, 15, fillet=5)])


def test_a_fillet_longer_than_the_run_it_sits_in_is_refused() -> None:
    with pytest.raises(ShaftGeometryError):
        shaft_half_profile([ShaftStep(20, 3), ShaftStep(40, 20, fillet=4)])


def test_a_shaft_with_no_steps_or_a_bad_step_is_refused() -> None:
    with pytest.raises(ShaftGeometryError):
        shaft_half_profile([])
    with pytest.raises(ShaftGeometryError):
        shaft_half_profile([ShaftStep(0, 10)])
    with pytest.raises(ShaftGeometryError):
        shaft_half_profile([ShaftStep(10, 0)])


def test_pairing_lengths_with_diameters_refuses_to_guess() -> None:
    """Four diameters and three lengths is a drawing we have not finished reading."""
    assert steps_from_views([30, 15], [20, 30]) == [ShaftStep(20, 30), ShaftStep(30, 15)]
    with pytest.raises(ShaftGeometryError):
        steps_from_views([30, 15], [20, 30, 16])
