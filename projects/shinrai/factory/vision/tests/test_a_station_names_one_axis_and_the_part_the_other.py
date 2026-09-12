"""On a dense sheet, a station on one axis plus a line the part repeats is evidence.

MEASURED 2026-09-12 on an 80 x 80 x 8 flange with 4-M8 at the corners and 4-M5 inset.
Hough finds all EIGHT of its holes at accumulator 40 — the detector was never the
problem. The level is dense (47 candidates against a budget of 20), so the lane required
a station on BOTH axes, and the right-hand column sits at x 70.1..70.7 against an ink
station at 71.7: out by 1.0 to 1.6 mm, just past STATION_TOL_MM. Their y landed exactly
on the four rows the left column had already proved. Five of eight shipped.

Bare alignment is not the answer — at 013-HT's density "shares a centreline with
something" was true of 292 arrowheads. This rule asks for three things at once:

  1. a dimension line the drawing DREW passes through the centre on one axis,
  2. a hole that cleared the full two-axis test sits on that line at the same size,
  3. and the axis the station did NOT name is itself a line — another candidate the
     station names the same way stands at the same free coordinate.

(3) is not ornamental. With only (1) and (2) a single junk ring anywhere on a column
that already holds four real holes is admitted, and the first version of this rule
produced exactly that: a phantom Ø8 at (9.1, 15.6) on the very column whose holes proved
it. A hole is where two supported lines cross.
"""
from __future__ import annotations

import pytest

pytest.importorskip("cv2")

from engineering_parser.geometry_cv import (  # noqa: E402
    STATION_GRADE,
    HoleInPart,
    _admit_station_rows,
)

W = H = 80.0
#: The four rows and two columns the flange actually has.
ROWS = [9.4, 19.7, 60.1, 70.1]
X_STATIONS = [9.1, 71.7]


def _hole(x, y, d, by=""):
    return HoleInPart(u=x / W, v=1.0 - y / H, radius_frac=(d / 2) / W,
                      diameter_mm=d, corroborated_by=by)


def _flange():
    """The left column vouched two-axis; the right column one-axis, as measured."""
    return [
        _hole(9.1, 9.4, 8.0, "ink_station"), _hole(9.1, 19.7, 5.0, "ink_station"),
        _hole(9.1, 60.1, 5.0, "ink_station"), _hole(9.1, 70.1, 8.0, "ink_station"),
        _hole(71.7, 60.1, 5.0, "ink_station"),
        # x 69.9 / 70.4 / 70.6 against the station at 71.7: clear misses. (70.7 would
        # sit EXACTLY on STATION_TOL_MM and so is a full two-axis hit, not a partial —
        # a boundary this fixture deliberately stays off.)
        _hole(69.9, 9.4, 8.0), _hole(70.4, 70.1, 8.0), _hole(70.6, 19.7, 5.0),
    ]


def _run(found, sx=None, sy=None):
    return _admit_station_rows(found, (sx or X_STATIONS, sy or ROWS), None, w_mm=W, h_mm=H)


def test_the_right_hand_column_is_recovered() -> None:
    found = _flange()
    assert _run(found) == 3
    assert sum(1 for h in found if h.corroborated_by) == 8, "all eight holes admitted"
    assert {h.corroborated_by for h in found} == {"ink_station", "station_row"}


def test_the_station_axis_is_snapped_and_the_other_is_left_measured() -> None:
    """A recovered hole must not claim precision the sheet did not give it."""
    found = _flange()
    _run(found)
    got = next(h for h in found if abs((1.0 - h.v) * H - 70.1) < 0.5
               and h.corroborated_by == "station_row")
    assert (1.0 - got.v) * H == pytest.approx(70.1, abs=1e-6), "the named axis snaps"
    assert got.u * W == pytest.approx(70.4, abs=0.05), "the free axis stays measured"


def test_a_lone_ring_on_a_proven_column_is_refused() -> None:
    """The phantom the first version admitted: on the column, right size, no line."""
    found = _flange() + [_hole(9.1, 15.6, 8.0)]
    _run(found)
    phantom = next(h for h in found if abs((1.0 - h.v) * H - 15.6) < 0.5)
    assert phantom.corroborated_by == "", "a single ring is not a line"


def test_a_recovered_hole_cannot_vouch_for_the_next() -> None:
    """Without a two-axis hole to start from, nothing is admitted — otherwise the rule
    walks itself across the sheet one near-miss at a time."""
    found = [_hole(69.9, 9.4, 8.0), _hole(70.4, 70.1, 8.0), _hole(70.6, 19.7, 5.0)]
    assert _run(found) == 0
    assert all(not h.corroborated_by for h in found)


def test_the_size_has_to_match_its_partner() -> None:
    found = [_hole(9.1, 9.4, 8.0, "ink_station"), _hole(9.1, 70.1, 8.0, "ink_station"),
             _hole(69.9, 9.4, 2.0), _hole(70.4, 70.1, 2.0)]
    assert _run(found) == 0


def test_both_axes_or_neither_is_not_this_rule() -> None:
    """A hole already on two stations is corroborated elsewhere; one on none is junk."""
    found = [_hole(9.1, 9.4, 8.0, "ink_station"),
             _hole(71.7, 9.4, 8.0),        # both axes hit -> not partial
             _hole(40.0, 40.0, 8.0)]       # neither
    assert _run(found) == 0


def test_it_needs_stations_on_both_axes_to_be_partial_about_one() -> None:
    found = _flange()
    assert _admit_station_rows(found, (X_STATIONS, []), None, w_mm=W, h_mm=H) == 0


def test_ink_stations_are_named_as_ink() -> None:
    found = _flange()
    assert _admit_station_rows(found, None, (X_STATIONS, ROWS), w_mm=W, h_mm=H) == 3
    assert any(h.corroborated_by == "ink_station_row" for h in found)


def test_a_hole_exactly_on_the_tolerance_is_a_full_hit_not_a_partial() -> None:
    """STATION_TOL_MM is inclusive, so 70.7 against a station at 71.7 matches on BOTH
    axes — `_corroborate` owns it and this rule must keep its hands off."""
    found = _flange() + [_hole(70.7, 19.7, 5.0)]
    _run(found)
    boundary = next(h for h in found if abs(h.u * W - 70.7) < 0.05)
    assert boundary.corroborated_by == "", "a two-axis hit is not this rule's business"


def test_every_recovered_kind_is_station_grade() -> None:
    """`cv_live` decides whether CV may replace the model's holes from this set; a
    recovery that is not in it would be silently demoted to 'may not replace'."""
    assert {"station_row", "ink_station_row"} <= STATION_GRADE
    assert {"station", "ink_station"} <= STATION_GRADE
    assert "aligned" not in STATION_GRADE and "printed_phi" not in STATION_GRADE
