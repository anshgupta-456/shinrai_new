"""P7 — score the solid against what the DRAWING says.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The STL gate compares our solid with the customer's STL, and on several
pairs those are not the same object: `complex_drawing_2` states t=2.0 mm,
the pipeline answered 2.0, and the STL is the FORMED panel at 15.0 —
marked FAIL. The STL proves manufacture; this proves READING.

The aliases are a PIXEL identity, not a guess about names: MEASURED
2026-09-22 by rendering all 69 customer drawings and all 5 STL drawings
and matching page-1 hashes, the five STL files are re-exports of five
drawings in the corpus — same pixels, different bytes, different name.
"""
from __future__ import annotations

from drawing_pipeline.eval.sheet_truth import (
    ALIASES,
    expectations,
    key_for,
    load,
    matches,
    score,
)

SHEETS = load()


def test_the_truth_file_is_there():
    assert SHEETS, "the hand-read truth is missing"
    assert "easy_drawing_1" in SHEETS


def test_a_customer_drawing_resolves_to_its_truth():
    assert key_for("182-260302-1823-NAM-88280001_0001.pdf") == "easy_drawing_1"
    assert expectations("182-260302-1823-NAM-88280001_0001.pdf", SHEETS)


def test_every_alias_names_a_sheet_that_exists():
    missing = tuple(v for v in ALIASES.values() if v not in SHEETS)
    assert missing == (), f"an alias points at no truth entry: {missing}"


def test_an_unknown_drawing_is_not_a_failure():
    """The rule that keeps partial truth from becoming a bad score."""
    out = score("something-we-never-read.pdf", [10.0, 20.0, 3.0], sheets=SHEETS)
    assert out["verdict"] is None


def test_a_matching_solid_passes():
    out = score("easy_drawing_1.pdf", [80.0, 80.0, 8.0], sheets=SHEETS)
    assert out["verdict"] == "PASS"


def test_the_outline_is_compared_unordered():
    """A 660 x 495 plate and a 495 x 660 plate are the same plate seen from
    another corner, and the drawing does not settle which axis is width."""
    assert score("complex_drawing_1.pdf", [660.0, 495.0, 6.0], sheets=SHEETS)["verdict"] == "PASS"
    assert score("complex_drawing_1.pdf", [495.0, 660.0, 6.0], sheets=SHEETS)["verdict"] == "PASS"


def test_any_part_the_sheet_describes_counts():
    """`easy_drawing_1` holds two parts and the pipeline models one page at
    a time; which it chose is the page picker's business, not this file's."""
    assert score("easy_drawing_1.pdf", [72.0, 54.0, 8.0], sheets=SHEETS)["verdict"] == "PASS"


def test_a_wrong_size_misses_and_names_the_nearest_part():
    out = score("easy_drawing_1.pdf", [397.6, 288.7, 1.0], sheets=SHEETS)
    assert out["verdict"] == "MISS"
    assert out["built_mm"] and out["expected_mm"]


def test_no_solid_is_no_cad_not_a_pass():
    out = score("easy_drawing_1.pdf", None, sheets=SHEETS)
    assert out["verdict"] == "NO-CAD"
    assert out["expected_mm"]


def test_the_tolerance_is_relative_and_holds_at_the_edge():
    assert matches([80.0, 80.0, 8.0], {"outline_mm": (80.0, 80.0), "thickness_mm": 8.0})
    assert matches([82.0, 80.0, 8.0], {"outline_mm": (80.0, 80.0), "thickness_mm": 8.0})
    assert not matches([100.0, 80.0, 8.0], {"outline_mm": (80.0, 80.0), "thickness_mm": 8.0})


def test_scoring_never_raises_on_rubbish():
    assert score("easy_drawing_1.pdf", [], sheets=SHEETS)["verdict"] == "NO-CAD"
    assert score("", None, sheets={})["verdict"] is None


# --- the job record carries what was built ----------------------------------

def test_the_verify_report_records_what_was_built():
    """`_redim` computed the built bounding box to check a stated dimension
    and threw it away, so a job record carried every verdict ABOUT the
    solid except its size — and the size is what P7 scores."""
    import numpy as np
    from drawing_pipeline.cad import call as cad_call

    ir = {"features": ({"id": "o1", "feature_type": "outline",
                        "params": {"width_mm": 80.0, "height_mm": 50.0, "thickness_mm": 8.0}},),
          "dimensions": (), "relationships": (), "constraints": ()}
    cad = cad_call("cad.build", ir, package={})
    report = cad_call("cad.validate", {"cad": cad, "ir": ir, "package": {}})
    bounds = report["bounds_mm"]
    assert bounds is not None, "the report says nothing about the size it built"
    assert sorted(round(v) for v in bounds) == [8, 50, 80]


def test_a_report_with_no_solid_has_no_bounds():
    from drawing_pipeline.cad import call as cad_call

    report = cad_call("cad.validate", {"cad": {"solids": ()}, "ir": {}, "package": {}})
    assert report["bounds_mm"] is None
    assert "topology" in report["errors"]


def test_a_built_solid_scores_against_the_sheet_end_to_end():
    """The join P7 needs: build a part the size `easy_drawing_1` prints and
    have the scorer agree, straight off the job record."""
    from drawing_pipeline.cad import call as cad_call

    ir = {"features": ({"id": "o1", "feature_type": "outline",
                        "params": {"width_mm": 80.0, "height_mm": 80.0, "thickness_mm": 8.0}},),
          "dimensions": (), "relationships": (), "constraints": ()}
    cad = cad_call("cad.build", ir, package={})
    report = cad_call("cad.validate", {"cad": cad, "ir": ir, "package": {}})
    assert score("easy_drawing_1.pdf", report["bounds_mm"], sheets=SHEETS)["verdict"] == "PASS"
