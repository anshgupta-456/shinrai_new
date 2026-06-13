"""Billion-dollar-grade unit tests for shinrai_ingest.coords — THE single
coordinate-conversion module (INGEST-PLAN step 3, §6.1).

Pure, hermetic, deterministic: coords.py touches NO network/db/subprocess/fs,
so there is nothing to mock — these tests exercise every exported function,
every branch, happy/edge/error/boundary paths, and the TRUST-relevant
invariant that a canonical bbox is [x0,y0,x1,y1], top-left origin, points.

A wrong coordinate convention renders WRONG without erroring (only the
golden-overlay fixture in test_coords.py can see that); here we lock the
*math contract* every parser lane depends on, so a regression in the flip /
scale / clamp logic trips a fast unit gate before the slow render gate.
"""
from __future__ import annotations

import math

import pytest

from shinrai_ingest.coords import (
    BBox,
    clamp_to_page,
    odl_to_canonical,
    pixels_to_points,
    points_to_pixels,
    validate_bbox,
)


# ---------------------------------------------------------------------------
# validate_bbox — the strict canonical-bbox gate every other fn funnels through
# ---------------------------------------------------------------------------


def test_validate_bbox_happy_returns_list_of_floats():
    out = validate_bbox([1, 2, 3, 4])
    assert out == [1.0, 2.0, 3.0, 4.0]
    assert isinstance(out, list)
    assert all(isinstance(v, float) for v in out)


def test_validate_bbox_accepts_tuple_input():
    assert validate_bbox((1.0, 2.0, 3.0, 4.0)) == [1.0, 2.0, 3.0, 4.0]


def test_validate_bbox_coerces_ints_to_floats():
    out = validate_bbox([0, 0, 10, 20])
    assert out == [0.0, 0.0, 10.0, 20.0]
    assert all(type(v) is float for v in out)


def test_validate_bbox_allows_zero_origin():
    # 0 is non-negative and finite; origin-anchored boxes are legal.
    assert validate_bbox([0, 0, 1, 1]) == [0.0, 0.0, 1.0, 1.0]


def test_validate_bbox_allows_string_numbers_via_float_coercion():
    # the implementation does float(v) — numeric strings coerce cleanly.
    assert validate_bbox(["0", "0", "10", "20"]) == [0.0, 0.0, 10.0, 20.0]


@pytest.mark.parametrize("n", [0, 1, 2, 3, 5, 6])
def test_validate_bbox_wrong_arity_raises(n):
    with pytest.raises(ValueError, match="must have 4 elements"):
        validate_bbox([1.0] * n)


def test_validate_bbox_wrong_arity_message_reports_count():
    with pytest.raises(ValueError) as ei:
        validate_bbox([1, 2, 3])
    assert "got 3" in str(ei.value)


def test_validate_bbox_rejects_negative_x0():
    with pytest.raises(ValueError, match="negative"):
        validate_bbox([-1, 0, 10, 10])


def test_validate_bbox_rejects_negative_y0():
    with pytest.raises(ValueError, match="negative"):
        validate_bbox([0, -0.0001, 10, 10])


def test_validate_bbox_rejects_negative_x1():
    with pytest.raises(ValueError, match="negative"):
        validate_bbox([0, 0, -10, 10])


def test_validate_bbox_rejects_negative_y1():
    with pytest.raises(ValueError, match="negative"):
        validate_bbox([0, 0, 10, -10])


@pytest.mark.parametrize(
    "bad",
    [
        [0, 0, float("inf"), 10],
        [0, 0, 10, float("inf")],
        [float("nan"), 0, 10, 10],
        [0, float("nan"), 10, 10],
        [0, 0, float("-inf"), 10],
    ],
)
def test_validate_bbox_rejects_non_finite(bad):
    with pytest.raises(ValueError):
        validate_bbox(bad)


def test_validate_bbox_non_finite_checked_before_negative_for_neg_inf():
    # -inf is both non-finite and "< 0"; isfinite is checked first, so the
    # message is the non-finite one. Locks branch ordering.
    with pytest.raises(ValueError, match="non-finite"):
        validate_bbox([0, 0, float("-inf"), 10])


