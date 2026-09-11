"""Two readings the 4117-NGN sheet needed and nothing gave it (2026-09-11).

A 150 x 200 plate with eight holes, each labelled on its own (`Φ8.4`, `Φ3.4`), sitting
on the intersections of two dimension CHAINS: `25 | 30 | 40 | 30 | 25` across and
`20 | 30 | 100 | 30 | 20` down. The OCR returned the chains intact on one line each and
not one φ. The chains alone locate every hole; nothing read them.

And `R6` on the plate's corners was compared with its 150 mm width and reported as a
dimension that "does not match" -- a corner radius is not an edge.
"""
from __future__ import annotations

from factory_kernel.dimension_chain import stations_from_text
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.tolerance import build_tolerance_report
from factory_kernel.verify import verify_sketch_ir

NGN_LINES = "25    30     40    30  25\n20  30  100  30  20\n材質 SUS304\n板厚 t=6.0\n"


# ── stations ───────────────────────────────────────────────────────────────────────

def test_the_across_chain_gives_its_four_stations() -> None:
    assert stations_from_text(NGN_LINES, 150.0) == [25.0, 55.0, 95.0, 125.0]


def test_the_down_chain_gives_its_four_stations() -> None:
    assert stations_from_text(NGN_LINES, 200.0) == [20.0, 50.0, 150.0, 180.0]


def test_a_run_that_does_not_sum_to_the_extent_is_not_a_chain() -> None:
    assert stations_from_text("25 30 40 30 25", 160.0) == []


def test_two_numbers_are_not_a_chain() -> None:
    """A pair sums to almost anything; a run needs three."""
    assert stations_from_text("100 50", 150.0) == []


def test_the_chain_may_be_a_sub_run_of_a_busier_line() -> None:
    assert stations_from_text("No.7  25 30 40 30 25  x4", 150.0) == [25.0, 55.0, 95.0, 125.0]


def test_a_small_ocr_rounding_is_tolerated() -> None:
    assert stations_from_text("25 30 40 30 24.6", 150.0) == [25.0, 55.0, 95.0, 125.0]


def test_the_extent_itself_is_not_a_station() -> None:
    st = stations_from_text(NGN_LINES, 150.0)
    assert 150.0 not in st and 0.0 not in st


# ── corner radius ──────────────────────────────────────────────────────────────────

def _plate(dims):
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 150.0, "height": 200.0}],
        "features": [], "dimensions": dims, "ops": [],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


def test_a_radius_on_the_plate_is_a_corner_radius_row() -> None:
    rows = {r["id"]: r for r in build_tolerance_report(
        _plate([{"type": "radius", "id": "r1", "value": 6.0, "target": "plate", "source": "vlm"}]))}
    assert rows["r1"]["note"] == "corner_radius" and rows["r1"]["ok"] is True


def test_it_raises_no_mismatch() -> None:
    report = verify_sketch_ir(
        _plate([{"type": "radius", "id": "r1", "value": 6.0, "target": "plate", "source": "vlm"}]),
        ocr_text="150 x 200 R6")
    assert "dimension_mismatch" not in [i.code for i in report.issues]


def test_a_dotted_edge_that_really_disagrees_is_still_a_mismatch() -> None:
    """The gate keeps the failure it exists for: a number an edge does not measure."""
    rows = {r["id"]: r for r in build_tolerance_report(
        _plate([{"type": "linear", "id": "w9", "value": 150.0, "target": "flange.w",
                 "source": "vlm"}]))}
    assert rows["w9"]["ok"] is False and rows["w9"]["note"] != "corner_radius"
