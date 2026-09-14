"""A stated radius outranks a measured one; the measurement still says WHICH corners.

MEASURED 2026-09-13 on 4117-260702-1322-NGN. Its sheet states `R6`, and reading the
corners off the ink measures 6.11 on all four -- 1.8 % apart, which is a good
confirmation that the reader works and still the wrong number to build from. A callout
is rank 5 evidence and a CV measurement is rank 4; letting the measurement win inverts
the order the whole reader is built on, and the tolerance band is 0.05 mm, so the part
would then disagree with its own drawing by more than twice it.

The measurement keeps the job it is better at. A stated radius never says which corners
it applies to -- 590-260625-9253-MH rounds only its top two -- and the ink does.
"""
from __future__ import annotations

from engineering_parser.cv_live import _stated_outline_radius


def _ir(dims):
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "width": 40.0, "height": 50.0}],
        "dimensions": dims,
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.0}],
    }


def test_a_stated_radius_is_found() -> None:
    assert _stated_outline_radius(
        _ir([{"type": "radius", "id": "r1", "value": 6.0, "target": "plate"}]), "plate"
    ) == 6.0


def test_the_dotted_spelling_is_the_same_radius() -> None:
    assert _stated_outline_radius(
        _ir([{"type": "radius", "id": "r1", "value": 6.0, "target": "plate.r"}]), "plate"
    ) == 6.0


def test_a_radius_for_another_shape_is_not_this_one() -> None:
    assert _stated_outline_radius(
        _ir([{"type": "radius", "id": "r1", "value": 6.0, "target": "boss"}]), "plate"
    ) is None


def test_a_diameter_is_not_a_radius() -> None:
    assert _stated_outline_radius(
        _ir([{"type": "diameter", "id": "d1", "value": 6.0, "target": "plate"}]), "plate"
    ) is None


def test_two_radii_that_disagree_state_nothing() -> None:
    """A sheet read as saying both R6 and R3 for one outline has not said either."""
    assert _stated_outline_radius(_ir([
        {"type": "radius", "id": "r1", "value": 6.0, "target": "plate"},
        {"type": "radius", "id": "r2", "value": 3.0, "target": "plate"},
    ]), "plate") is None


def test_the_same_radius_twice_is_still_that_radius() -> None:
    assert _stated_outline_radius(_ir([
        {"type": "radius", "id": "r1", "value": 6.0, "target": "plate"},
        {"type": "radius", "id": "r2", "value": 6.0, "target": "PLATE"},
    ]), "plate") == 6.0


def test_no_radius_stated_is_none() -> None:
    assert _stated_outline_radius(_ir([]), "plate") is None
    assert _stated_outline_radius(_ir([
        {"type": "linear", "id": "w", "value": 40.0, "target": "plate.w"},
    ]), "plate") is None


def test_a_junk_value_states_nothing() -> None:
    for bad in ("R6", None, -2.0, 0.0):
        assert _stated_outline_radius(
            _ir([{"type": "radius", "id": "r1", "value": bad, "target": "plate"}]), "plate"
        ) is None, bad
