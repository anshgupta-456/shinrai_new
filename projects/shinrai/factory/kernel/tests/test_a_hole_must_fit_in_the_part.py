"""A hole the size of the part is not a hole.

MEASURED 2026-09-11 through the product API on RK01-00-002: the vision model proposed a
Ø38 hole in a plate 38 mm wide -- the part's own WIDTH offered as a bore -- and it
survived every rule in `cap_features`, because duplicate / containment / overrun each ask
about a hole's identity, position or count and none asks whether it could exist at all.
The job then reported `holes_off_plate`, which is the symptom rather than the cause: a
hole as wide as the stock has no centre that sits inside the material.

This is geometry, so it needs no callout to back it -- and the tests below check that it
does not start deciding things geometry cannot settle.
"""
from __future__ import annotations

from factory_kernel.feature_cap import cap_features


def _ir(plate, holes):
    return {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [plate],
        "features": [dict(kind="hole", id="h%d" % i, **h) for i, h in enumerate(holes)],
        "dimensions": [], "ops": [],
    }


RECT = {"kind": "rect", "id": "plate", "corner": [0.0, 0.0],
        "width": 38.0, "height": 80.0}
DISK = {"kind": "circle", "id": "disk", "center": [0.0, 0.0], "diameter": 120.0}


def _kept(ir):
    out, _r = cap_features(ir, ocr_text="2-Ø6")
    return [f for f in out.get("features", []) if f.get("kind") == "hole"]


def test_a_hole_as_wide_as_the_plate_is_dropped() -> None:
    ir = _ir(RECT, [{"center": [19.0, 40.0], "diameter": 38.0}])
    assert _kept(ir) == []


def test_a_hole_wider_than_the_short_side_is_dropped() -> None:
    """80 mm of length does not let a 50 mm hole through a 38 mm width."""
    ir = _ir(RECT, [{"center": [19.0, 40.0], "diameter": 50.0}])
    assert _kept(ir) == []


def test_a_hole_with_no_diameter_is_dropped() -> None:
    ir = _ir(RECT, [{"center": [12.5, 40.0], "diameter": None}])
    assert _kept(ir) == []


def test_real_holes_are_untouched() -> None:
    ir = _ir(RECT, [{"center": [19.0, 7.5], "diameter": 6.0},
                    {"center": [19.0, 72.5], "diameter": 6.0}])
    assert len(_kept(ir)) == 2


def test_a_large_but_possible_hole_survives() -> None:
    """The rule is "fits", not "is small" -- a 30 mm bore in a 38 mm plate is real."""
    ir = _ir(RECT, [{"center": [19.0, 40.0], "diameter": 30.0}])
    assert len(_kept(ir)) == 1


def test_the_same_rule_reads_a_disk_outline() -> None:
    ir = _ir(DISK, [{"center": [0.0, 0.0], "diameter": 120.0},
                    {"center": [40.0, 0.0], "diameter": 9.0}])
    kept = _kept(ir)
    assert [h["diameter"] for h in kept] == [9.0]


def test_nothing_is_dropped_when_the_outline_is_unknown() -> None:
    """With no outline there is no span, and a rule with no evidence must not fire."""
    ir = {
        "schema_version": 2, "units": "mm", "view": "front",
        "entities": [],
        "features": [{"kind": "hole", "id": "h0", "center": [1.0, 1.0],
                      "diameter": 999.0}],
        "dimensions": [], "ops": [],
    }
    assert len(_kept(ir)) == 1


def test_the_drop_is_reported_not_silent() -> None:
    ir = _ir(RECT, [{"center": [19.0, 40.0], "diameter": 38.0},
                    {"center": [19.0, 7.5], "diameter": 6.0}])
    _out, report = cap_features(ir, ocr_text="2-Ø6")
    assert report.dropped_impossible == 1