def test_validate_bbox_rejects_x0_equal_x1():
    # degenerate (zero width) — strict less-than required.
    with pytest.raises(ValueError, match="not normalized"):
        validate_bbox([10, 0, 10, 20])


def test_validate_bbox_rejects_y0_equal_y1():
    with pytest.raises(ValueError, match="not normalized"):
        validate_bbox([0, 20, 30, 20])


def test_validate_bbox_rejects_x0_greater_than_x1():
    with pytest.raises(ValueError, match="not normalized"):
        validate_bbox([120, 0, 50, 20])


def test_validate_bbox_rejects_y0_greater_than_y1():
    with pytest.raises(ValueError, match="not normalized"):
        validate_bbox([0, 60, 30, 40])


def test_validate_bbox_tiny_positive_extent_passes():
    # boundary: just-above-equal widths/heights are accepted.
    out = validate_bbox([0.0, 0.0, 1e-9, 1e-9])
    assert out == [0.0, 0.0, 1e-9, 1e-9]


def test_validate_bbox_does_not_mutate_input():
    src = [1, 2, 3, 4]
    validate_bbox(src)
    assert src == [1, 2, 3, 4]  # original list untouched
    assert validate_bbox(src) is not src  # returns a fresh list


# ---------------------------------------------------------------------------
# odl_to_canonical — the ONE bottom-left → top-left flip in the whole tree
# ---------------------------------------------------------------------------


def test_odl_flip_basic():
    # ODL [left, bottom, right, top] on a 100pt page → top-left canonical.
    assert odl_to_canonical([50, 40, 120, 60], 100) == [50.0, 40.0, 120.0, 60.0]


def test_odl_flip_asymmetric():
    # bottom=10..top=30 on a 200pt page → y0 = 200-30 = 170, y1 = 200-10 = 190
    assert odl_to_canonical([0, 10, 5, 30], 200) == [0.0, 170.0, 5.0, 190.0]


def test_odl_flip_formula_general():
    left, bottom, right, top, h = 12.0, 30.0, 88.0, 130.0, 200.0
    out = odl_to_canonical([left, bottom, right, top], h)
    assert out == [left, h - top, right, h - bottom]
    assert out == [12.0, 70.0, 88.0, 170.0]


def test_odl_flip_uses_displayed_height_for_rotated_pages():
    # /Rotate 90 MediaBox 100x200 displays as 200x100 — caller passes displayed
    # height (100); the flip must use that, never guess from the bbox.
    assert odl_to_canonical([20, 30, 80, 70], 100) == [20.0, 30.0, 80.0, 70.0]


def test_odl_flip_box_touching_page_top_gives_zero_y0():
    # top == page_height → y0 = 0 (box flush with the displayed top edge).
    assert odl_to_canonical([10, 50, 20, 100], 100) == [10.0, 0.0, 20.0, 50.0]


def test_odl_flip_box_touching_page_bottom_gives_y1_equal_height():
    # bottom == 0 → y1 == page_height (box flush with the displayed bottom).
    assert odl_to_canonical([10, 0, 20, 40], 100) == [10.0, 60.0, 20.0, 100.0]


def test_odl_wrong_arity_raises_with_odl_specific_message():
    with pytest.raises(ValueError, match="ODL bbox must have 4 elements"):
        odl_to_canonical([1, 2, 3], 100)


@pytest.mark.parametrize("n", [0, 2, 3, 5])
def test_odl_wrong_arity_various(n):
    with pytest.raises(ValueError, match="ODL bbox must have 4 elements"):
        odl_to_canonical([1.0] * n, 100)


def test_odl_flip_rejects_top_exceeding_height_via_negative_y0():
    # top > page_height → page_height - top < 0 → validate_bbox rejects negative.
    with pytest.raises(ValueError, match="negative"):
        odl_to_canonical([0, 10, 5, 150], 100)


def test_odl_flip_rejects_inverted_bottom_top_via_normalization():
    # bottom > top in ODL → after flip y0 > y1 → "not normalized".
    with pytest.raises(ValueError, match="not normalized"):
        odl_to_canonical([0, 60, 5, 40], 100)


def test_odl_flip_rejects_inverted_left_right():
    with pytest.raises(ValueError, match="not normalized"):
        odl_to_canonical([80, 10, 20, 30], 100)


