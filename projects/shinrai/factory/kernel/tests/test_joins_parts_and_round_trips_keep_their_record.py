"""Joins, part markers and operator round-trips keep the record of what was read.

Audit 2026-09-24:

* A8 -- the 26B QA's mismatches were clarify items the commit reset erased.
* G2 -- `combine_page_irs` counted a page as modelled before the checks that drop it, and
  built fresh metadata, dropping every child's evidence record.
* G3 -- a hole callout (`2-φ6`, `2.3`) could anchor a part marker; a selected part that
  could not be located was read from the whole sheet with only a trace note.
* A7 -- an operator round-trip that dropped `position_source` made a laid-out hole `read`.
"""
from __future__ import annotations

from factory_kernel.engineering_ir import restore_machine_provenance
from factory_kernel.page_catalog import combine_page_irs
from factory_kernel.part_catalog import _matches_label
from factory_kernel.standing_notes import standing_notes


def _codes(ir) -> list[str]:
    return [n["code"] for n in standing_notes(ir)]


def _page(pid, *, metadata=None, ops=None, entities=None):
    return {
        "units": "mm",
        "entities": entities if entities is not None else [
            {"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100.0, "height": 50.0}],
        "features": [], "dimensions": [], "clarify": [],
        "ops": ops if ops is not None else [{"kind": "extrude", "profile": "plate", "height": 3.2}],
        "metadata": metadata or {"ocr_text": f"page {pid}"},
    }


def test_qa_mismatches_are_reported_and_an_outage_is_not_a_pass() -> None:
    assert "qa_mismatch" in _codes({"metadata": {"qa_reverify": {"consistent": False, "count": 2}}})
    assert _codes({"metadata": {"qa_reverify": {"consistent": None, "unavailable": True}}}) == []
    assert "qa_unavailable" in _codes(
        {"metadata": {"qa_reverify": {"unavailable": True, "required": True}}})
    assert _codes({"metadata": {"qa_reverify": {"consistent": False, "count": 2},
                                "operator_confirmed": True}}) == []


def test_a_page_with_no_body_is_named_not_counted() -> None:
    out = combine_page_irs([(1, _page(1)), (2, _page(2, entities=[], ops=[])), (3, _page(3))])
    meta = out["metadata"]
    assert meta["pages_modelled"] == [1, 3]
    assert meta["parts_without_body"] == [{"page": 2, "suffix": "", "reason": "no_entities"}]
    assert "part_not_modelled" in _codes(out)


def test_a_childs_evidence_survives_the_join() -> None:
    out = combine_page_irs([
        (1, _page(1, metadata={"ocr_text": "a", "ocr_only_fallback": True, "hole_size_unread": 2})),
        (2, _page(2, metadata={"ocr_text": "b", "hole_size_unread": 1,
                               "gauge_unread": {"used": 3.2}})),
    ])
    meta = out["metadata"]
    assert meta["ocr_only_fallback"] is True
    assert meta["hole_size_unread"] == 3
    assert meta["gauge_unread"] == {"used": 3.2}


def test_a_callout_is_not_a_part_marker() -> None:
    for text in ("2-φ6", "2.3", "1:1", "2x3", "4φ9", "2 - 6.6"):
        assert not _matches_label(text, "2") and not _matches_label(text, "1") \
            and not _matches_label(text, "4"), text
    for text in ("2. Plate", "② bracket", "(2) rib", "2"):
        assert _matches_label(text, "2"), text


def test_a_part_read_from_the_whole_sheet_is_reported() -> None:
    assert "part_not_located" in _codes({"metadata": {"part_scope": "whole_page"}})


def test_a_round_trip_keeps_the_position_source_of_holes_nobody_moved() -> None:
    stored = {
        "features": [
            {"kind": "hole", "id": "h1", "center": [10.0, 20.0], "diameter": 6,
             "position_source": "midline_default"},
            {"kind": "hole", "id": "h2", "center": [30.0, 20.0], "diameter": 6,
             "position_source": "vlm_proposed"},
        ],
        "metadata": {"gauge_unread": {"used": 3.2}, "verify_report": {"ok": True}},
    }
    submitted = {
        "features": [
            {"kind": "hole", "id": "h1", "center": [10.0, 20.0], "diameter": 6},
            {"kind": "hole", "id": "h2", "center": [35.0, 22.0], "diameter": 6},
        ],
        "metadata": {"operator_confirmed": True},
    }
    out = restore_machine_provenance(submitted, stored)
    by_id = {f["id"]: f for f in out["features"]}
    assert by_id["h1"]["position_source"] == "midline_default", "unmoved: provenance restored"
    assert "position_source" not in by_id["h2"], "moved by the operator: theirs"
    assert out["metadata"]["gauge_unread"] == {"used": 3.2}
    assert "verify_report" not in out["metadata"], "a stale report is never restored"
    assert out["metadata"]["operator_confirmed"] is True
