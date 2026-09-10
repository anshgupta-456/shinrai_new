"""Scoring a solid against the sheet, using the real hand-read truth file.

The bounds below are what the pipeline actually produced on 2026-09-10, copied from
`docs/factory/phase0-2026-09-09/stl_gate_report-*.json`. The point of the exercise is
that three of these are scored FAIL by the STL gate while matching the drawing exactly:
the customer's solid is the formed part, ours is the flat blank, and no pipeline change
makes those equal.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_EVAL = Path(__file__).resolve().parents[2] / "eval"
if str(_EVAL) not in sys.path:
    sys.path.insert(0, str(_EVAL))

from sheet_truth import (  # noqa: E402
    disagrees_with_stl,
    expectations,
    load_sheets,
    match_one,
    score,
)

SHEETS = load_sheets()


def test_the_truth_file_is_actually_there() -> None:
    """Everything below is vacuous if this is empty."""
    assert SHEETS, "drawing_truth.json did not load"
    assert "normaldrawing_1" in SHEETS


@pytest.mark.parametrize("drawing,bounds", [
    ("normaldrawing_1.pdf", [1150.0, 550.0, 3.2]),
    ("normaldrawing_2.pdf", [110.0, 110.0, 1.6]),
    ("complex_drawing_1.pdf", [495.0, 660.0, 6.0]),
])
def test_solids_that_match_their_sheet(drawing: str, bounds: list[float]) -> None:
    """Measured output, scored against what the sheet prints.

    normaldrawing_1 and normaldrawing_2 are FAIL at the STL gate on volume — they are
    missing a cut — while their ENVELOPE is exactly what the drawing states. That is a
    reader that read correctly and a modeller that owes one feature, and the two are
    worth telling apart.
    """
    assert score(drawing, bounds, tol=0.02, sheets=SHEETS)["verdict"] == "PASS"


def test_the_outline_is_compared_unordered() -> None:
    """660x495 and 495x660 are the same plate seen from a different corner."""
    want = {"outline_mm": [495.0, 660.0], "thickness_mm": 6.0, "part": "x",
            "stl_matches_sheet": True}
    assert match_one([660.0, 495.0, 6.0], want, tol=0.02)
    assert match_one([495.0, 660.0, 6.0], want, tol=0.02)


def test_complex_drawing_2_is_where_the_gate_and_the_sheet_disagree() -> None:
    """The sheet says t=2.0mm, the pipeline answered 2.0, the STL is the formed panel.

    Its own entry records stl_matches_sheet: false. The STL verdict on this pair is not
    evidence about the reader, and the gate should stop treating it as though it were.
    """
    assert disagrees_with_stl("complex_drawing_2.pdf", SHEETS) is True
    want = expectations("complex_drawing_2.pdf", SHEETS)[0]
    assert want["thickness_mm"] == 2.0          # what the drawing prints
    # Ours was [531.6, 480, 2.0]: the thickness is right, the width is not.
    assert score("complex_drawing_2.pdf", [531.6, 480.0, 2.0],
                 tol=0.02, sheets=SHEETS)["verdict"] == "FAIL"


def test_a_sheet_whose_stl_IS_the_part_is_not_flagged() -> None:
    assert disagrees_with_stl("normaldrawing_1.pdf", SHEETS) is False


def test_an_unmeasured_sheet_is_not_a_miss() -> None:
    """None, never FAIL.

    Twelve of the thirteen now have hand-read truth, and 3d_1 does not. Counting a sheet
    nobody has read as a failure is how a corpus with partial truth quietly becomes a bad
    score.
    """
    # 3d_1 is deliberately absent from the truth file: its own read is broken (pixel
    # coordinates escaping as millimetres) and no truth was entered for a sheet nobody
    # read by hand.
    assert score("3d_1.png", [9710.0, 9640.0, 1.0], tol=0.02, sheets=SHEETS)["verdict"] is None


def test_no_solid_is_reported_against_what_was_expected() -> None:
    out = score("easy_drawing_1.pdf", None, tol=0.02, sheets=SHEETS)
    assert out["verdict"] == "NO-CAD"
    assert out["expected"], "the operator should be told what the sheet wanted"


def test_a_wrong_thickness_does_not_pass_on_outline_alone() -> None:
    """The formed-part signature: right outline, formed depth. Must not pass."""
    assert score("normaldrawing_1.pdf", [1150.0, 550.0, 49.0],
                 tol=0.02, sheets=SHEETS)["verdict"] == "FAIL"


def test_a_missing_truth_file_degrades_to_silence() -> None:
    assert load_sheets(Path("does-not-exist.json")) == {}
    assert score("anything.pdf", [1.0, 2.0, 3.0], tol=0.02, sheets={})["verdict"] is None



def test_the_flat_blank_sheets_are_recorded_as_disagreeing_with_their_STL() -> None:
    """The five sheets whose handwritten note gives a FLAT blank while the STL is formed.

    3d_3_1 and 3d_3_3 print "9t x 100 x 446" and "9t x 100 x 310" at the foot, and the
    pipeline produces exactly those. Their STLs are the formed bracket at 360 x 100 x 49,
    so the STL gate scores a perfect read as an 82 % miss.
    """
    for name in ("3d_3_1.png", "3d_3_2.png", "3d_3_3.png", "complex_drawing_2.pdf"):
        assert disagrees_with_stl(name, SHEETS) is True, name


@pytest.mark.parametrize("drawing,bounds", [
    ("3d_3_1.png", [446.0, 100.0, 9.0]),   # measured output, exactly the sheet
    ("3d_3_3.png", [310.0, 100.0, 9.0]),
    ("3d_4.png", [128.0, 128.0, 6.0]),
])
def test_the_3d_sheets_the_pipeline_reads_correctly(drawing, bounds) -> None:
    assert score(drawing, bounds, tol=0.02, sheets=SHEETS)["verdict"] == "PASS"


def test_a_page_with_no_confident_thickness_is_not_scored() -> None:
    """3d_2's gauge is not readable on the scan, so it is null and the page is skipped.

    Recording a guessed thickness would put a wrong number into the file everything else
    is measured against.
    """
    assert score("3d_2.png", [150.0, 90.0, 3.2], tol=0.02, sheets=SHEETS)["verdict"] is None
