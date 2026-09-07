"""An arc stretched to reach its own endpoints was constructed, not read.

MEASURED 2026-09-07, normaldrawing_1 — a saddle 1150 x 550 x 3.2 with an arc cut out of
its top edge. The vision model returns the outline as a closed path whose arc runs corner
to corner across the full 1150 width, which forces the radius: no circle under 575 can
span a 1150 chord. It prints 576, and stretches the outline to 765 tall so the
construction closes.

The real arc is R551 centred 766 above the bottom edge with its ends at x = 68 and 1082,
read from the printed `551 | 215` stack and verified against the customer's own solid at
0.00 % bbox and 0.79 % volume. With the path accepted, that job shipped an outline
extruded 50 mm and no arc cut at all.
"""
from __future__ import annotations

from factory_kernel.degenerate_arc import degenerate_arc_path


def _saddle_path(radius: float, width: float = 1150.0, top: float = 765.0) -> dict:
    return {
        "units": "mm",
        "entities": [{
            "kind": "path", "id": "outline", "start": [0.0, 0.0], "closed": True,
            "segments": [
                {"kind": "line", "to": [width, 0.0]},
                {"kind": "line", "to": [width, top]},
                {"kind": "arc", "to": [0.0, top], "radius": radius, "sweep": "ccw"},
                {"kind": "line", "to": [0.0, 0.0]},
            ],
        }],
        "ops": [{"kind": "extrude", "profile": "outline", "height": 50.0, "op": "add"}],
    }


def test_the_measured_case_is_caught() -> None:
    """r=576 across a 1150 chord — 0.17 % over the 575 floor."""
    why = degenerate_arc_path(_saddle_path(576.0))
    assert why is not None
    assert "576" in why and "1150" in why


def test_an_arc_at_exactly_half_its_chord_is_caught() -> None:
    assert degenerate_arc_path(_saddle_path(575.0)) is not None


def test_a_genuinely_curved_arc_is_left_alone() -> None:
    """A real arc read off a drawing stands well clear of its own lower bound."""
    assert degenerate_arc_path(_saddle_path(900.0)) is None


def test_a_short_chord_under_a_large_radius_is_fine() -> None:
    """The true saddle: R551 with its ends at x = 68 and 1082, a chord of 1014."""
    assert degenerate_arc_path(_saddle_path(551.0, width=1014.0)) is None


def test_a_rect_outline_has_no_arc_to_judge() -> None:
    assert degenerate_arc_path({
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 1150, "height": 550}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2, "op": "add"}],
    }) is None


def test_malformed_input_is_not_a_finding() -> None:
    for bad in ({}, {"entities": None}, {"entities": [{"kind": "path"}]},
                {"entities": [{"kind": "path", "segments": [{"kind": "arc"}]}]}):
        assert degenerate_arc_path(bad) is None
