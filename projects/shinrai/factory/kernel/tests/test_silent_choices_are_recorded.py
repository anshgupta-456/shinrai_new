"""Choices the kernel makes between disagreeing evidence are recorded, not silent.

Audit 2026-09-24, step 7:

* D1 -- two top-ranked readings of one edge from DIFFERENT sources: the larger won and
  verify then hid the loser. Now recorded (`edge_conflicts`) and reported.
* D7 -- a bound extent that the outline's own pixel scale contradicts was a note string
  nobody read. Now reported beyond 10 %.
* E4 -- a repair gate opened by an unbuildable code also ran `hole_count` and
  `dimension_match`; the caller can now skip them, and the operators that ran are recorded.
* E6 -- `feature_cap` judged containment against the FIRST rect, dropping a second
  plate's holes as "outside", on a counter nobody read.
* C5 -- the bend inference read its inner radius from any case-insensitive `R<digits>`
  and defaulted the gauge, all unrecorded.
"""
from __future__ import annotations

from factory_kernel.cad_j_repair import _infer_bend_meta_from_ocr, repair_ir_from_verify
from factory_kernel.feature_cap import cap_features
from factory_kernel.resolve import materialize_dimensions
from factory_kernel.standing_notes import standing_notes


def _codes(ir) -> list[str]:
    return [n["code"] for n in standing_notes(ir)]


def _plate(dims, width=1100.0):
    return {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": width, "height": 500.0}],
        "dimensions": dims, "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": {},
    }


def test_an_ocr_label_and_an_ink_span_that_disagree_are_recorded() -> None:
    out = materialize_dimensions(_plate([
        {"type": "linear", "id": "ocr_w", "value": 1100.0, "target": "plate.w", "source": "ocr_callout"},
        {"type": "linear", "id": "ink_w", "value": 1150.0, "target": "plate.w", "source": "ink_span"},
    ]))
    conflict = out["metadata"]["edge_conflicts"]["plate.w"]
    assert conflict["values"] == [1100.0, 1150.0]
    assert conflict["sources"] == ["ink_span", "ocr_callout"]
    assert "dimension_source_conflict" in _codes(out)


def test_the_print_outranks_the_models_reading() -> None:
    """K2: the model's number no longer ties a printed callout, so it cannot win on size."""
    out = materialize_dimensions(_plate([
        {"type": "linear", "id": "ocr_w", "value": 1100.0, "target": "plate.w", "source": "ocr_callout"},
        {"type": "linear", "id": "w", "value": 1150.0, "target": "plate.w", "source": "vlm"},
    ]))
    assert out["entities"][0]["width"] == 1100.0
    assert "edge_conflicts" not in out["metadata"]


def test_one_source_saying_one_thing_twice_is_not_a_conflict() -> None:
    out = materialize_dimensions(_plate([
        {"type": "linear", "id": "a", "value": 1100.0, "target": "plate.w", "source": "ocr_callout"},
        {"type": "linear", "id": "b", "value": 1150.0, "target": "plate.w", "source": "ocr_callout"},
    ]))
    assert "edge_conflicts" not in out["metadata"]


def test_rounding_is_not_a_conflict() -> None:
    out = materialize_dimensions(_plate([
        {"type": "linear", "id": "ocr_w", "value": 1100.0, "target": "plate.w", "source": "ocr_callout"},
        {"type": "linear", "id": "w", "value": 1105.0, "target": "plate.w", "source": "vlm"},
    ]))
    assert "edge_conflicts" not in out["metadata"]


def test_a_scale_that_contradicts_the_bound_size_is_reported() -> None:
    ir = _plate([])
    ir["metadata"]["extent_binding"] = {"notes": ["height_disagrees_with_scale:400_vs_516.0"]}
    assert "extent_scale_disagreement" in _codes(ir)
    ir["metadata"]["extent_binding"] = {"notes": ["height_disagrees_with_scale:400_vs_410.0"]}
    assert "extent_scale_disagreement" not in _codes(ir), "inside 10 %"
    ir["metadata"]["extent_binding"] = {"notes": ["scale_from_unverified_spans",
                                                  "height_disagrees_with_scale:400_vs_516.0"]}
    assert "extent_scale_disagreement" not in _codes(ir), "a weak scale is weak evidence"


