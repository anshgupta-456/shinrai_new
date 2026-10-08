"""A callout whose φ the OCR dropped is restored only when the ink agrees on count and size.

MEASURED 2026-09-24 on 7098-260302-1668-TN: `3-φ24.5` reached the text as `3-24.5`, no
size was stated, and three rings measured at Ø23.26 / 23.26 / 25.51 shipped as three
different holes.
"""
from __future__ import annotations

from engineering_parser.cv_live import _snap_to_bare_callout
from engineering_parser.geometry_cv import CVGeometry, HoleInPart


def _geom(*diameters: float) -> CVGeometry:
    return CVGeometry(
        available=True, outline=None,
        holes=[HoleInPart(u=0.1 * (i + 1), v=0.5, radius_frac=0.05, diameter_mm=d)
               for i, d in enumerate(diameters)],
    )


_TEXT = "3-24.5    338\n    65    220    53\n210    5\n"


def test_three_rings_of_about_the_size_take_it() -> None:
    geom = _geom(23.26, 23.26, 25.51)
    snap = _snap_to_bare_callout(geom, _TEXT)
    assert snap and snap["diameter"] == 24.5 and snap["count"] == 3
    assert [h.diameter_mm for h in geom.holes] == [24.5, 24.5, 24.5]


def test_a_count_that_disagrees_changes_nothing() -> None:
    geom = _geom(23.26, 25.51)
    assert _snap_to_bare_callout(geom, _TEXT) is None
    assert [h.diameter_mm for h in geom.holes] == [23.26, 25.51]


def test_a_size_that_disagrees_changes_nothing() -> None:
    geom = _geom(18.0, 18.2, 17.9)
    assert _snap_to_bare_callout(geom, _TEXT) is None


def test_dates_addresses_and_job_numbers_are_not_callouts() -> None:
    geom = _geom(7.0, 7.1)
    assert _snap_to_bare_callout(geom, "26-07-01 1-3-16 260302-1668 2026-07") is None
