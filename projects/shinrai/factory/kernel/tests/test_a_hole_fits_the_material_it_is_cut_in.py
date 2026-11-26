"""A hole far smaller than its own sheet is a scale error, not a hole.

MEASURED 2026-09-13 on 4117-260702-1322-NGN. A contour read of that sheet returned an
8.4 mm disk carrying four 0.32 mm holes against a stated 6 mm plate -- a 19:1
depth-to-diameter ratio, which no sheet process makes. It verified CLEAN, and
`_pipeline_a_outverifies` hands the part to whichever reading does, so the correct
150 x 200 plate with eight holes was replaced by a washer and shipped `quote_ready`.

The threshold is measured, not guessed. Smallest hole over sheet gauge across the
ten-drawing corpus:

  596-BIN   2.00      RK01     2.00      074-NAM  2.40      182-NAM  0.625
  4117-NGN  0.053  <- the phantom read

Everything a person drew sits at 0.6 and above; the gap to the phantom is twelvefold.
0.2 sits far below any real part and still three times clear of the smallest real one.
It also has a reason independent of this corpus: punching wants the diameter to be at
least the thickness, and even drilling or laser in sheet rarely goes below a third of it.
"""
from __future__ import annotations

import pytest

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import _unmakeable_holes, verify_sketch_ir


def _ir(holes, *, thickness=6.0, in_meta=True):
    meta = {"sheet_thickness_mm": thickness} if in_meta else {}
    return parse_sketch_ir({
        "units": "mm",
        "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0],
                      "width": 150.0, "height": 200.0}],
        "dimensions": [
            {"type": "linear", "id": "w", "value": 150.0, "target": "plate.w"},
            {"type": "linear", "id": "h", "value": 200.0, "target": "plate.h"},
        ],
        "features": [
            {"kind": "hole", "id": f"h{i}", "center": [30.0 + 20 * i, 40.0],
             "diameter": d}
            for i, d in enumerate(holes)
        ],
        "ops": [{"kind": "extrude", "profile": "plate", "height": thickness}],
        "metadata": meta,
    }).ir


def test_the_phantom_holes_are_refused() -> None:
    found = _unmakeable_holes(_ir([0.32, 0.32, 0.32, 0.34]))
    assert [f[0] for f in found] == ["h0", "h1", "h2", "h3"], found
    assert all(t == 6.0 for _, _, t in found)


def test_it_stops_the_job() -> None:
    report = verify_sketch_ir(_ir([0.32, 0.32]), ocr_text="")
    codes = {i.code for i in report.issues}
    assert "hole_smaller_than_material" in codes, codes
    assert not report.ok
    blocking = {i.code for i in report.issues if i.severity == "error"}
    assert "hole_smaller_than_material" in blocking, report.issues


@pytest.mark.parametrize(
    ("name", "dia", "thickness"),
    [
        ("596-BIN", 4.0, 2.0),
        ("RK01", 6.0, 3.0),
        ("074-NAM", 12.0, 5.0),
        ("182-NAM", 5.0, 8.0),
    ],
)
def test_every_real_drawing_in_the_corpus_passes(name, dia, thickness) -> None:
    """The smallest hole each corpus drawing actually carries, over its own gauge."""
    assert _unmakeable_holes(_ir([dia], thickness=thickness)) == [], name


def test_the_smallest_real_ratio_keeps_a_wide_margin() -> None:
    """182-NAM sits at 0.625 -- three times the gate. A drawing does not squeak past."""
    assert _unmakeable_holes(_ir([5.0], thickness=8.0)) == []
    assert _unmakeable_holes(_ir([1.6], thickness=8.0)) == [], "0.2 exactly is allowed"
    assert _unmakeable_holes(_ir([1.5], thickness=8.0)), "just under is not"


def test_without_a_thickness_there_is_nothing_to_measure_against() -> None:
    ir = _ir([0.32], thickness=6.0, in_meta=False)
    for op in ir.ops:
        object.__setattr__(op, "height", 0.0)
    assert _unmakeable_holes(ir) == []


def test_the_extrude_answers_when_the_metadata_does_not() -> None:
    assert _unmakeable_holes(_ir([0.32], thickness=6.0, in_meta=False))


def test_a_plate_with_no_holes_says_nothing() -> None:
    assert _unmakeable_holes(_ir([])) == []


def _joined(hole_dia: float, plate_t: float) -> object:
    """4586-HT after its channel was formed: a 150 mm-long formed section first, then a flat 170 x 125 plate."""
    return parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [
            {"kind": "polygon", "id": "p1_l_profile",
             "points": [[0, 0], [150, 0], [150, 6], [6, 6], [6, 44], [0, 44]]},
            {"kind": "rect", "id": "p1b_plate", "corner": [170, 0], "width": 170, "height": 125},
        ],
        "dimensions": [],
        "features": [{"kind": "hole", "id": "p1b_h1", "center": [255, 62.5], "diameter": hole_dia}],
        "ops": [{"kind": "extrude", "profile": "p1_l_profile", "height": 150.0},
                {"kind": "extrude", "profile": "p1b_plate", "height": plate_t}],
        "metadata": {},
    }).ir


def test_a_formed_part_s_length_is_not_the_material_of_another_part_s_hole() -> None:
    """MEASURED 2026-11-26 on 4586-HT: the channel's 150 mm length was taken as the material of the Ø10 hole."""
    assert _unmakeable_holes(_joined(10.0, 4.0)) == []


def test_a_hole_is_judged_against_the_body_it_is_in() -> None:
    assert _unmakeable_holes(_joined(0.3, 6.0)) == [("p1b_h1", 0.3, 6.0)]


def test_each_hole_is_judged_against_its_own_plate() -> None:
    """Two flat plates of different gauges: a Ø4 hole in the 4 mm plate is not judged against the 25 mm one (whose floor is 5)."""
    ir = parse_sketch_ir({
        "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "thick", "corner": [0, 0], "width": 100, "height": 100},
                     {"kind": "rect", "id": "thin", "corner": [120, 0], "width": 100, "height": 100}],
        "dimensions": [],
        "features": [{"kind": "hole", "id": "h1", "center": [170, 50], "diameter": 4.0}],
        "ops": [{"kind": "extrude", "profile": "thick", "height": 25.0},
                {"kind": "extrude", "profile": "thin", "height": 4.0}],
        "metadata": {},
    }).ir
    assert _unmakeable_holes(ir) == []
