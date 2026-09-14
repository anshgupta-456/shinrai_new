"""feature_cap — the model's enumeration is bounded by the drawing, deterministically.

The fixture is the measured runaway (STL-RESCORE-2026-09-04, pass C, complex_drawing_1):
a 495 x 660 plate, read correctly, followed by 152 holes in a 4 x 38 grid stepping
20 mm to y = 760. Every rule here is asserted on that shape first, then on the shapes
that must NOT trigger it.
"""
from __future__ import annotations

import copy

import pytest

from factory_kernel.clarify_policy import is_hard, is_soft
from factory_kernel.feature_cap import (
    cap_features,
    expected_hole_count,
    max_features_default,
    printed_diameters,
)
from factory_kernel.ir import parse_sketch_ir

PLATE_OCR = "BASE PLATE  SS400  495 x 660  t6  5-φ9"


def _plate(holes, *, entities=None, ocr=None):
    return {
        "units": "mm",
        "view": "front",
        "entities": entities
        or [{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 495, "height": 660}],
        "dimensions": [],
        "features": holes,
        "ops": [{"kind": "extrude", "profile": "plate", "height": 6}],
        "clarify": [],
        "metadata": {},
    }


def _runaway_grid(cols=4, rows=38, pitch=20.0, dia=9.0, x0=60.0):
    """The measured pathology: a regular grid that walks straight off the plate."""
    holes = []
    n = 0
    for r in range(rows):
        for c in range(cols):
            n += 1
            holes.append(
                {"kind": "hole", "id": f"h{n}", "center": [x0 + c * 120.0, pitch * (r + 1)], "diameter": dia}
            )
    return holes


# ── the measured runaway ────────────────────────────────────────────────────


def test_runaway_grid_is_capped_to_the_sheet_and_flagged_hard():
    ir = _plate(_runaway_grid())
    assert len(ir["features"]) == 152
    out, rep = cap_features(ir, ocr_text=PLATE_OCR)
    assert rep.applied
    assert rep.holes_before == 152
    assert rep.expected_holes == 5
    # Rows 34..38 (y = 680..760) are off a 660-tall plate in BOTH frames.
    assert rep.dropped_outside == 4 * 5
    assert rep.holes_after == 5
    assert rep.dropped_overrun == 152 - 20 - 5
    holes = [f for f in out["features"] if f["kind"] == "hole"]
    assert len(holes) == 5
    assert all(0 <= h["center"][1] <= 660 for h in holes)
    codes = [c["code"] for c in out["clarify"]]
    assert codes == ["hole_count_overrun"]
    assert is_hard("hole_count_overrun") and not is_soft("hole_count_overrun")
    assert out["metadata"]["feature_cap"]["dropped_overrun"] == rep.dropped_overrun
    # The plate itself is untouched — this was never a plate problem.
    assert out["entities"] == ir["entities"]
    assert out["ops"] == ir["ops"]


def test_capped_ir_still_parses_and_the_clarify_blocks():
    out, _ = cap_features(_plate(_runaway_grid()), ocr_text=PLATE_OCR)
    parsed = parse_sketch_ir(out)
    assert parsed.ir is not None
    assert parsed.ok is False  # a hard clarify is present — not ready, but a solid to edit
    assert [c.code for c in parsed.clarify] == ["hole_count_overrun"]


def test_input_is_never_mutated():
    ir = _plate(_runaway_grid())
    before = copy.deepcopy(ir)
    cap_features(ir, ocr_text=PLATE_OCR)
    assert ir == before


# ── what must NOT trigger ───────────────────────────────────────────────────


def test_a_sane_reading_is_returned_as_the_same_object():
    holes = [
        {"kind": "hole", "id": f"h{i}", "center": [c, 40.0], "diameter": 9.0}
        for i, c in enumerate([60.0, 180.0, 300.0, 420.0], start=1)
    ]
    ir = _plate(holes)
    out, rep = cap_features(ir, ocr_text="PLATE 495 x 660 t6 4-φ9")
    assert out is ir, "a no-op must be byte-identical, and the cheapest proof is identity"
    assert not rep.applied
    assert rep.holes_after == 4 and rep.expected_holes == 4
    assert rep.clarify == []