def test_a_repair_caller_can_skip_operators_and_sees_which_ran() -> None:
    ir = _plate([{"type": "linear", "id": "w", "value": 900.0, "target": "plate.w", "source": "ocr_callout"}])
    text = "Overall Width: 900\nOverall Height: 500\n4-φ9\n"
    ran = repair_ir_from_verify(ir, text)
    skipped = repair_ir_from_verify(ir, text, skip=frozenset({"hole_count", "dimension_match"}))
    assert isinstance(ran["metadata"]["cad_j_repair"]["applied"], list)
    assert not {"hole_count", "dimension_match"} & set(skipped["metadata"]["cad_j_repair"]["applied"])


def test_a_second_plates_holes_are_not_dropped_as_outside_the_first() -> None:
    ir = {
        "units": "mm",
        "entities": [
            {"kind": "rect", "id": "a", "corner": [0, 0], "width": 100.0, "height": 60.0},
            {"kind": "rect", "id": "b", "corner": [150, 0], "width": 200.0, "height": 120.0},
        ],
        "features": [
            {"kind": "hole", "id": "h1", "center": [50, 30], "diameter": 8},
            *[{"kind": "hole", "id": f"b{i}", "center": [170 + 40 * i, 60], "diameter": 8}
              for i in range(4)],
        ],
        "ops": [{"kind": "extrude", "profile": "a", "height": 3.2},
                {"kind": "extrude", "profile": "b", "height": 3.2}],
        "metadata": {},
    }
    out, report = cap_features(ir, ocr_text="")
    assert report.dropped_outside == 0
    assert len([f for f in out["features"] if f.get("kind") == "hole"]) == 5


def test_a_dropped_outside_hole_is_reported() -> None:
    ir = _plate([], width=100.0)
    ir["entities"][0]["height"] = 60.0
    ir["features"] = [
        {"kind": "hole", "id": "h1", "center": [50, 30], "diameter": 8},
        {"kind": "hole", "id": "h2", "center": [400, 400], "diameter": 8},
    ]
    out, report = cap_features(ir, ocr_text="")
    assert report.dropped_outside == 1
    assert out["metadata"]["feature_cap_dropped"] == 1
    assert "hole_dropped_by_cap" in _codes(out)


def test_the_bend_radius_is_read_only_from_a_bend_radius() -> None:
    meta = _infer_bend_meta_from_ocr("t3.2 L曲げ\nOverall Length: 200 mm\nOverall Height: 80 mm\n"
                                     "Diameter 13 for 12 holes\n")
    assert meta is not None
    assert meta["radius"] != 13.0 and meta["radius"] != 12.0
    assert "radius" in meta["assumed"]
    meta = _infer_bend_meta_from_ocr("t3.2 L曲げ 内R2\nOverall Length: 200 mm\nOverall Height: 80 mm\n")
    assert meta is not None and meta["radius"] == 2.0 and "radius" not in meta["assumed"]


def test_a_gauge_nobody_read_is_recorded_as_assumed() -> None:
    meta = _infer_bend_meta_from_ocr("L曲げ\nOverall Length: 200 mm\nOverall Height: 80 mm\n")
    assert meta is not None and meta["thickness"] == 2.0 and "thickness" in meta["assumed"]


def test_an_assumed_bend_shape_is_reported_but_a_square_angle_alone_is_not() -> None:
    ir = _plate([])
    ir["metadata"]["bend_assumed"] = ["angle"]
    assert "bend_assumed" not in _codes(ir)
    ir["metadata"]["bend_assumed"] = ["radius", "angle"]
    assert "bend_assumed" in _codes(ir)
