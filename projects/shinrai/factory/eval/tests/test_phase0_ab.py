"""phase0_ab — the verdicts come from the records, and the report says what it cannot say."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from phase0_ab import (  # noqa: E402
    DEFAULT_CONFIGS,
    build_report,
    grammar_verdict,
    parse_configs,
    render_markdown,
    summarize_row,
    switch_header,
)


def _ev(grammar, violations=(), crops=0, lane="qwen9b"):
    return {"type": "extraction", "lane": lane, "grammar": grammar,
            "schema_violations": list(violations), "crops": crops, "pages": 1}


def test_default_configs_are_the_four_phase0_passes():
    assert list(DEFAULT_CONFIGS) == ["base", "crops", "eud", "crops+eud"]
    assert switch_header(DEFAULT_CONFIGS["crops+eud"]) == {
        "x-factory-switches": "FACTORY_EUD=1,FACTORY_VIEW_CROPS=1"
    }
    assert switch_header({}) == {}


def test_config_spec_parsing():
    cfg = parse_configs("base=;vec=FACTORY_VECTOR_PDF=0;both=FACTORY_VIEW_CROPS=1,factory_eud=1")
    assert cfg == {
        "base": {},
        "vec": {"FACTORY_VECTOR_PDF": "0"},
        "both": {"FACTORY_VIEW_CROPS": "1", "FACTORY_EUD": "1"},
    }


def test_grammar_verdict_reads_the_attempts():
    assert grammar_verdict([]) == "no_vlm_attempt"
    assert grammar_verdict([_ev("json_schema")]) == "enforced"
    assert grammar_verdict([_ev("json_schema", ["$.features: 152 items > maxItems 20"])]) == "ignored"
    assert grammar_verdict([_ev("json_object_fallback")]) == "refused"
    assert grammar_verdict([_ev("json_object")]) == "not_sent"
    assert grammar_verdict([{"type": "extraction", "lane": "ocr_fallback"}]) == "no_vlm_attempt"


def _record(w, h, iou, *, cap=None, binding=None, switches=None):
    meta = {"verify_report": {"reprojection": {"ok": iou >= 0.85, "min_iou": iou}}}
    if cap:
        meta["feature_cap"] = cap
    if binding:
        meta["extent_binding"] = binding
    return {
        "ir": {
            "entities": [{"id": "plate", "kind": "rect", "width": w, "height": h}],
            "dimensions": [{"id": "d_w", "target": "plate.w", "source": "ocr_positioned"},
                           {"id": "d_h", "target": "plate.h", "source": "extent_guess"}],
            "metadata": meta,
        },
        "switches": switches,
    }


def test_summary_pulls_the_switch_evidence_out_of_the_record():
    row = {"drawing": "complex_1.pdf", "verdict": "FAIL", "job": "j1", "detail": "x"}
    rec = _record(495, 660, 0.78, cap={"holes_before": 152, "holes_after": 5, "expected_holes": 5,
                                        "dropped_duplicates": 0, "dropped_outside": 20, "dropped_overrun": 127},
                  binding={"width": {"value": 495}, "height": {"value": 660}, "candidates": 2},
                  switches={"FACTORY_VIEW_CROPS": "1"})
    s = summarize_row(row, rec, [_ev("json_schema", crops=2), _ev("json_schema", crops=2)])
    assert s["plate"] == [495, 660]
    assert s["extent_sources"] == ["extent_guess", "ocr_positioned"]
    assert s["reprojection_iou"] == 0.78 and s["reprojection_ok"] is False
    assert s["grammar"] == "enforced" and s["vlm_attempts"] == 2 and s["crops_seen"] == 2
    assert s["cap"]["dropped_overrun"] == 127
    assert s["extent_binding"] == {"width": 495, "height": 660, "candidates": 2}
    assert s["switches"] == {"FACTORY_VIEW_CROPS": "1"}


def test_summary_survives_a_missing_record():
    s = summarize_row({"drawing": "x.pdf", "verdict": "UPLOAD-FAIL"}, None, [])
    assert s["plate"] is None and s["grammar"] == "no_vlm_attempt" and s["cap"] is None


def test_report_separates_iou_only_when_it_can():
    base = [
        summarize_row({"drawing": "a", "verdict": "PASS"}, _record(495, 660, 0.96), [_ev("json_schema")]),
        summarize_row({"drawing": "b", "verdict": "FAIL"}, _record(72, 54, 0.24), [_ev("json_schema", ["v"])]),
        summarize_row({"drawing": "c", "verdict": "NO-CAD"}, _record(1150, 765, 0.59), [_ev("json_object_fallback")]),
    ]
    crops = [
        summarize_row({"drawing": "a", "verdict": "PASS"}, _record(495, 660, 0.97), [_ev("json_schema", crops=2)]),
        summarize_row({"drawing": "b", "verdict": "PASS"}, _record(186, 80, 0.91,
                      cap={"dropped_duplicates": 3}), [_ev("json_schema", crops=3)]),
        summarize_row({"drawing": "c", "verdict": "NO-CAD"}, _record(1150, 765, 0.6), [_ev("json_schema", crops=1)]),
    ]
    report = build_report({"base": base, "crops": crops})
    assert report["configs"]["base"]["passed"] == 1 and report["configs"]["crops"]["passed"] == 2
    assert report["grammar"] == {"enforced": 4, "ignored": 1, "refused": 1}
    rp = report["reprojection"]
    assert rp["n"] == 6 and rp["separable"] is True
    assert rp["suggested_min_view_iou"] == round((0.91 + 0.6) / 2, 3)
    effect = {e["drawing"]: e for e in report["config_effect_vs_base"]}
    assert effect["b"]["verdict"] == "FAIL -> PASS" and effect["b"]["duplicates_dropped"] == 3
    md = render_markdown(report)
    assert "suggested MIN_VIEW_IOU" in md and "## crops — 2/3 PASS" in md


def test_report_refuses_to_suggest_a_threshold_that_does_not_separate():
    rows = [
        summarize_row({"drawing": "a", "verdict": "PASS"}, _record(1, 1, 0.80), []),
        summarize_row({"drawing": "b", "verdict": "FAIL"}, _record(1, 1, 0.85), []),
    ]
    report = build_report({"base": rows})
    assert report["reprojection"]["separable"] is False
    assert report["reprojection"]["suggested_min_view_iou"] is None
    assert "keep the gate advisory" in render_markdown(report)
