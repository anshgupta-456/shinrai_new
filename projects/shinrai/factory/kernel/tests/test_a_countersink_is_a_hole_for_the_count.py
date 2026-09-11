"""The count gate must count the holes the model made, whatever kind it made them as.

MEASURED 2026-09-11 on RK01-00-002. The sheet calls out `2-Ø6` and `2-M5用皿モミ` -- four
holes. The vision lane modelled the two Ø6 as `hole` features and the two countersinks
as ONE `feature` of `feature_type: countersink` carrying `linked_ocr: ["2-M5用皿モミ"]`.
`_ir_feature_count` counted `kind == "hole"` only: "4 expected, 2 modelled", a hard
`feature_count_underfit`, on a job with every hole present.

A countersink is a hole with a chamfer, and the callout it names says how many. What is
counted here is what a hole-class feature STANDS FOR, never a chamfer or a fillet.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import _ir_feature_count, verify_sketch_ir

RK01_TEXT = "2-Ø6 (2 x Ø6)\n2-M5用皿モミ\n4-R3\nOverall Width: 38 mm\nOverall Height: 80 mm\n"


def _ir(features):
    parsed = parse_sketch_ir({
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
                      "width": 38.0, "height": 80.0}],
        "features": features, "dimensions": [], "ops": [],
    })
    assert parsed.ir is not None, parsed.errors
    return parsed.ir


HOLES = [{"kind": "hole", "id": "h1", "center": [19.0, 7.5], "diameter": 6.0},
         {"kind": "hole", "id": "h2", "center": [19.0, 72.5], "diameter": 6.0}]


def _csk(**over):
    f = {"kind": "feature", "id": "fs1", "feature_type": "countersink",
         "center": [19.0, 30.0], "params": {"thru_dia": 5, "csk_dia": 8},
         "linked_ocr": ["2-M5用皿モミ"]}
    f.update(over)
    return f


def test_a_countersink_from_a_two_count_callout_counts_as_two() -> None:
    assert _ir_feature_count(_ir(HOLES + [_csk()])) == 4


def test_an_explicit_count_param_wins() -> None:
    assert _ir_feature_count(_ir(HOLES + [_csk(params={"count": 3})])) == 5


def test_a_countersink_with_no_callout_counts_as_one() -> None:
    assert _ir_feature_count(_ir(HOLES + [_csk(linked_ocr=[])])) == 3


def test_a_chamfer_is_not_a_hole() -> None:
    chamfer = {"kind": "feature", "id": "c1", "feature_type": "chamfer",
               "params": {"size": 5}, "linked_ocr": ["4-C5"]}
    assert _ir_feature_count(_ir(HOLES + [chamfer])) == 2


def test_a_slot_feature_counts_like_the_slot_callout_it_came_from() -> None:
    slot = {"kind": "feature", "id": "s1", "feature_type": "slot", "center": [19.0, 40.0],
            "params": {"length": 20, "width": 10}, "linked_ocr": ["2-長穴 10x20"]}
    assert _ir_feature_count(_ir(HOLES + [slot])) >= 3


def test_holes_alone_are_counted_as_before() -> None:
    assert _ir_feature_count(_ir(HOLES)) == 2


def test_the_rk01_job_no_longer_underfits() -> None:
    report = verify_sketch_ir(_ir(HOLES + [_csk()]), ocr_text=RK01_TEXT)
    codes = [i.code for i in report.issues]
    assert "feature_count_underfit" not in codes, codes


def test_a_real_underfit_is_still_reported() -> None:
    """Two holes modelled against four called out, with no feature to make up the rest."""
    report = verify_sketch_ir(_ir(HOLES), ocr_text=RK01_TEXT)
    assert "feature_count_underfit" in [i.code for i in report.issues]
