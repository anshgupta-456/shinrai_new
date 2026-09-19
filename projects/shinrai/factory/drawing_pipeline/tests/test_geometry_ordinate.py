"""§6.4 R4 — one datum, absolute offsets. No chain to sum."""
from __future__ import annotations

import numpy as np

from drawing_pipeline.geometry import FUNCTIONS, call
from drawing_pipeline.geometry.ordinate import measure, offsets, scale_candidate
from drawing_pipeline.geometry.scale import read as scale_read

DATUM_X = 50.0
#: value_mm -> where the feature sits, at 5 px/mm from the datum
COLUMN = ((10.0, 100.0), (20.0, 150.0), (40.0, 250.0), (60.0, 350.0))


def _label(text, x, y):
    return {"id": f"ocr_{text}", "normalized_text": text, "bbox": (x - 8.0, y - 7.0, x + 8.0, y + 7.0)}


def _ordinate_sheet():
    """Four dimension lines, every one starting at the SAME datum edge."""
    spans = tuple(
        ((DATUM_X, 40.0 + index * 30.0), (at_x, 40.0 + index * 30.0))
        for index, (_mm, at_x) in enumerate(COLUMN)
    )
    regions = tuple(
        _label(str(int(mm)), (DATUM_X + at_x) / 2.0, 40.0 + index * 30.0)
        for index, (mm, at_x) in enumerate(COLUMN)
    )
    return spans, regions


def test_the_module_is_a_named_function():
    assert "ordinate.measure" in FUNCTIONS
    assert "ordinate.offsets" in FUNCTIONS
    assert call("ordinate.measure") == {"datums": ()}


def test_a_shared_datum_edge_is_found_and_every_value_is_absolute():
    spans, regions = _ordinate_sheet()
    found = measure(regions, spans=spans)["datums"]
    assert len(found) == 1
    datum = found[0]
    assert datum["axis"] == "x"
    assert abs(datum["datum_px"] - DATUM_X) < 1e-6
    assert datum["spans_agreeing"] == 4
    assert len(datum["readings"]) == 4
    assert tuple(row["value_mm"] for row in datum["readings"]) == (10.0, 20.0, 40.0, 60.0)
    assert tuple(row["offset_px"] for row in datum["readings"]) == (50.0, 100.0, 200.0, 300.0)


def test_the_scale_falls_out_of_the_column_through_the_origin():
    spans, regions = _ordinate_sheet()
    datum = measure(regions, spans=spans)["datums"][0]
    assert abs(datum["px_per_mm"] - 5.0) < 1e-9
    assert datum["residual_pct"] < 1e-6
    assert datum["confidence"] > 0.6
    candidate = scale_candidate(measure(regions, spans=spans))
    assert candidate["source"] == "ordinate_datum"
    assert abs(candidate["px_per_mm"] - 5.0) < 1e-9


def test_the_candidate_joins_the_scale_pool_and_loses_to_a_better_one():
    """It is a candidate, not a gate: a stronger producer simply wins."""
    spans, regions = _ordinate_sheet()
    ordinate = scale_candidate(measure(regions, spans=spans))
    out = scale_read(regions, dpi=200.0, spans=spans, extra=(ordinate,))
    assert out["source"] == "dimension_binding"
    assert out["px_per_mm"] is not None
    only = scale_read((), dpi=200.0, spans=(), extra=(ordinate,))
    assert only["source"] == "ordinate_datum"


def test_hole_positions_fall_straight_out_as_cam_offsets():
    """§9.0.3 R1 — this IS offsetX. There is no chain to sum here."""
    spans, regions = _ordinate_sheet()
    datum = measure(regions, spans=spans)["datums"][0]
    holes = (
        {"id": "h1", "center": (150.0, 90.0), "radius_px": 6.0},
        {"id": "h2", "center": (250.0, 90.0), "radius_px": 6.0},
    )
    rows = offsets(datum, holes, px_per_mm=datum["px_per_mm"])
    assert tuple(row["offset_px"] for row in rows) == (100.0, 200.0)
    assert tuple(row["offset_mm"] for row in rows) == (20.0, 40.0)


def test_millimetres_are_never_invented_without_a_scale():
    spans, regions = _ordinate_sheet()
    datum = measure(regions, spans=spans)["datums"][0]
    rows = offsets(datum, ({"id": "h1", "center": (150.0, 90.0)},), px_per_mm=None)
    assert rows[0]["offset_px"] == 100.0
    assert rows[0]["offset_mm"] is None


def test_two_spans_meeting_is_a_corner_not_a_datum():
    spans = (((50.0, 40.0), (100.0, 40.0)), ((50.0, 70.0), (150.0, 70.0)))
    regions = (_label("10", 75.0, 40.0), _label("20", 100.0, 70.0))
    assert measure(regions, spans=spans)["datums"] == ()


def test_a_chain_dimensioned_sheet_yields_no_datum():
    """Neighbour-to-neighbour spans share no common origin."""
    spans = (
        ((50.0, 40.0), (124.0, 40.0)),
        ((124.0, 40.0), (204.0, 40.0)),
        ((204.0, 40.0), (284.0, 40.0)),
    )
    regions = (_label("74", 87.0, 30.0), _label("80", 164.0, 30.0), _label("80", 244.0, 30.0))
    assert measure(regions, spans=spans)["datums"] == ()


def test_values_that_do_not_fit_one_origin_lose_confidence():
    """Three spans off one edge whose values contradict a single origin
    still report — with a residual and a confidence that loses the argmax."""
    spans = (
        ((50.0, 40.0), (100.0, 40.0)),
        ((50.0, 70.0), (150.0, 70.0)),
        ((50.0, 100.0), (250.0, 100.0)),
    )
    regions = (_label("10", 75.0, 40.0), _label("90", 100.0, 70.0), _label("12", 150.0, 100.0))
    datum = measure(regions, spans=spans)["datums"][0]
    assert datum["residual_pct"] > 10.0
    assert datum["confidence"] < 0.6


def test_a_vertical_datum_is_found_on_the_other_axis():
    spans = tuple(
        ((60.0 + index * 30.0, DATUM_X), (60.0 + index * 30.0, at))
        for index, (_mm, at) in enumerate(COLUMN)
    )
    regions = tuple(
        _label(str(int(mm)), 60.0 + index * 30.0, (DATUM_X + at) / 2.0)
        for index, (mm, at) in enumerate(COLUMN)
    )
    datum = measure(regions, spans=spans)["datums"][0]
    assert datum["axis"] == "y"
    assert abs(datum["px_per_mm"] - 5.0) < 1e-9
