"""Once a hole is admitted, the sheet says where it is.

MEASURED 2026-09-12 on 074-NAM, uploaded from the UI. Its chain states
`10 | 143 | 143 | 10` across and `16 | 24 | 10` down, so its six holes sit on
x 10/153/296 by y 16/40 — and `stations_from_text` reads both, because both sum to the
overall. Three holes came back on those stations. The other three were admitted by SIZE
(`printed_phi`, a Ø12 match) and kept the centre their ring was fitted at:

    (297.6, 13.55)   (151.3, 13.96)   (153.1, 41.06)

out by up to 2.45 mm. Three of the six are `長穴` slots modelled as round holes, and a
ring fitted to an elongated slot does not sit at its centre.

STATION_TOL_MM is about ADMISSION — is this ring a hole the drawing put there. Once a
hole IS admitted the question is different, and the evidence order already answers it: a
printed chain is `ocr_callout`, a fitted centre is `cv`, and the sheet outranks the ruler
for position exactly as it does for size.

TEXT CHAINS ONLY. `stations_from_text` returns a chain only when it sums to the overall,
so every station on that axis is known and an admitted hole must be on one of them. Ink
stations are the ends of whichever dimension lines were found, partial by nature: on the
flange the ink lane had one x station at 71.7 for a part whose columns are really 71 and
70.05, and snapping to it would have dragged the M5s onto the M8 column.
"""
from __future__ import annotations

import pytest

pytest.importorskip("cv2")

from engineering_parser.geometry_cv import HoleInPart, _snap_to_chain  # noqa: E402

W, H = 306.0, 50.0
X_CHAIN = [10.0, 153.0, 296.0]
Y_CHAIN = [16.0, 40.0]


def _hole(x, y, by="printed_phi", d=12.0):
    return HoleInPart(u=x / W, v=1.0 - y / H, radius_frac=(d / 2) / H,
                      diameter_mm=d, corroborated_by=by)


def _xy(h):
    return round(h.u * W, 3), round((1.0 - h.v) * H, 3)


def _the_job():
    """The six holes exactly as the job carried them."""
    return [
        _hole(296.0, 40.0, "station"), _hole(10.0, 16.0, "station"),
        _hole(10.0, 40.0, "station"),
        _hole(297.6313, 13.5542), _hole(151.3263, 13.9558), _hole(153.0985, 41.0643),
    ]


def test_every_hole_lands_on_the_grid_the_sheet_states() -> None:
    holes = _the_job()
    _snap_to_chain(holes, (X_CHAIN, Y_CHAIN), w_mm=W, h_mm=H)
    got = sorted(_xy(h) for h in holes)
    assert got == sorted([(x, y) for x in X_CHAIN for y in Y_CHAIN]), got


def test_the_three_that_were_wrong_are_the_three_that_move() -> None:
    holes = _the_job()
    assert _snap_to_chain(holes, (X_CHAIN, Y_CHAIN), w_mm=W, h_mm=H) == 6  # 3 holes x 2 axes


def test_a_hole_already_on_a_station_is_left_alone() -> None:
    holes = [_hole(153.0, 40.0, "station")]
    assert _snap_to_chain(holes, (X_CHAIN, Y_CHAIN), w_mm=W, h_mm=H) == 0
    assert _xy(holes[0]) == (153.0, 40.0)


def test_nothing_crosses_to_a_station_it_is_not_nearest_to() -> None:
    """Halfway between two stations belongs to neither, and does not move."""
    holes = [_hole(81.5, 28.0)]          # midway on both axes
    _snap_to_chain(holes, (X_CHAIN, Y_CHAIN), w_mm=W, h_mm=H)
    assert _xy(holes[0]) == (81.5, 28.0)


def test_a_hole_far_from_every_station_is_not_dragged_onto_one() -> None:
    """Half the station gap here is 71.5 mm, which would relocate a ring across half
    the plate. The move is capped at the hole's own diameter: within a diameter of a
    stated station it is that hole; beyond, it is something else and is left alone."""
    holes = [_hole(100.0, 16.0)]         # 53 mm from the nearest station, right row
    _snap_to_chain(holes, (X_CHAIN, Y_CHAIN), w_mm=W, h_mm=H)
    assert _xy(holes[0])[0] == 100.0, "53 mm is not a measurement error"


def test_the_cap_is_the_hole_size_not_a_constant() -> None:
    """A big hole may be further out and still be the same hole; a small one may not."""
    big = [_hole(147.0, 16.0, d=24.0)]   # 6 mm off, diameter 24
    _snap_to_chain(big, (X_CHAIN, Y_CHAIN), w_mm=W, h_mm=H)
    assert _xy(big[0])[0] == 153.0
    small = [_hole(147.0, 16.0, d=3.0)]  # same 6 mm off, diameter 3
    _snap_to_chain(small, (X_CHAIN, Y_CHAIN), w_mm=W, h_mm=H)
    assert _xy(small[0])[0] == 147.0


def test_an_uncorroborated_candidate_is_not_snapped() -> None:
    """Snapping is for holes the lane ADMITTED; a candidate nothing vouches for is not
    made respectable by moving it onto a line."""
    holes = [_hole(151.3, 13.9, by="")]
    assert _snap_to_chain(holes, (X_CHAIN, Y_CHAIN), w_mm=W, h_mm=H) == 0
    assert _xy(holes[0]) == (151.3, 13.9)


def test_ink_stations_are_not_a_chain() -> None:
    """The caller passes the TEXT chain only; there is nothing to snap to without one."""
    holes = _the_job()
    assert _snap_to_chain(holes, None, w_mm=W, h_mm=H) == 0
    assert _snap_to_chain(holes, ([], []), w_mm=W, h_mm=H) == 0


def test_one_axis_alone_still_works() -> None:
    """A sheet may dimension its columns and leave the rows to the view."""
    holes = [_hole(151.3, 13.9558)]
    _snap_to_chain(holes, (X_CHAIN, []), w_mm=W, h_mm=H)
    x, y = _xy(holes[0])
    assert x == 153.0 and y == 13.956, (x, y)