def test_odl_flip_rejects_non_finite_height():
    with pytest.raises(ValueError, match="non-finite"):
        odl_to_canonical([0, 10, 5, 30], float("inf"))


def test_odl_flip_rejects_nan_input():
    with pytest.raises(ValueError):
        odl_to_canonical([float("nan"), 10, 5, 30], 100)


def test_odl_flip_accepts_tuple():
    assert odl_to_canonical((50, 40, 120, 60), 100) == [50.0, 40.0, 120.0, 60.0]


def test_odl_flip_zero_height_collapses_to_negative():
    # page_height 0 → both flipped y become negatives (unless already 0) → reject.
    with pytest.raises(ValueError):
        odl_to_canonical([0, 10, 5, 30], 0)


# ---------------------------------------------------------------------------
# pixels_to_points — raster/OCR px (top-left) → canonical points
# ---------------------------------------------------------------------------


def test_pixels_to_points_72dpi_is_identity():
    # at 72 dpi, 1px == 1pt.
    assert pixels_to_points([0, 0, 100, 200], 72) == pytest.approx([0, 0, 100, 200])


def test_pixels_to_points_150dpi_scale():
    # 150 dpi: pt = px * 72/150
    assert pixels_to_points([0, 0, 150, 150], 150) == pytest.approx([0, 0, 72, 72])


def test_pixels_to_points_300dpi_scale():
    assert pixels_to_points([0, 0, 300, 600], 300) == pytest.approx([0, 0, 72, 144])


def test_pixels_to_points_validates_output():
    # an inverted px box yields an inverted pt box → validate_bbox rejects.
    with pytest.raises(ValueError, match="not normalized"):
        pixels_to_points([100, 0, 10, 50], 150)


def test_pixels_to_points_rejects_negative_input():
    with pytest.raises(ValueError, match="negative"):
        pixels_to_points([-1, 0, 10, 10], 150)


@pytest.mark.parametrize("dpi", [0, -1, -150, -0.0])
def test_pixels_to_points_dpi_must_be_positive(dpi):
    with pytest.raises(ValueError, match="dpi must be positive"):
        pixels_to_points([0, 0, 10, 10], dpi)


def test_pixels_to_points_fractional_dpi_scales():
    # 36 dpi → pt = px * 72/36 = px * 2
    assert pixels_to_points([0, 0, 10, 20], 36) == pytest.approx([0, 0, 20, 40])


def test_pixels_to_points_accepts_tuple():
    assert pixels_to_points((0, 0, 72, 72), 72) == pytest.approx([0, 0, 72, 72])


# ---------------------------------------------------------------------------
# points_to_pixels — canonical points → px (for crops / overlay)
# ---------------------------------------------------------------------------


def test_points_to_pixels_72dpi_is_identity():
    assert points_to_pixels([0, 0, 100, 200], 72) == pytest.approx([0, 0, 100, 200])


def test_points_to_pixels_150dpi_scale():
    assert points_to_pixels([0, 0, 72, 72], 150) == pytest.approx([0, 0, 150, 150])


def test_points_to_pixels_300dpi_scale():
    assert points_to_pixels([0, 0, 72, 144], 300) == pytest.approx([0, 0, 300, 600])


def test_points_to_pixels_validates_input_first():
    # bad input bbox is rejected before scaling.
    with pytest.raises(ValueError, match="not normalized"):
        points_to_pixels([100, 0, 10, 50], 150)


def test_points_to_pixels_rejects_negative_input():
    with pytest.raises(ValueError, match="negative"):
        points_to_pixels([0, 0, -10, 10], 150)


@pytest.mark.parametrize("dpi", [0, -1, -150])
def test_points_to_pixels_dpi_must_be_positive(dpi):
    with pytest.raises(ValueError, match="dpi must be positive"):
        points_to_pixels([0, 0, 10, 10], dpi)


def test_points_to_pixels_returns_plain_list_not_revalidated():
    # output may exceed page but is NOT re-validated (it's px, contract is just scale).
    out = points_to_pixels([0, 0, 1, 1], 72)
    assert out == [0.0, 0.0, 1.0, 1.0]
    assert isinstance(out, list)


def test_points_to_pixels_accepts_tuple():
    assert points_to_pixels((0, 0, 72, 72), 72) == pytest.approx([0, 0, 72, 72])


