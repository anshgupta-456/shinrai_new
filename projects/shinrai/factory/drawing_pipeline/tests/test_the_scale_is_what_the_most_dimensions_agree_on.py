"""§6.4 — the scale is what the MOST dimensions agree on.

`estimate_scale` took the MEDIAN and kept it only if the median's own
neighbourhood outvoted everything else. That refuses correctly when nothing
agrees — three spans at 781, 447 and 26.8 px/mm on `143-260302-5738-NGN-HX`
page 1 — and it ALSO refuses a page where several real dimensions agree with
each other while a crowd of junk spans does not.

MEASURED on `complex_drawing_2`: 20 bound ratios, FIVE of them agreeing at
about 4.85 px/mm and the rest scattered from 1.45 to 9.01. The median lands
in the scatter, so the page returned no scale while holding five independent
dimensions that agree. `complex_drawing_1` is the same shape at two of five.
"""
from __future__ import annotations

import pytest

from drawing_pipeline.geometry.binding import SCALE_AGREE, estimate_scale


def _rows(*values):
    return tuple({"px_per_mm": float(v), "region_id": f"r{i}"}
                 for i, v in enumerate(values))


def test_a_group_that_agrees_beats_a_median_in_the_scatter():
    """The `complex_drawing_2` shape. Restore the median rule and this goes
    red: the median sits at about 3.9, which nothing agrees with."""
    # The scatter is on ONE side of the agreeing group ON PURPOSE, so the
    # median lands at 4.2 -- in the scatter, agreeing with nothing. With the
    # group in the middle of the spread the median falls inside it and the
    # two rules cannot be told apart, which is how the first version of this
    # test let the old rule survive.
    out = estimate_scale(_rows(1.0, 1.4, 1.8, 2.2, 2.6, 3.0, 3.4, 3.8,
                               4.2, 4.5, 4.6,
                               4.75, 4.85, 4.85, 4.87, 4.88))
    assert out["px_per_mm"] == pytest.approx(4.85, rel=0.02)
    assert out["support"] >= 5
    assert out["disagreed"] is False


def test_nothing_agreeing_is_still_no_scale():
    """MEASURED on 143-NGN page 1: 781, 447 and 26.8 px/mm. Every group has
    ONE member, so there is no agreement and the refusal must stand -- a
    confident wrong number is worse than an honest absence (L-018)."""
    out = estimate_scale(_rows(7.81, 4.47, 2.68))
    assert out["px_per_mm"] is None
    assert out["disagreed"] is True
    assert out["rejected_px_per_mm"] is not None, "the refused value is recorded"


def test_a_lone_ratio_still_stands():
    """It has nothing to be outvoted by. `normaldrawing_1` reaches its scale
    this way, on one binding."""
    out = estimate_scale(_rows(2.187))
    assert out["px_per_mm"] == pytest.approx(2.187)
    assert out["support"] == 1
    assert out["disagreed"] is False


def test_one_ratio_out_of_many_is_not_a_lone_ratio():
    """The exemption above is about having no rivals, not about being
    first. Picking a singleton from a crowd is picking arbitrarily."""
    out = estimate_scale(_rows(1.0, 2.0, 3.0, 4.0, 5.0))
    assert out["px_per_mm"] is None
    assert out["disagreed"] is True


def test_two_equal_groups_that_disagree_are_two_scales_not_a_vote():
    """A CAD sheet with an enlarged detail view genuinely carries two
    scales. Picking the one that sorted first would be a coin flip."""
    out = estimate_scale(_rows(2.50, 2.55, 6.40, 6.50))
    assert out["px_per_mm"] is None
    assert out["disagreed"] is True


def test_the_group_that_wins_names_the_rest_as_outliers():
    out = estimate_scale(_rows(2.00, 2.01, 2.02, 6.00))
    assert out["px_per_mm"] == pytest.approx(2.01, rel=0.02)
    assert out["support"] == 3
    assert out["outliers"] == ("r3",)


def test_agreement_is_relative_so_it_means_the_same_at_any_scale():
    """`SCALE_AGREE` is a FRACTION. A 4 % spread at 0.5 px/mm is 0.02 and at
    50 px/mm is 2.0, and both are the same statement about agreement."""
    small = estimate_scale(_rows(0.500, 0.505, 0.510, 9.0))
    large = estimate_scale(_rows(50.0, 50.5, 51.0, 900.0))
    assert small["support"] == large["support"] == 3
    # The CENTRE must come from the agreeing group at either scale. An
    # absolute tolerance leaves every large ratio in a group of its own, so
    # the centre becomes whichever one sorted first.
    assert small["px_per_mm"] == pytest.approx(0.505, rel=0.01)
    assert large["px_per_mm"] == pytest.approx(50.5, rel=0.01)
    assert SCALE_AGREE < 0.2
