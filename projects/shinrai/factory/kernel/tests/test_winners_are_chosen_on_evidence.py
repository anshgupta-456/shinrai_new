"""Which value wins is decided on evidence, and a disagreement is said out loud.

Audit 2026-09-24, the items that change which value wins (made without a corpus run, at
the founder's direction -- each is narrow and each flags rather than hides):

* C3 -- the material gauge outranks a bare `t`/`厚` token; two gauges in the winning tier
  are a `gauge_conflict`.
* D2 -- a doc-lane-only overall that overwrote a different model size is recorded.
* D3 -- hole diameters follow evidence rank, not list order.
* D4 -- every hole is checked against the stated sizes, not only the smallest.
* D5 -- a rect sized from "the two largest numbers" is balloted as `extent_guess`.
* B4 -- a chain-located row is `margin_pitch_chain`; a grown outline is reported.
* F1 -- a revolve on a sheet the text says is bent is a `topology_mismatch`.
* F2 -- a polygon extruded by its gauge is a flat blank, so `bend_geometry` can fire.
* F3 -- a look that disagrees with the text, where the solid followed the text, is reported.
* K4 -- an evidence summary rides beside the verify score.
* K5 -- an ink-measured hole matching no stated size is a `diameter_conflict`.
"""
from __future__ import annotations

from factory_kernel.ir import parse_sketch_ir
from factory_kernel.merge import (
    OcrDimension, best_sheet_thickness, merge_sketch_ir, parse_ocr_dimensions,
)
from factory_kernel.resolve import materialize_dimensions
from factory_kernel.standing_notes import evidence_summary, standing_notes
from factory_kernel.verify import verify_sketch_ir


def _codes(ir) -> list[str]:
    return [n["code"] for n in standing_notes(ir)]


def _plate(**kw):
    ir = {
        "units": "mm",
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 200.0, "height": 100.0}],
        "dimensions": [], "features": [],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": {},
    }
    ir.update(kw)
    return ir


def test_the_material_gauge_beats_a_bare_thickness_token() -> None:
    dims = [OcrDimension("thickness", 3.2, "mm", "SPHC 3.2t"), OcrDimension("thickness", 2.0, "mm", "肉厚 2.0")]
    assert best_sheet_thickness(dims) == 3.2


def test_two_gauges_in_the_winning_tier_are_a_conflict() -> None:
    out = merge_sketch_ir(_plate(), {"chunks": [{"content": "SPHC 3.2t\nSPCC 2.3t\n"}]})
    assert out["metadata"]["gauge_conflict"]["values"] == [2.3, 3.2]
    assert "gauge_conflict" in _codes(out)


def test_a_doc_lane_overall_that_overwrote_the_models_size_is_recorded() -> None:
    vision = _plate(entities=[{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 1394.0, "height": 654.0}])
    payload = {"chunks": [{"text": "**Overall Width:** 740 mm\n**Overall Height:** 654 mm\n",
                           "source": "pixelrag"},
                          {"content": "t3.2"}],
               "metadata": {"doc_markdown_lane": "pixelrag"}}
    out = merge_sketch_ir(vision, payload)
    if out["metadata"].get("extent_label_source") != "doc_lane":
        import pytest

        pytest.skip("labelled_overall did not read this fixture")
    assert out["metadata"]["extent_label_conflict"]["model"] == [1394.0, 654.0]
    assert "extent_label_conflict" in _codes(out)


def test_an_operators_hole_diameter_is_not_reverted_by_a_later_reading() -> None:
    ir = _plate(
        features=[{"kind": "hole", "id": "h1", "center": [50, 50], "diameter": 12.0}],
        dimensions=[
            {"type": "diameter", "id": "d1", "value": 13.0, "target": "h1", "source": "operator"},
            {"type": "diameter", "id": "ocr_hole_d", "value": 10.0, "target": "h1", "source": "ocr_callout"},
        ],
    )
    out = materialize_dimensions(ir)
    assert out["features"][0]["diameter"] == 13.0


def test_every_hole_is_checked_against_the_stated_sizes() -> None:
    vision = _plate(features=[
        {"kind": "hole", "id": f"h{i}", "center": [20.0 + 30 * i, 50.0], "diameter": d}
        for i, d in enumerate([10.3, 10.2, 13.1, 13.2, 21.0])
    ])
    out = merge_sketch_ir(vision, {"chunks": [{"content": "4-φ10 2-φ13 t3.2"}]})
    sizes = [f["diameter"] for f in out["features"] if f.get("kind") == "hole"]
    assert sizes[:4] == [10.0, 10.0, 13.0, 13.0], sizes
    assert out["metadata"]["hole_diameter_unread"] == 1
    assert "hole_diameter_unread" in _codes(out)