# ---------------------------------------------------------------------------
# round-trip invariants — the whole point of a single conversion module
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dpi", [72.0, 96.0, 150.0, 300.0, 600.0])
def test_pixel_point_round_trip_identity(dpi):
    box = [50.0, 40.0, 120.0, 60.0]
    assert pixels_to_points(points_to_pixels(box, dpi), dpi) == pytest.approx(box)


@pytest.mark.parametrize("dpi", [72.0, 150.0, 300.0])
def test_point_pixel_round_trip_identity(dpi):
    px = [0.0, 0.0, 300.0, 600.0]
    # px → pt → px must round-trip too.
    assert points_to_pixels(pixels_to_points(px, dpi), dpi) == pytest.approx(px)


def test_odl_flip_is_its_own_inverse():
    # flipping twice with the same height returns the ODL ordering's geometry:
    # applying the flip to canonical [x0, h-top, x1, h-bottom] returns ODL.
    h = 200.0
    odl = [12.0, 30.0, 88.0, 130.0]
    canon = odl_to_canonical(odl, h)
    # re-feeding canon as if it were ODL flips back symmetrically
    back = odl_to_canonical(canon, h)
    assert back == odl


# ---------------------------------------------------------------------------
# clamp_to_page — clip a canonical bbox to the displayed page rect
# ---------------------------------------------------------------------------


def test_clamp_overflowing_box_to_page():
    assert clamp_to_page([10, 10, 500, 500], 200, 100) == [10.0, 10.0, 200.0, 100.0]


def test_clamp_box_already_inside_is_unchanged():
    assert clamp_to_page([10, 20, 30, 40], 200, 100) == [10.0, 20.0, 30.0, 40.0]


def test_clamp_box_exactly_on_edges_unchanged():
    assert clamp_to_page([0, 0, 200, 100], 200, 100) == [0.0, 0.0, 200.0, 100.0]


def test_clamp_rejects_input_that_fails_validation():
    # clamp validates input first — an inverted input bbox is rejected.
    with pytest.raises(ValueError, match="not normalized"):
        clamp_to_page([100, 0, 10, 50], 200, 100)


def test_clamp_rejects_negative_input():
    with pytest.raises(ValueError, match="negative"):
        clamp_to_page([-5, 0, 10, 10], 200, 100)


def test_clamp_collapsing_to_zero_width_raises_on_output_validation():
    # a box entirely to the right of the page clamps x0=x1=page_width → zero
    # width → output validate_bbox rejects "not normalized" (fail-closed).
    with pytest.raises(ValueError, match="not normalized"):
        clamp_to_page([250, 10, 300, 50], 200, 100)


def test_clamp_collapsing_to_zero_height_raises():
    # box entirely below the page → y0=y1=page_height → zero height → reject.
    with pytest.raises(ValueError, match="not normalized"):
        clamp_to_page([10, 150, 50, 200], 200, 100)


def test_clamp_partial_horizontal_overflow():
    # x1 beyond page → clipped to width, rest preserved.
    assert clamp_to_page([10, 10, 250, 50], 200, 100) == [10.0, 10.0, 200.0, 50.0]


def test_clamp_partial_vertical_overflow():
    assert clamp_to_page([10, 10, 50, 250], 200, 100) == [10.0, 10.0, 50.0, 100.0]


def test_clamp_does_not_lift_negatives_because_validate_runs_first():
    # the inner min/max(...,0.0) would lift a negative, but validate_bbox is
    # called on the INPUT first and rejects negatives — so that branch of the
    # max() is effectively unreachable. Lock that ordering.
    with pytest.raises(ValueError, match="negative"):
        clamp_to_page([-1, -1, 10, 10], 200, 100)


def test_clamp_accepts_tuple():
    assert clamp_to_page((10, 10, 500, 500), 200, 100) == [10.0, 10.0, 200.0, 100.0]


def test_clamp_with_zero_page_dims_collapses_and_rejects():
    with pytest.raises(ValueError):
        clamp_to_page([1, 1, 2, 2], 0, 0)


# ---------------------------------------------------------------------------
# module contract / surface
# ---------------------------------------------------------------------------


