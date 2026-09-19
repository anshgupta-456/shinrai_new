"""§6.5 — an edge cut is a semicircular_notch; a rounded corner is not."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry import FUNCTIONS, call
from drawing_pipeline.geometry.scallops import measure

LEFT, TOP, RIGHT, BOTTOM = 20.0, 20.0, 220.0, 160.0


def _run(p0, p1):
    """One point per pixel — what CHAIN_APPROX_NONE hands the picker."""
    steps = int(max(abs(p1[0] - p0[0]), abs(p1[1] - p0[1])))
    t = np.linspace(0.0, 1.0, max(steps, 2), endpoint=False)
    return np.asarray(p0, float) + t[:, None] * (np.asarray(p1, float) - np.asarray(p0, float))


def _arc(center, radius, start_deg, end_deg):
    span = abs(end_deg - start_deg) * np.pi / 180.0
    count = max(int(span * radius), 4)
    ang = np.linspace(np.radians(start_deg), np.radians(end_deg), count, endpoint=False)
    return np.column_stack((center[0] + radius * np.cos(ang), center[1] + radius * np.sin(ang)))


def _notched_plate(radius=25.0, cx=120.0):
    """A plate whose top edge carries one semicircular bite, cut downward
    into the material. Image coordinates: y grows toward the interior."""
    return {
        "points": tuple(
            map(
                tuple,
                np.vstack(
                    (
                        _run((LEFT, TOP), (cx - radius, TOP)),
                        _arc((cx, TOP), radius, 180.0, 0.0),
                        _run((cx + radius, TOP), (RIGHT, TOP)),
                        _run((RIGHT, TOP), (RIGHT, BOTTOM)),
                        _run((RIGHT, BOTTOM), (LEFT, BOTTOM)),
                        _run((LEFT, BOTTOM), (LEFT, TOP)),
                    )
                ),
            )
        )
    }


def _rounded_plate(radius=25.0):
    """The same plate with FILLETED corners and no cut. Every corner is an
    arc of the same radius as the notch above — only its sense differs."""
    return {
        "points": tuple(
            map(
                tuple,
                np.vstack(
                    (
                        _run((LEFT + radius, TOP), (RIGHT - radius, TOP)),
                        _arc((RIGHT - radius, TOP + radius), radius, -90.0, 0.0),
                        _run((RIGHT, TOP + radius), (RIGHT, BOTTOM - radius)),
                        _arc((RIGHT - radius, BOTTOM - radius), radius, 0.0, 90.0),
                        _run((RIGHT - radius, BOTTOM), (LEFT + radius, BOTTOM)),
                        _arc((LEFT + radius, BOTTOM - radius), radius, 90.0, 180.0),
                        _run((LEFT, BOTTOM - radius), (LEFT, TOP + radius)),
                        _arc((LEFT + radius, TOP + radius), radius, 180.0, 270.0),
                    )
                ),
            )
        )
    }


def test_the_module_is_a_named_function():
    assert "scallops.measure" in FUNCTIONS
    assert call("scallops.measure") == ()


def test_an_edge_cut_is_found_with_its_own_centre_and_radius():
    found = measure(_notched_plate())
    assert len(found) == 1
    notch = found[0]
    assert notch["type"] == "semicircular_notch"
    assert abs(notch["center_px"][0] - 120.0) < 2.0
    assert abs(notch["center_px"][1] - 20.0) < 2.0
    assert abs(notch["radius_px"] - 25.0) < 1.0
    assert notch["arc_degrees"] >= 40.0
    assert notch["fit_residual_px"] < 1.0
    assert notch["windows"] >= 2, "several window scales should corroborate one notch"


def test_a_rounded_corner_is_not_a_notch():
    """The guard that carries this module: a fillet is the same arc with the
    opposite sense. Drop the concavity test and this goes red with four."""
    assert measure(_rounded_plate()) == ()


def test_a_notch_survives_beside_filleted_corners():
    radius = 25.0
    rounded = np.asarray(_rounded_plate(radius)["points"], dtype=float)
    top = rounded[rounded[:, 1] <= TOP + 0.5]
    assert len(top) > 0
    both = {
        "points": tuple(
            map(
                tuple,
                np.vstack(
                    (
                        _run((LEFT + radius, TOP), (95.0, TOP)),
                        _arc((120.0, TOP), radius, 180.0, 0.0),
                        _run((145.0, TOP), (RIGHT - radius, TOP)),
                        _arc((RIGHT - radius, TOP + radius), radius, -90.0, 0.0),
                        _run((RIGHT, TOP + radius), (RIGHT, BOTTOM - radius)),
                        _arc((RIGHT - radius, BOTTOM - radius), radius, 0.0, 90.0),
                        _run((RIGHT - radius, BOTTOM), (LEFT + radius, BOTTOM)),
                        _arc((LEFT + radius, BOTTOM - radius), radius, 90.0, 180.0),
                        _run((LEFT, BOTTOM - radius), (LEFT, TOP + radius)),
                        _arc((LEFT + radius, TOP + radius), radius, 180.0, 270.0),
                    )
                ),
            )
        )
    }
    found = measure(both)
    assert len(found) == 1
    assert abs(found[0]["center_px"][0] - 120.0) < 2.0


def test_absence_is_an_empty_tuple_never_an_error():
    assert measure(None) == ()
    assert measure({"points": ()}) == ()
    assert measure({"points": ((0.0, 0.0), (1.0, 1.0))}) == ()
    straight = {"points": tuple(map(tuple, _run((0.0, 0.0), (400.0, 0.0))))}
    assert measure(straight) == ()
