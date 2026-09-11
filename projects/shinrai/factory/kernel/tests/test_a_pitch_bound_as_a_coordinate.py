"""A centre-to-centre pitch the model bound as one hole's coordinate.

MEASURED 2026-09-11 on KS-225 (a 270 x 240 liner with two features 180 apart). The
vision lane placed both at x = 90 and emitted `180 -> h1.center.x`. 180 is not where
either feature sits; it is the distance between them. The number was read correctly and
attached to the wrong thing, and the verifier reported a hard `dimension_mismatch`
(requested 180, resolved 90) on it.

`reconcile_pitch_bound_as_coordinate` fires only when every one of its conditions is a
fact about the IR: two holes in a row, a dotted centre dimension that DISAGREES with its
hole, a value smaller than the span, and a symmetric pair that fits. These tests pin
each condition, so the rule cannot start moving holes that were placed on purpose.
"""
from __future__ import annotations

import copy

from factory_kernel.hole_normalize import (
    normalize_holes_in_plate,
    reconcile_pitch_bound_as_coordinate,
)


def _ir(holes, dims, w=270.0, h=240.0):
    holes, dims = copy.deepcopy(holes), copy.deepcopy(dims)   # fixtures are shared
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": w, "height": h}],
        "features": [dict(kind="hole", **hh) for hh in holes],
        "dimensions": dims, "ops": [], "metadata": {},
    }


def test_the_input_is_not_mutated() -> None:
    """A new IR comes back; the one passed in is exactly what it was."""
    ir = _ir(KS225_HOLES, [KS225_LIKE_DIM])
    before = copy.deepcopy(ir)
    reconcile_pitch_bound_as_coordinate(ir)
    assert ir == before


KS225_HOLES = [{"id": "h1", "center": [90.0, 220.0], "diameter": 18.0},
               {"id": "h2", "center": [90.0, 10.0], "diameter": 18.0}]
# the row is along y here (same x); the pitch the model mis-bound is the vertical one
KS225_LIKE_DIM = {"type": "linear", "id": "d1", "value": 180.0, "target": "h1.center.y",
                  "source": "vlm"}


def _centres(ir):
    return sorted(tuple(f["center"]) for f in ir["features"] if f["kind"] == "hole")


def test_the_pair_is_centred_on_the_pitch() -> None:
    out, notes = reconcile_pitch_bound_as_coordinate(_ir(KS225_HOLES, [KS225_LIKE_DIM]))
    assert _centres(out) == [(90.0, 30.0), (90.0, 210.0)], _centres(out)


def test_the_moved_holes_say_they_were_laid_out_on_a_read_spacing() -> None:
    out, _ = reconcile_pitch_bound_as_coordinate(_ir(KS225_HOLES, [KS225_LIKE_DIM]))
    assert {f["position_source"] for f in out["features"]} == {"pitch_centred"}


def test_the_dimension_no_longer_asserts_a_coordinate() -> None:
    out, _ = reconcile_pitch_bound_as_coordinate(_ir(KS225_HOLES, [KS225_LIKE_DIM]))
    dim = out["dimensions"][0]
    assert dim["type"] == "dimension" and dim.get("dim_type") == "pitch"
    assert out["metadata"]["hole_pitch_reconciled"]["value"] == 180.0


def test_the_operator_is_told() -> None:
    _, notes = reconcile_pitch_bound_as_coordinate(_ir(KS225_HOLES, [KS225_LIKE_DIM]))
    assert [n["code"] for n in notes] == ["hole_position"]


def test_the_horizontal_case_works_the_same_way() -> None:
    holes = [{"id": "h1", "center": [90.0, 120.0], "diameter": 18.0},
             {"id": "h2", "center": [90.0, 120.0], "diameter": 18.0}]
    dim = {"type": "linear", "id": "d1", "value": 180.0, "target": "h1.center.x",
           "source": "vlm"}
    out, _ = reconcile_pitch_bound_as_coordinate(_ir(holes, [dim]))
    assert _centres(out) == [(45.0, 120.0), (225.0, 120.0)]


# ── the conditions that keep it from moving deliberate holes ──────────────────────