def test_borderline_over_count_is_left_to_verify():
    """Four callouts, six holes: two unlabelled holes are common. Not a runaway."""
    holes = [
        {"kind": "hole", "id": f"h{i}", "center": [40.0 + 70 * i, 300.0], "diameter": 9.0}
        for i in range(6)
    ]
    ir = _plate(holes)
    out, rep = cap_features(ir, ocr_text="PLATE 495 x 660 t6 4-φ9")
    assert out is ir
    assert rep.dropped_overrun == 0


def test_no_features_is_a_no_op():
    ir = _plate([])
    out, rep = cap_features(ir, ocr_text=PLATE_OCR)
    assert out is ir and not rep.applied


def test_centre_origin_frame_is_not_mistaken_for_off_plate():
    """The model may put the plate's centre at the origin; negative coordinates are
    then inside. Only a hole outside BOTH frames is outside."""
    holes = [
        {"kind": "hole", "id": "h1", "center": [-200.0, -300.0], "diameter": 9.0},
        {"kind": "hole", "id": "h2", "center": [200.0, 300.0], "diameter": 9.0},
        {"kind": "hole", "id": "h3", "center": [200.0, -300.0], "diameter": 9.0},
    ]
    ir = _plate(holes)
    out, rep = cap_features(ir, ocr_text="495 x 660 3-φ9")
    assert out is ir
    assert rep.dropped_outside == 0


def test_all_holes_outside_means_the_frame_is_wrong_not_the_holes():
    """Page-space coordinates on every hole: nothing is inside either frame, so the
    cap must NOT delete the model's whole hole set — hole_normalize re-frames those."""
    holes = [
        {"kind": "hole", "id": f"h{i}", "center": [1200.0 + 50 * i, 900.0], "diameter": 9.0}
        for i in range(4)
    ]
    ir = _plate(holes)
    out, rep = cap_features(ir, ocr_text="495 x 660 4-φ9")
    assert out is ir
    assert rep.dropped_outside == 0
    assert "containment_skipped_frame_mismatch" in rep.notes


def test_duplicates_collapse_to_one():
    holes = [
        {"kind": "hole", "id": "h1", "center": [60.0, 60.0], "diameter": 9.0},
        {"kind": "hole", "id": "h1b", "center": [60.2, 60.1], "diameter": 9.05},
        {"kind": "hole", "id": "h2", "center": [400.0, 60.0], "diameter": 9.0},
    ]
    out, rep = cap_features(_plate(holes), ocr_text="2-φ9")
    assert rep.dropped_duplicates == 1
    assert [f["id"] for f in out["features"]] == ["h1", "h2"]
    assert rep.clarify == [], "a duplicate is not an overrun — no clarify, just the drop"
    assert rep.applied


def test_disk_outline_containment():
    disk = [{"id": "disk", "kind": "circle", "center": [0, 0], "diameter": 100}]
    holes = [
        {"kind": "hole", "id": "h1", "center": [40.0, 0.0], "diameter": 9.0},
        {"kind": "hole", "id": "h2", "center": [0.0, 40.0], "diameter": 9.0},
        {"kind": "hole", "id": "h3", "center": [300.0, 0.0], "diameter": 9.0},  # off the disk
    ]
    out, rep = cap_features(_plate(holes, entities=disk), ocr_text="FLANGE φ100 2-φ9")
    assert rep.outline == "circle"
    assert rep.dropped_outside == 1
    assert [f["id"] for f in out["features"]] == ["h1", "h2"]


# ── the ranking when the surplus has to be cut ──────────────────────────────


def test_overrun_keeps_inside_and_printed_diameter_holes_first():
    """Among the runaway, a hole that is inside the outline AND has a diameter the sheet
    prints outranks one that is merely early in the emission order."""
    holes = [{"kind": "hole", "id": f"junk{i}", "center": [30.0 + 10 * i, 30.0], "diameter": 3.3}
             for i in range(12)]
    holes.append({"kind": "hole", "id": "real1", "center": [100.0, 100.0], "diameter": 9.0})
    holes.append({"kind": "hole", "id": "real2", "center": [400.0, 100.0], "diameter": 9.0})
    out, rep = cap_features(_plate(holes), ocr_text="495 x 660 2-φ9")
    kept = [f["id"] for f in out["features"]]
    assert kept == ["real1", "real2"], kept
    assert rep.dropped_overrun == 12


