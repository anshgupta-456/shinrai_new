"""Phase-6 tests — the report renderers + the QA gate.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Unit-tests the gate policy (block vs warn, configurable) against synthetic summaries,
then runs a real offline_pred oracle and asserts the report files + gate land in the
experiment dir and round-trip via report_from_experiment. Hermetic + offline.
"""
from __future__ import annotations

import copy
import json
import shutil
import sys
import tempfile
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parents[1]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))

from shinrai_bench.config import load_config  # noqa: E402
from shinrai_bench.reporting.report import (  # noqa: E402
    build_report,
    evaluate_gate,
    report_from_experiment,
)
from shinrai_bench.runner import run_benchmark  # noqa: E402

CONFIG = BENCH_ROOT / "config" / "default.yaml"
CORPUS_IR = BENCH_ROOT.parent / "eval" / "corpus" / "handwritten-sketch" / "ir"

_CLEAN = {
    "headline": {"total": 10, "pass": 10, "model_failures": 0, "infra_failures": 0,
                 "timeout": 0, "skipped": 0, "model_success_rate": 1.0,
                 "infra_error_rate": 0.0, "timeout_rate": 0.0, "valid_json_rate": 1.0},
    "status_distribution": {"PASS": 10}, "attribution": {"ok": 10},
    "latency_ms_total": {"avg": 5, "p50": 5, "p95": 6, "p99": 6},
    "per_dataset": {}, "per_tier": {},
    "metrics": {"eud_facets": {"overall_facet_accuracy": 0.95, "scored_facets": 50, "per_facet": {}},
                "geometry_prf": {"macro_f1": 0.9, "per_feature": {}}},
}


def _summary(**patch):
    s = copy.deepcopy(_CLEAN)
    for dotted, val in patch.items():
        node = s
        parts = dotted.split(".")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = val
    return s


def test_gate_clean_passes() -> None:
    cfg = load_config(str(CONFIG))
    recs = evaluate_gate(_CLEAN, cfg)
    assert [r.level for r in recs] == ["ok"]
    assert build_report(_CLEAN, [], {}, cfg).gate_ok


def test_false_ready_blocks() -> None:
    cfg = load_config(str(CONFIG))
    s = _summary()
    s["metrics"]["geometry_honesty"] = {"false_ready": 2, "avg_score": 0.5, "pass_rate": 0.3, "n": 5}
    recs = evaluate_gate(s, cfg)
    fr = next(r for r in recs if r.key == "false_ready")
    assert fr.level == "block"
    assert not build_report(s, [], {}, cfg).gate_ok


def test_infra_blocks_but_low_accuracy_only_warns() -> None:
    cfg = load_config(str(CONFIG))
    # infra over ceiling → block
    s1 = _summary(**{"headline.infra_error_rate": 0.20})
    assert any(r.key == "infra_error_rate" and r.level == "block" for r in evaluate_gate(s1, cfg))
    # facet accuracy below floor → WARN (default block_on excludes it) → gate still ok
    s2 = copy.deepcopy(_CLEAN)
    s2["metrics"]["eud_facets"]["overall_facet_accuracy"] = 0.30
    recs = evaluate_gate(s2, cfg)
    fa = next(r for r in recs if r.key == "facet_accuracy")
    assert fa.level == "warn"
    assert build_report(s2, [], {}, cfg).gate_ok


def test_block_on_is_configurable() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        ov = tmp / "ov.yaml"
        ov.write_text('evaluation:\n  gate:\n    block_on: ["facet_accuracy"]\n', encoding="utf-8")
        cfg = load_config(str(CONFIG), str(ov))
        s = copy.deepcopy(_CLEAN)
        s["metrics"]["eud_facets"]["overall_facet_accuracy"] = 0.30
        assert not build_report(s, [], {}, cfg).gate_ok   # now blocks
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_renderers_produce_all_formats() -> None:
    cfg = load_config(str(CONFIG))
    manifest = {"run_id": "abc123", "name": "t", "seed": 1,
                "selection": {"model": "gemma26b", "pipeline_mode": "offline_pred", "datasets": ["d"]},
                "git": {"sha": "deadbeef" * 5, "dirty": False}, "suite": {"version": "2.0.0"}}
    rows = [{"sample_id": "x", "status": "JSON_ERROR", "terminal_stage": "vision_eud",
             "error": "bad json", "stages": [{"stage": "vision_eud", "status": "JSON_ERROR", "latency_ms": 2}]}]
    rep = build_report(_summary(**{"headline.model_failures": 1}), rows, manifest, cfg)
    md = rep.to_markdown()
    assert "# SHINRAI Benchmark Report" in md and "## Failure Breakdown" in md and "GATE:" in md
    js = rep.to_json()
    assert js["gate"]["ok"] in (True, False) and "summary" in js
    htm = rep.to_html()
    assert "<table>" in htm and "GATE" in htm and "abc123" in htm
    assert "bad json" in md            # the failure surfaced in Top Failures


def test_run_writes_reports_and_roundtrips() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        pred_dir = tmp / "preds"
        pred_dir.mkdir()
        for g in sorted(CORPUS_IR.glob("*.json")):
            (pred_dir / f"{g.stem}.sketchir.json").write_text(g.read_text(encoding="utf-8"), encoding="utf-8")
        ov = tmp / "ov.yaml"
        ov.write_text(f'paths:\n  experiments_dir: "{(tmp / "exp").as_posix()}"\n', encoding="utf-8")
        cfg = load_config(str(CONFIG), str(ov))
        outcome = run_benchmark(cfg, mode="offline_pred", pred_dir=str(pred_dir), name="rep")
        assert outcome.ok and outcome.gate_ok
        rd = outcome.experiment.run_dir
        for fmt in ("md", "json", "html"):
            assert (rd / f"report.{fmt}").is_file()
        # manifest recorded the gate
        man = json.loads((rd / "manifest.json").read_text(encoding="utf-8"))
        assert man["gate"]["ok"] is True
        # regenerate from the stored dir with no live state
        rep2 = report_from_experiment(rd, cfg)
        assert rep2.gate_ok and "Executive Summary" in rep2.to_markdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} reporting tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