def test_bbox_type_alias_is_list_of_float():
    # BBox = list[float] → a parametrized generic alias whose origin is list.
    import typing

    assert typing.get_origin(BBox) is list
    assert typing.get_args(BBox) == (float,)


def test_all_exports_are_callable():
    for fn in (validate_bbox, odl_to_canonical, pixels_to_points, points_to_pixels, clamp_to_page):
        assert callable(fn)


def test_canonical_origin_is_top_left_not_bottom_left():
    # TRUST invariant: a box near the displayed TOP must have a SMALL y0.
    # ODL reports it with a LARGE 'top' (near page height); the flip must
    # turn that into a small canonical y0 (top-left origin).
    page_h = 800.0
    near_top_odl = [0, 760, 100, 790]  # high up the page in bottom-left coords
    canon = odl_to_canonical(near_top_odl, page_h)
    assert canon[1] < 50  # y0 small → near the displayed top
    assert canon[3] < 50


# ===========================================================================
# ADVERSARIAL GAP-FILL — branches/edges/invariants the first pass missed.
# Every behavior below was confirmed empirically against the unmodified
# source before being asserted; none weakens an existing assertion.
# ===========================================================================


# --- validate_bbox: bool is an int subclass (silent coercion) -------------


def test_validate_bbox_coerces_bools_via_float():
    # CAUTION CONTRACT: Python bool is a subclass of int, so float(True)==1.0
    # and float(False)==0.0 — a [False,False,True,True] box validates to the
    # unit box. This is a latent footgun (a parser handing bools would not
    # error); lock the documented behavior so any future strictening is a
    # deliberate, test-visible change.
    assert validate_bbox([False, False, True, True]) == [0.0, 0.0, 1.0, 1.0]


def test_validate_bbox_mixed_bool_and_number():
    assert validate_bbox([0, False, True, 5]) == [0.0, 0.0, 1.0, 5.0]


# --- validate_bbox: float() coercion failures stay ValueError -------------


def test_validate_bbox_non_numeric_string_raises_value_error():
    # float("abc") raises ValueError — the fail-closed promise holds for
    # garbage strings (still a ValueError, just from float() not our message).
    with pytest.raises(ValueError):
        validate_bbox(["abc", 0, 10, 10])


def test_validate_bbox_scientific_notation_strings_coerce():
    # numeric strings incl. scientific notation coerce cleanly.
    assert validate_bbox(["1e1", "0", "2e1", "30"]) == [10.0, 0.0, 20.0, 30.0]


def test_validate_bbox_whitespace_padded_numeric_strings_coerce():
    assert validate_bbox([" 1 ", " 2 ", " 3 ", " 4 "]) == [1.0, 2.0, 3.0, 4.0]


def test_validate_bbox_none_element_raises_type_error():
    # float(None) raises TypeError — a None slipping into a coord position is
    # surfaced (not silently zeroed). Lock that it is NOT swallowed.
    with pytest.raises(TypeError):
        validate_bbox([None, 0, 10, 10])


# --- validate_bbox: unsized input cannot reach the ValueError gate --------


def test_validate_bbox_generator_input_raises_type_error_not_value_error():
    # FAIL-CLOSED LIMIT: the validator's ValueError contract presumes a SIZED
    # (list/tuple) input — len() on a bare iterator raises TypeError. Callers
    # must pass a materialized sequence; lock that an iterator does NOT pass.
    with pytest.raises(TypeError):
        validate_bbox(iter([1, 2, 3, 4]))


# --- validate_bbox: every coordinate position checked for non-finite ------


@pytest.mark.parametrize("idx", [0, 1, 2, 3])
def test_validate_bbox_non_finite_in_each_position_rejected(idx):
    box = [1.0, 2.0, 30.0, 40.0]
    box[idx] = float("nan")
    with pytest.raises(ValueError, match="non-finite"):
        validate_bbox(box)


@pytest.mark.parametrize("idx", [0, 1, 2, 3])
def test_validate_bbox_positive_inf_in_each_position_rejected(idx):
    box = [1.0, 2.0, 30.0, 40.0]
    box[idx] = float("inf")
    with pytest.raises(ValueError, match="non-finite"):
        validate_bbox(box)