def test_no_callout_caps_at_the_budget_with_the_feature_code(monkeypatch):
    monkeypatch.setenv("FACTORY_FEATURE_CAP_MAX", "6")
    assert max_features_default() == 6
    holes = [{"kind": "hole", "id": f"h{i}", "center": [30.0 + 15 * i, 300.0], "diameter": 5.0}
             for i in range(25)]
    out, rep = cap_features(_plate(holes), ocr_text="PLATE 495 x 660 t6")
    assert rep.expected_holes == 0
    assert rep.holes_after == 6
    assert [c["code"] for c in out["clarify"]] == ["feature_count_overrun"]
    assert is_hard("feature_count_overrun")


def test_explicit_max_features_overrides_the_env(monkeypatch):
    monkeypatch.setenv("FACTORY_FEATURE_CAP_MAX", "6")
    holes = [{"kind": "hole", "id": f"h{i}", "center": [30.0 + 15 * i, 300.0], "diameter": 5.0}
             for i in range(25)]
    _out, rep = cap_features(_plate(holes), ocr_text="", max_features=10)
    assert rep.holes_after == 10


def test_non_hole_features_are_bounded_by_the_same_budget():
    feats = [
        {"kind": "feature", "id": f"c{i}", "feature_type": "chamfer", "center": None,
         "params": {"distance": 1}, "confidence": 0.5}
        for i in range(30)
    ]
    out, rep = cap_features(_plate(feats), ocr_text="", max_features=8)
    assert rep.dropped_features_overrun == 22
    assert len(out["features"]) == 8
    assert [c["code"] for c in out["clarify"]] == ["feature_count_overrun"]


def test_existing_clarify_codes_are_kept_and_not_duplicated():
    ir = _plate(_runaway_grid())
    ir["clarify"] = [{"code": "hole_position", "message_en": "x", "message_ja": ""},
                     {"code": "hole_count_overrun", "message_en": "older", "message_ja": ""}]
    out, _ = cap_features(ir, ocr_text=PLATE_OCR)
    codes = [c["code"] for c in out["clarify"]]
    assert codes == ["hole_position", "hole_count_overrun"]
    assert out["clarify"][1]["message_en"] == "older"


# ── evidence parsing ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("5-φ9", 5),
        ("4-φ7  2-φ9", 6),
        ("2x3-φ6", 6),
        ("4-φ7 plus a lone φ12 bore", 5),
        ("φ100 disk, 6-φ9 P.C.D 80", 7),
        ("6-の9 handwritten", 6),
        ("PLATE 495 x 660 t6", 0),
        ("4-M8 tapped", 4),
        # A size without n- is not a count. Metalman FAX 452-260702 writes
        # `穴は 13φ`; treating that as expected=1 capped nine named holes to one
        # (measured 2026-09-13, job 795a718e).
        ("穴は 13φ", 0),
        ("MAIL SHEET t3.2 切板 穴は13％", 0),
        ("t3.2 L曲げ 5φ穴 ℓ=2582", 0),
        ("穴はφ13", 0),
        ("4-φ7 穴は 13φ", 4),
    ],
)
def test_expected_hole_count(text, expected):
    n, _ev = expected_hole_count(text)
    assert n == expected, (text, n)


def test_printed_diameters_reads_every_phi():
    assert printed_diameters("4-φ7 φ12.5 Ø9") == [7.0, 12.5, 9.0]


def test_a_size_note_does_not_cap_named_holes():
    """`穴は 13φ` says how big the holes are, not that there is one of them.

    Measured 2026-09-13 on Metalman FAX 452-260702 page 1: Qwen named h1..h9,
    fill created nine Ø13 holes, then the post-merge cap read expected=1 from
    that note and kept only h1. The operator banner was ~14 called out, 4
    modelled — the eight dropped ids were still sitting in dimensions.
    """
    holes = [
        {"kind": "hole", "id": f"h{i}", "center": [20.0 + 30.0 * i, 72.5], "diameter": 13.0}
        for i in range(1, 10)
    ]
    ir = _plate(
        holes,
        entities=[{"id": "plate", "kind": "rect", "corner": [0, 0], "width": 308, "height": 145}],
    )
    out, rep = cap_features(ir, ocr_text="KEYTEC t3.2 切板 (ミガキ) 穴は 13φ")
    assert out is ir
    assert not rep.applied
    assert rep.dropped_overrun == 0
    assert len([f for f in out["features"] if f.get("kind") == "hole"]) == 9
