"""A tapped hole states its size; the CV lane should not be left measuring pixels.

MEASURED 2026-09-12 on an 80 x 80 x 8 SUS304 flange. Its taps are called out
`4-M8タップ` and `4-M5タップ` and the sheet carries no φ for them at all — the only φ on
the page is the Ø12 centre bore. `printed_diameters` reads the φ spelling only, so the
CV lane had nothing to check its rings against and eight holes of two known sizes
reached the operator as the pixels they happened to measure: 8.2, 8.41, 5.6, 5.75, 4.31.

A measurement is rank-4 evidence in this pipeline and a printed callout rank 5. The
sheet outranks the ruler, and `n-M<d>` is the sheet talking — the kernel already models
a thread at its nominal (`ir_from_constraints`, `diameter_source = thread_nominal`), so
this adds no second convention, only the missing reader.

This is the READER. The rule that snaps a measured ring onto one of these sizes lives
in the vision lane and is tested beside it, in
`vision/tests/test_a_measured_ring_snaps_to_a_stated_size.py`.
"""
from __future__ import annotations

from factory_kernel.feature_cap import printed_diameters, stated_hole_sizes


def test_a_thread_callout_states_its_nominal() -> None:
    text = "4-M8タップ  4-M5タップ  φ12"
    assert printed_diameters(text) == [12.0], "the φ reader sees only the bore"
    assert sorted(stated_hole_sizes(text)) == [5.0, 8.0, 12.0]


def test_every_counted_spelling_counts() -> None:
    assert sorted(stated_hole_sizes("4-φ7")) == [7.0]
    assert sorted(stated_hole_sizes("2-6.6キリ")) == [6.6]
    assert sorted(stated_hole_sizes("3-M12")) == [12.0]


def test_a_size_stated_twice_is_listed_once() -> None:
    assert stated_hole_sizes("4-φ8.4 and 4-φ8.4 (4 x φ8.4)") == [8.4]


def test_a_sheet_that_states_nothing_states_nothing() -> None:
    assert stated_hole_sizes("PLATE 80 x 80 t8") == []
    assert stated_hole_sizes("") == []
