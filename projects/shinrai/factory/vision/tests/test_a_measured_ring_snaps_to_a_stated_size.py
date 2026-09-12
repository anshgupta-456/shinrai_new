"""A ring the CV lane measured defers to the size the sheet states.

MEASURED 2026-09-12 on an 80 x 80 x 8 SUS304 flange. Its taps are called out
`4-M8タップ` and `4-M5タップ` and the sheet carries no φ for them at all -- the only φ on
the page is the Ø12 centre bore. The lane fed `_corroborate` the φ spelling only, so it
had nothing to check its rings against and five holes of two known sizes reached the
operator as the pixels they happened to measure: 8.2, 8.41, 5.6, 5.75, 4.31.

A measurement is rank-4 evidence in this pipeline and a printed callout rank 5. The
sheet outranks the ruler. `stated_hole_sizes` (kernel, tested beside it) is the reader;
the snap itself is `_corroborate`, unchanged -- it was always willing, and was never
handed the sizes.

The safety property is nearest-match: a sheet that states two sizes must still resolve
each ring to the one it is actually near, never to the other.
"""
from __future__ import annotations

import pytest

from factory_kernel.feature_cap import stated_hole_sizes

cv2 = pytest.importorskip("cv2")

from engineering_parser.geometry_cv import PRINTED_PHI_REL_TOL, _corroborate  # noqa: E402


def _snapped(measured: float, text: str) -> tuple[str, float]:
    by, _cx, _cy, d = _corroborate(
        10.0, 10.0, measured, None,
        [v for v in stated_hole_sizes(text) if 0.8 <= v <= 50.0],
    )
    return by, d


@pytest.mark.parametrize("measured,expected", [
    (8.2, 8.0), (8.41, 8.0), (5.6, 5.0), (5.75, 5.0), (4.31, 5.0),
])
def test_the_flange_rings_snap_to_the_sizes_the_sheet_states(
    measured: float, expected: float
) -> None:
    """The five the flange actually measured, verbatim."""
    by, d = _snapped(measured, "4-M8タップ 4-M5タップ φ12")
    assert d == expected, (measured, d)
    assert by == "printed_phi"


def test_the_nearest_stated_size_wins_not_merely_a_plausible_one() -> None:
    """RK01-00-002 states `2-Ø6` AND `2-M5用皿モミ`, and 6 is within the tolerance band
    of 5. A ring measured at 6 is a Ø6 -- the rule picks the nearest, not the first."""
    text = "2-Ø6  2-M5用皿モミ"
    assert sorted(stated_hole_sizes(text)) == [5.0, 6.0]
    assert _snapped(6.0, text)[1] == 6.0
    assert _snapped(5.9, text)[1] == 6.0
    assert _snapped(5.1, text)[1] == 5.0


def test_a_ring_near_no_stated_size_keeps_what_it_measured() -> None:
    """Outside the band nothing vouches for it, and an uncorroborated size is not
    quietly replaced -- that is what `PRINTED_PHI_REL_TOL` is for."""
    by, d = _snapped(30.0, "4-M8タップ 4-M5タップ")
    assert d == 30.0 and by == ""
    assert PRINTED_PHI_REL_TOL < 0.5, "the band must stay a band, not a catch-all"
