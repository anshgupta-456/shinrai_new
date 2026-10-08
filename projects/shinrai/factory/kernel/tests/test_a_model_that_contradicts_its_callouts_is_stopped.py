"""Two contradictions a quote-ready model must not carry, and the grid callout they rely on.

MEASURED 2026-09-25 in the full-corpus sweep, second pass:
* 250-260625-969-BIN -- `2-φ6` and a central φ34.5 the reader missed; the CV lane found the
  two φ6 plus two rings on the bore's rim, and four φ6 holes shipped `quote_ready` at 1.0.
* 432-260624-3030-HX -- a 90-wide blank with an R30 top and a φ25 hole, read as a φ25 x 16
  disk (the hole, as the part), shipped `quote_ready` at 0.9.
* 5113-260702-372-NAM -- `2×3-の6` is six holes; the callout reader counted three.
"""
from __future__ import annotations

from factory_kernel.hole_pattern import parse_counted_hole_callouts
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import verify_sketch_ir


def _plate(holes: list[tuple[float, float, float]], *, width: float = 120.0, height: float = 70.0) -> dict:
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": width, "height": height}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": width, "target": "plate.w", "source": "ocr_callout"},
            {"type": "linear", "id": "h", "value": height, "target": "plate.h", "source": "ocr_callout"},
        ],
        "features": [{"kind": "hole", "id": f"h{i}", "center": [x, y], "diameter": d}
                     for i, (x, y, d) in enumerate(holes, start=1)],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 2.3}],
    }


def _codes(ir: dict, text: str) -> list[str]:
    return [i.code for i in verify_sketch_ir(parse_sketch_ir(ir).ir, ocr_text=text).issues]


def test_more_holes_of_a_size_than_the_callout_states_is_stopped() -> None:
    four = [(109.4, 61.2, 6.0), (53.4, 28.4, 6.0), (65.7, 29.5, 6.0), (10.7, 8.9, 6.0)]
    assert "hole_count_exceeds_callout" in _codes(_plate(four), "2-φ6貫通\nφ34.50\n")


def test_as_many_holes_as_the_callout_passes() -> None:
    two = [(109.4, 61.2, 6.0), (10.7, 8.9, 6.0)]
    assert "hole_count_exceeds_callout" not in _codes(_plate(two), "2-φ6貫通\n")


def test_a_grid_callout_counts_every_row() -> None:
    assert [(c.count, c.diameter) for c in parse_counted_hole_callouts("60    2×3-の6")] == [(6, 6.0)]
    six = [(10.0 + 20 * i, 20.0 + 30 * j, 6.0) for i in range(3) for j in range(2)]
    assert "hole_count_exceeds_callout" not in _codes(_plate(six), "2×3-φ6\n")


def test_a_radius_larger_than_the_whole_part_is_stopped() -> None:
    disk = {
        "units": "mm",
        "entities": [{"kind": "circle", "id": "disk", "center": [12.5, 12.5], "diameter": 25.0}],
        "dimensions": [{"type": "diameter", "id": "d", "value": 25.0, "target": "disk"}],
        "features": [],
        "ops": [{"kind": "extrude", "profile": "disk", "height": 16.0}],
    }
    assert "radius_exceeds_part" in _codes(disk, "SS400 16t R30 φ25\n")


def test_a_corner_radius_that_fits_passes() -> None:
    assert "radius_exceeds_part" not in _codes(_plate([]), "R5 4隅\n")