def test_validate_bbox_nan_x1_reports_non_finite_not_normalized():
    # nan in x1: isfinite(nan) is False so the non-finite branch fires BEFORE
    # the (x0<x1) normalization check (nan comparisons are all False). Lock
    # that the error is the non-finite one, never a misleading "not normalized".
    with pytest.raises(ValueError, match="non-finite"):
        validate_bbox([0, 0, float("nan"), 10])


# --- odl_to_canonical: non-finite propagation through the flip ------------


def test_odl_flip_rejects_inf_top():
    with pytest.raises(ValueError, match="non-finite"):
        odl_to_canonical([0, 10, 5, float("inf")], 100)


def test_odl_flip_rejects_nan_height():
    # page_height nan → flipped y are nan → non-finite reject (not silent).
    with pytest.raises(ValueError, match="non-finite"):
        odl_to_canonical([0, 10, 5, 30], float("nan"))


def test_odl_flip_rejects_negative_height():
    # a negative displayed height is nonsense → flip yields h - top < 0 → reject.
    with pytest.raises(ValueError, match="negative"):
        odl_to_canonical([0, 10, 5, 30], -100)


def test_odl_flip_rejects_negative_left():
    # negative left survives the flip unchanged → validate rejects negative.
    with pytest.raises(ValueError, match="negative"):
        odl_to_canonical([-5, 10, 20, 30], 100)


def test_odl_flip_bool_height_coerces():
    # page_height True → 1.0; only a box flush with the top survives.
    assert odl_to_canonical([0, 0, 5, 1], True) == [0.0, 0.0, 5.0, 1.0]


# --- pixels_to_points: non-finite px input + pathological dpi -------------


def test_pixels_to_points_rejects_inf_px_input():
    with pytest.raises(ValueError, match="non-finite"):
        pixels_to_points([0, 0, float("inf"), 10], 150)


def test_pixels_to_points_nan_dpi_not_rejected_by_guard_but_output_caught():
    # GUARD GAP DOCUMENTED: nan<=0 is False, so the `dpi must be positive`
    # guard does NOT fire for nan — scale becomes nan, every coord becomes nan,
    # and the OUTPUT validate_bbox catches it as non-finite. Fail-closed holds
    # via the funnel, not the guard. Lock both the guard-miss and the catch.
    with pytest.raises(ValueError, match="non-finite"):
        pixels_to_points([0, 0, 10, 10], float("nan"))


def test_pixels_to_points_inf_dpi_collapses_to_zero_then_rejected():
    # inf dpi → scale 72/inf == 0.0 → all coords 0 → zero-extent → "not
    # normalized" (NOT non-finite). Lock the exact failure mode.
    with pytest.raises(ValueError, match="not normalized"):
        pixels_to_points([0, 0, 10, 10], float("inf"))


def test_pixels_to_points_dpi_nan_is_not_caught_by_positive_guard():
    # narrower assertion of the guard miss: prove the message is NOT the dpi
    # guard message (it slips past to output validation instead).
    with pytest.raises(ValueError) as ei:
        pixels_to_points([0, 0, 10, 10], float("nan"))
    assert "dpi must be positive" not in str(ei.value)


# --- points_to_pixels: output is NOT revalidated (real silent-wrong gap) --


def test_points_to_pixels_inf_dpi_emits_non_finite_pixels_silently():
    # CONTRACT GAP LOCKED: points_to_pixels validates the INPUT then scales,
    # but does NOT revalidate the OUTPUT (px contract = "just scale"). With an
    # inf dpi the guard misses (inf<=0 False) and the result is a silently
    # non-finite px box. This is the one place a wrong-but-no-error value can
    # escape — assert it explicitly so any future hardening is test-visible.
    out = points_to_pixels([0, 0, 10, 10], float("inf"))
    assert out[0] != out[0]  # nan (0*inf)
    assert math.isinf(out[2]) and math.isinf(out[3])


def test_points_to_pixels_nan_dpi_emits_all_nan_pixels_silently():
    out = points_to_pixels([0, 0, 10, 10], float("nan"))
    assert all(v != v for v in out)  # every coord nan, no error raised


def test_points_to_pixels_does_not_revalidate_normalization_of_output():
    # even a perfectly valid input scaled by a huge dpi stays un-revalidated;
    # output simply scales (already implied, here we lock no ValueError path).
    out = points_to_pixels([1, 1, 2, 2], 7200)
    assert out == pytest.approx([100, 100, 200, 200])