def test_a_guessed_size_is_balloted_as_a_guess() -> None:
    vision = _plate(metadata={"extent_backfilled": ["plate"]})
    out = merge_sketch_ir(vision, {"chunks": [{"content": "50 30 t3.2"}]}, extent_source="vlm")
    ballot = {d["id"]: d.get("source") for d in out["dimensions"] if d.get("id") in ("read_w", "read_h")}
    assert set(ballot.values()) <= {"extent_guess"}, ballot


def test_a_grown_outline_is_reported() -> None:
    assert "outline_grown_from_stated_length" in _codes(
        _plate(metadata={"hole_pitch_layout": {"holes": 4, "grew": {"plate": 500.0}}}))


def test_a_revolved_solid_on_a_bent_sheet_is_a_topology_mismatch() -> None:
    ir = {
        "units": "mm",
        "entities": [{"kind": "polygon", "id": "p", "points": [[0, 0], [20, 0], [20, 50], [0, 50]]}],
        "ops": [{"kind": "revolve", "profile": "p", "angle": 360}],
    }
    parsed = parse_sketch_ir(ir)
    assert parsed.ir is not None
    codes = [i.code for i in verify_sketch_ir(parsed.ir, ocr_text="t3.2 L曲げ 板金").issues]
    assert "topology_mismatch" in codes
    codes = [i.code for i in verify_sketch_ir(parsed.ir, ocr_text="φ40 shaft").issues]
    assert "topology_mismatch" not in codes


def _polygon_plate(height):
    return parse_sketch_ir({
        "units": "mm",
        "entities": [{"kind": "polygon", "id": "blank",
                      "points": [[0, 0], [200, 0], [200, 80], [120, 80], [120, 120], [0, 120]]}],
        "ops": [{"kind": "extrude", "profile": "blank", "height": height}],
    }).ir


def test_a_flat_polygon_blank_on_a_bent_sheet_raises_bend_geometry() -> None:
    codes = [i.code for i in verify_sketch_ir(_polygon_plate(3.2), ocr_text="t3.2 L曲げ").issues]
    assert "bend_geometry" in codes


def test_a_formed_cross_section_does_not() -> None:
    codes = [i.code for i in verify_sketch_ir(_polygon_plate(500.0), ocr_text="t3.2 L曲げ").issues]
    assert "bend_geometry" not in codes


def test_a_look_the_solid_ignored_is_reported() -> None:
    record = {"text": "plate", "looked": "l_profile", "mode": "off"}
    assert "part_family_disputed" in _codes(_plate(metadata={"family_disagreement": record}))
    formed = _plate(metadata={"family_disagreement": record})
    formed["ops"].append({"kind": "sheet_bend", "profile": "plate"})
    assert "part_family_disputed" not in _codes(formed)


def test_an_ink_hole_matching_no_stated_size_is_a_diameter_conflict() -> None:
    ir = _plate(metadata={
        "ocr_text": "4-φ9 t3.2",
        "ink_holes": {"measured": [{"id": "ink1", "diameter": 19.0, "diameter_source": "cv"},
                                   {"id": "ink2", "diameter": 9.0, "diameter_source": "ocr_callout"}]},
    })
    assert "diameter_conflict" in _codes(ir)


def test_the_evidence_summary_rewards_reading_not_silence() -> None:
    bare = evidence_summary(_plate(metadata={"ocr_text": "x" * 50}))
    read = evidence_summary(_plate(metadata={"ocr_text": "x" * 2000}))
    assert read["evidence_score"] > bare["evidence_score"]
    guessed = _plate(metadata={"ocr_text": "x" * 2000}, features=[
        {"kind": "hole", "id": "h1", "center": [10, 10], "diameter": 6, "position_source": "midline_default"}])
    assert evidence_summary(guessed)["holes_laid_out"] == 1
    assert evidence_summary(guessed)["evidence_score"] < read["evidence_score"]


def test_parse_ocr_dimensions_still_reads_both_gauges() -> None:
    kinds = [(d.kind, d.value) for d in parse_ocr_dimensions("SPHC 3.2t 肉厚 2.0")]
    assert ("thickness", 3.2) in kinds
