"""CADIMPROVEMENTPLAN20260828 §4.2 — the datum a widened vocabulary must still demand.

v2 lets the extractor propose counterbores, slots, threads, patterns. Widening what may
be PROPOSED without widening what must be KNOWN would be a straight loss: a counterbore
with no depth is not a counterbore, it is a word, and a word that reaches the emitter as
a realized feature becomes a hole of some depth nobody chose.

The messages name the missing NUMBER, not the feature. "counterbore incomplete" sends an
operator back to the drawing to work out which of three values we meant.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

KERNEL = Path(__file__).resolve().parents[1]
if str(KERNEL) not in sys.path:
    sys.path.insert(0, str(KERNEL))

from factory_kernel.clarify_policy import is_hard
from factory_kernel.feature_datums import FEATURE_DATUMS, datum_clarify, missing_datums
from factory_kernel.ir import parse_sketch_ir
from factory_kernel.verify import verify_sketch_ir


def test_a_complete_counterbore_asks_nothing() -> None:
    assert missing_datums("counterbore", {"thru_dia": 7, "cbore_dia": 12, "cbore_depth": 4}) == []


def test_each_missing_datum_gets_its_own_code() -> None:
    codes = missing_datums("counterbore", {"thru_dia": 7})
    assert codes == ["cbore_dia", "cbore_depth"]


def test_a_zero_datum_is_a_value_nobody_read() -> None:
    """The falsy-zero mistake of §3.1, arriving from the other direction: a zero-depth
    counterbore is not a shallow counterbore."""
    assert "cbore_depth" in missing_datums(
        "counterbore", {"thru_dia": 7, "cbore_dia": 12, "cbore_depth": 0}
    )


def test_a_synonym_the_drawing_uses_counts_as_present() -> None:
    assert missing_datums("thread", {"thread_spec": "M8"}) == []
    assert missing_datums("pattern", {"qty": 4}) == []
    assert missing_datums("bolt_circle", {"count": 6, "bolt_circle_diameter": 80}) == []


def test_a_synonym_reports_once_not_three_times() -> None:
    """One missing datum, one question — the operator must not see it repeated."""
    codes = missing_datums("bolt_circle", {})
    assert sorted(codes) == ["pattern_count", "pattern_pcd"]


def test_a_boolean_is_not_a_dimension() -> None:
    assert "slot_width" in missing_datums("slot", {"length": 20, "width": True})


def test_an_unknown_feature_type_demands_nothing() -> None:
    """The table is the contract; a type not in it is carried, not interrogated."""
    assert missing_datums("mystery", {}) == []
    assert datum_clarify("mystery", "f1", {}) == []


def test_the_message_names_the_feature_and_the_datum_in_both_languages() -> None:
    items = datum_clarify("slot", "s1", {"length": 20})
    assert len(items) == 1
    assert items[0].code == "slot_width"
    assert "s1" in items[0].message_en and "slot width" in items[0].message_en
    assert "s1" in items[0].message_ja and "長穴の幅" in items[0].message_ja


def test_every_new_code_blocks_by_default() -> None:
    """clarify_policy treats an unrecognised code as HARD — the alternative default is
    a solid that is confidently the wrong part."""
    for rows in FEATURE_DATUMS.values():
        for _name, code, _en, _ja in rows:
            assert is_hard(code) or code.startswith(("chamfer", "fillet")), code


# ── through verify, where an operator actually sees it ──────────────────────

def _verify(feature: dict):
    doc = {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 60}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 10}],
        "features": [feature],
    }
    res = parse_sketch_ir(doc)
    assert res.ir is not None, res.errors
    return verify_sketch_ir(res.ir, ocr_text="plate 100 x 60 t10")


def test_verify_names_the_missing_datum_of_an_unrealized_feature() -> None:
    report = _verify({
        "kind": "feature", "id": "cb1", "feature_type": "counterbore",
        "center": [50, 30], "params": {"thru_dia": 7},
    })
    codes = {i.code for i in report.issues}
    assert "unrealized_feature" in codes, "the existing honesty gate still fires"
    assert "cbore_dia" in codes and "cbore_depth" in codes


def test_a_feature_the_emitter_did_build_is_not_re_litigated() -> None:
    report = _verify({
        "kind": "feature", "id": "cb1", "feature_type": "counterbore",
        "center": [50, 30],
        "params": {"thru_dia": 7, "cbore_dia": 12, "cbore_depth": 4},
    })
    codes = {i.code for i in report.issues}
    assert "cbore_depth" not in codes and "unrealized_feature" not in codes


def test_the_datum_notes_do_not_double_count_the_score() -> None:
    """The hard block already came from unrealized_feature; naming the datum is an
    advisory on top of it, not a second penalty."""
    report = _verify({
        "kind": "feature", "id": "cb1", "feature_type": "counterbore",
        "center": [50, 30], "params": {"thru_dia": 7},
    })
    datum_issues = [i for i in report.issues if i.code in ("cbore_dia", "cbore_depth")]
    assert datum_issues and all(i.severity == "warn" for i in datum_issues)


def test_two_incomplete_features_of_one_type_ask_once() -> None:
    doc = {
        "entities": [{"kind": "rect", "id": "plate", "corner": [0, 0], "width": 100, "height": 60}],
        "ops": [{"kind": "extrude", "profile": "plate", "height": 10}],
        "features": [
            {"kind": "feature", "id": "s1", "feature_type": "slot", "center": [20, 30], "params": {}},
            {"kind": "feature", "id": "s2", "feature_type": "slot", "center": [70, 30], "params": {}},
        ],
    }
    res = parse_sketch_ir(doc)
    report = verify_sketch_ir(res.ir, ocr_text="plate")
    assert [i.code for i in report.issues].count("slot_width") == 1