def test_points_to_pixels_rejects_non_finite_input_before_scaling():
    with pytest.raises(ValueError, match="non-finite"):
        points_to_pixels([0, 0, float("inf"), 10], 150)


# --- clamp_to_page: degenerate / non-finite page dimensions ---------------


def test_clamp_negative_page_dims_force_negative_output_rejected():
    # negative page_width: min(max(x,0), -w) → the min picks the negative dim
    # → negative output coord → fail-closed reject. Locks the clip-math branch
    # where the upper bound is itself out of range.
    with pytest.raises(ValueError, match="negative"):
        clamp_to_page([10, 10, 50, 50], -5, -5)


def test_clamp_negative_width_only_rejected():
    with pytest.raises(ValueError, match="negative"):
        clamp_to_page([10, 10, 50, 50], -5, 100)


def test_clamp_nan_page_dims_pass_through_silently_documented():
    # SILENT-WRONG GAP DOCUMENTED: with nan page dims, min(max(x,0.0), nan)
    # returns the non-nan operand (Python min returns its first arg on a nan
    # comparison), so the box passes UNCHANGED with no error. clamp_to_page
    # cannot defend against a nan page rect — callers must validate page dims
    # upstream. Lock the current behavior so a future fix is test-visible.
    assert clamp_to_page([10, 10, 50, 50], float("nan"), float("nan")) == [
        10.0,
        10.0,
        50.0,
        50.0,
    ]


def test_clamp_inf_page_dims_leave_box_unchanged():
    # inf page rect → nothing to clip → box returned as-is (still valid).
    assert clamp_to_page([10, 10, 50, 50], float("inf"), float("inf")) == [
        10.0,
        10.0,
        50.0,
        50.0,
    ]


def test_clamp_zero_width_only_collapses_x_and_rejects():
    # page_width 0 but height fine → x0=x1=0 → zero width → reject.
    with pytest.raises(ValueError, match="not normalized"):
        clamp_to_page([10, 10, 50, 50], 0, 100)


def test_clamp_zero_height_only_collapses_y_and_rejects():
    with pytest.raises(ValueError, match="not normalized"):
        clamp_to_page([10, 10, 50, 50], 200, 0)


def test_clamp_box_starting_exactly_at_page_edge_collapses():
    # x0 == page_width exactly → after clamp x0 == x1 == width → zero width.
    with pytest.raises(ValueError, match="not normalized"):
        clamp_to_page([200, 10, 250, 50], 200, 100)


def test_clamp_partial_left_top_underflow_against_inside_box():
    # box fully inside is untouched even with generous page; locks min/max no-op.
    assert clamp_to_page([0.5, 0.5, 199.5, 99.5], 200, 100) == pytest.approx(
        [0.5, 0.5, 199.5, 99.5]
    )


# --- round-trip / TRUST invariants — extra rigor --------------------------


def test_odl_double_flip_identity_asymmetric_box():
    # the self-inverse property on a deliberately asymmetric box + odd height.
    h = 333.0
    odl = [3.5, 11.25, 47.75, 200.0]
    assert odl_to_canonical(odl_to_canonical(odl, h), h) == odl


@pytest.mark.parametrize("dpi", [72.0, 96.0, 150.0, 200.0, 300.0, 600.0, 1200.0])
def test_px_pt_round_trip_irrational_box(dpi):
    box = [13.37, 42.0, 113.37, 242.0]
    assert pixels_to_points(points_to_pixels(box, dpi), dpi) == pytest.approx(box)


def test_clamp_is_idempotent_on_already_clamped_box():
    once = clamp_to_page([10, 10, 500, 500], 200, 100)
    twice = clamp_to_page(once, 200, 100)
    assert once == twice == [10.0, 10.0, 200.0, 100.0]


def test_canonical_origin_box_at_displayed_bottom_has_large_y():
    # complement of the top-left TRUST test: a box at the displayed BOTTOM
    # (ODL bottom near 0) must have a LARGE canonical y (near page height).
    page_h = 800.0
    near_bottom_odl = [0, 5, 100, 40]
    canon = odl_to_canonical(near_bottom_odl, page_h)
    assert canon[1] > page_h - 50
    assert canon[3] > page_h - 50