def test_a_coordinate_that_matches_its_hole_is_left_alone() -> None:
    holes = [{"id": "h1", "center": [45.0, 120.0], "diameter": 18.0},
             {"id": "h2", "center": [225.0, 120.0], "diameter": 18.0}]
    dim = {"type": "linear", "id": "d1", "value": 45.0, "target": "h1.center.x",
           "source": "vlm"}
    ir = _ir(holes, [dim])
    out, notes = reconcile_pitch_bound_as_coordinate(copy.deepcopy(ir))
    assert _centres(out) == _centres(ir) and notes == []


def test_three_holes_are_not_a_pair() -> None:
    holes = KS225_HOLES + [{"id": "h3", "center": [90.0, 120.0], "diameter": 18.0}]
    ir = _ir(holes, [KS225_LIKE_DIM])
    out, notes = reconcile_pitch_bound_as_coordinate(copy.deepcopy(ir))
    assert _centres(out) == _centres(ir) and notes == []


def test_a_pair_stacked_on_the_pitch_axis_is_split_along_it() -> None:
    """KS-225 exactly: both at x = 90, the sheet's 180 bound to h1.center.x."""
    holes = [{"id": "h1", "center": [90.0, 220.0], "diameter": 18.0},
             {"id": "h2", "center": [90.0, 10.0], "diameter": 18.0}]
    dim = {"type": "linear", "id": "d1", "value": 180.0, "target": "h1.center.x",
           "source": "vlm"}
    out, notes = reconcile_pitch_bound_as_coordinate(_ir(holes, [dim]))
    assert _centres(out) == [(45.0, 220.0), (225.0, 10.0)], _centres(out)
    assert [n["code"] for n in notes] == ["hole_position"]


def test_a_stack_keeps_each_holes_other_coordinate() -> None:
    """The rule settles the axis the sheet spoke about and invents nothing on the other."""
    holes = [{"id": "h1", "center": [90.0, 220.0], "diameter": 18.0},
             {"id": "h2", "center": [90.0, 10.0], "diameter": 18.0}]
    dim = {"type": "linear", "id": "d1", "value": 180.0, "target": "h1.center.x",
           "source": "vlm"}
    out, _ = reconcile_pitch_bound_as_coordinate(_ir(holes, [dim]))
    assert sorted(f["center"][1] for f in out["features"]) == [10.0, 220.0]


def test_holes_not_in_a_row_are_not_a_pair() -> None:
    holes = [{"id": "h1", "center": [90.0, 220.0], "diameter": 18.0},
             {"id": "h2", "center": [150.0, 10.0], "diameter": 18.0}]
    ir = _ir(holes, [KS225_LIKE_DIM])
    out, notes = reconcile_pitch_bound_as_coordinate(copy.deepcopy(ir))
    assert _centres(out) == _centres(ir) and notes == []


def test_a_value_wider_than_the_plate_is_not_a_pitch() -> None:
    dim = dict(KS225_LIKE_DIM, value=500.0)
    ir = _ir(KS225_HOLES, [dim])
    out, notes = reconcile_pitch_bound_as_coordinate(copy.deepcopy(ir))
    assert _centres(out) == _centres(ir) and notes == []


def test_a_pair_that_would_not_fit_is_not_moved() -> None:
    """(240 - 230) / 2 = 5 mm from the edge, with a Ø18 hole: it does not fit."""
    dim = dict(KS225_LIKE_DIM, value=230.0)
    ir = _ir(KS225_HOLES, [dim])
    out, notes = reconcile_pitch_bound_as_coordinate(copy.deepcopy(ir))
    assert _centres(out) == _centres(ir) and notes == []


def test_an_undotted_dimension_is_not_a_coordinate_binding() -> None:
    dim = {"type": "linear", "id": "d1", "value": 180.0, "target": "h1", "source": "vlm"}
    ir = _ir(KS225_HOLES, [dim])
    out, notes = reconcile_pitch_bound_as_coordinate(copy.deepcopy(ir))
    assert _centres(out) == _centres(ir) and notes == []


def test_it_runs_inside_normalize_and_its_note_is_carried() -> None:
    out, notes = normalize_holes_in_plate(_ir(KS225_HOLES, [KS225_LIKE_DIM]))
    assert _centres(out) == [(90.0, 30.0), (90.0, 210.0)]
    assert any(n["code"] == "hole_position" for n in notes)
