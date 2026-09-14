"""`Thickness: 2 mm` states a thickness as plainly as `t2` does.

MEASURED 2026-09-13 on 596-260702-3147-BIN, a brass strip. The sheet says 真鍮 t2mm; the
doc lane wrote `| **Thickness** | 2 mm |` and `thickness 2mm` in three places, and every
pattern missed all of them -- `t` wants to prefix its digits, and the gauge patterns want
a material word beside the number. With nothing read, the extrude fell back to an
ESTIMATE of 3.2 mm (a stock gauge, wearing the label of a reading): a 60 % material
error, on eight pieces of brass.

A label says WHICH dimension a number is -- the rule `labelled_overall` and the slot
callout reader already follow. The guard that matters is that `Height:` and `Width:`
are NOT thicknesses; the comment above `_RE_THICKNESS` records what that cost once.
"""
from __future__ import annotations

import pytest

from factory_kernel.merge import harvest_sheet_thickness


@pytest.mark.parametrize("text,expected", [
    ("Thickness: 2 mm", 2.0),
    ("| **Thickness** | 2 mm |", 2.0),
    ("(Note: Brass, thickness 2mm, quantity 8 pieces)", 2.0),
    ("**Thickness:** 1.6mm", 1.6),
    ("厚さ: 3.2", 3.2),
    ("板厚 6", 6.0),
])
def test_a_labelled_thickness_reads(text: str, expected: float) -> None:
    assert harvest_sheet_thickness(text) == expected


@pytest.mark.parametrize("text", [
    "Overall Height: 340", "Width: 100", "**Overall Width:** 80", "Slot Length: 20",
])
def test_another_label_is_not_a_thickness(text: str) -> None:
    """A 340 mm 'thickness' cube on a hopper is what this guard exists for."""
    assert harvest_sheet_thickness(text) is None


@pytest.mark.parametrize("text,expected", [
    ("t=3 SPHC", 3.0), ("SPHC 3.2t", 3.2), ("材質: SPCC 2.3t", 2.3), ("t8", 8.0),
])
def test_the_forms_it_already_read_still_read(text: str, expected: float) -> None:
    assert harvest_sheet_thickness(text) == expected


def test_an_implausible_label_is_refused() -> None:
    """A sheet is not 900 mm thick; the plausibility band still decides."""
    assert harvest_sheet_thickness("Thickness: 900 mm") is None
