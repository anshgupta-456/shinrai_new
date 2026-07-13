"""Phase-5 tests — the metrics (wrapping verified v1 math) + runner integration.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Unit-tests each metric's score/aggregate against the real goldens, then runs a full
offline_pred oracle over the 14-sample corpus and asserts the aggregated numbers land
in metrics.json. Hermetic + offline.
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
from shinrai_bench.metrics import available_metrics, build_metrics  # noqa: E402
from shinrai_bench.metrics.eud_facets import EudFacetsMetric  # noqa: E402
from shinrai_bench.metrics.geometry_honesty import GeometryHonestyMetric  # noqa: E402
from shinrai_bench.metrics.geometry_prf import GeometryPrfMetric  # noqa: E402
from shinrai_bench.metrics.pipeline_outcome import PipelineOutcomeMetric  # noqa: E402
from shinrai_bench.runner import run_benchmark  # noqa: E402

CONFIG = BENCH_ROOT / "config" / "default.yaml"
CORPUS_IR = BENCH_ROOT.parent / "eval" / "corpus" / "handwritten-sketch" / "ir"


def _golden(stem: str) -> dict:
    return json.loads((CORPUS_IR / f"{stem}.json").read_text(encoding="utf-8"))


def test_registry_has_the_four_metrics() -> None:
    assert {"eud_facets", "geometry_prf", "pipeline_outcome", "geometry_honesty"} <= set(available_metrics())
    cfg = load_config(str(CONFIG))
    built = build_metrics(cfg)
    assert set(built) == {"eud_facets", "geometry_prf", "pipeline_outcome", "geometry_honesty"}


def test_eud_facets_oracle_and_wrong() -> None:
    m = EudFacetsMetric(tol=0.02)
    g = _golden("rect_two_holes")
    r = m.score(g, g)                                   # oracle
    assert r.scores["facet_accuracy"] == 1.0
    wrong = copy.deepcopy(g)
    wrong["entities"][0]["width"] = 999                 # break a dimension
    r2 = m.score(g, wrong)
    assert r2.scores["facet_accuracy"] < 1.0
    agg = m.aggregate([r.contribution, r2.contribution])
    assert 0.0 < agg["overall_facet_accuracy"] < 1.0 and "dims" in agg["per_facet"]


def test_geometry_prf_oracle_and_wrong() -> None:
    m = GeometryPrfMetric(tol=0.02)
    g = _golden("rect_two_holes")
    assert m.score(g, g).scores["macro_f1"] == 1.0
    wrong = copy.deepcopy(g)
    wrong["features"] = wrong["features"][:1]           # drop a hole
    r = m.score(g, wrong)
    assert r.scores["holes_f1"] < 1.0
    agg = m.aggregate([m.score(g, g).contribution, r.contribution])
    assert agg["per_feature"]["holes"]["fn"] == 1       # one missed hole pooled


def test_pipeline_outcome_offline_and_job() -> None:
    m = PipelineOutcomeMetric(tol=0.02)
    g = _golden("rect_two_holes")
    assert m.score(g, g).scores["outcome"] == "geometry_ok"
    wrong = copy.deepcopy(g)
    wrong["features"] = wrong["features"][:1]
    assert m.score(g, wrong).scores["outcome"] == "geometry_wrong"
    # full-mode: a ready job with wrong geometry → wrong_cad
    job = {"status": "ready", "quote_ready": True}
    assert m.score(g, wrong, {"job": job}).scores["outcome"] == "wrong_cad"
    assert m.score(g, g, {"job": job}).scores["outcome"] == "ready"


def test_geometry_honesty_detects_false_ready() -> None:
    m = GeometryHonestyMetric(tol=0.02)
    # not applicable without a job
    assert not m.applicable("expected_geometry", {})
    assert m.score({}, {}, {}) is None
    expected = {"expected_family": "plate", "expected_geometry": {"hole_count": 2}}
    clean = {"status": "ready", "quote_ready": True, "readiness": "quote_ready",
             "step_available": True, "dxf_available": True,
             "verify_report": {"part_family": "plate", "score": 0.9},
             "ir": {"metadata": {}, "features": [{"kind": "hole"}, {"kind": "hole"}]}}
    r = m.score(expected, {}, {"job": clean})
    assert r.scores["pass"] == 1.0 and r.scores["false_ready"] == 0.0
    # a "ready" job with a wrong hole count + missing STEP → FALSE-READY (release blocker)
    bad = copy.deepcopy(clean)
    bad["step_available"] = False
    bad["ir"]["features"] = [{"kind": "hole"}]
    rb = m.score(expected, {}, {"job": bad})
    assert rb.scores["false_ready"] == 1.0 and rb.scores["pass"] == 0.0
    agg = m.aggregate([r.contribution, rb.contribution])
    assert agg["false_ready"] == 1 and agg["n"] == 2


def test_run_scores_metrics_into_metrics_json() -> None:
    tmp = Path(tempfile.mkdtemp())
    pred_dir = tmp / "preds"
    pred_dir.mkdir()
    for g in sorted(CORPUS_IR.glob("*.json")):          # oracle: pred == golden
        (pred_dir / f"{g.stem}.sketchir.json").write_text(g.read_text(encoding="utf-8"), encoding="utf-8")
    ov = tmp / "ov.yaml"
    ov.write_text(f'paths:\n  experiments_dir: "{(tmp / "exp").as_posix()}"\n', encoding="utf-8")
    cfg = load_config(str(CONFIG), str(ov))
    outcome = run_benchmark(cfg, mode="offline_pred", pred_dir=str(pred_dir), name="metrics")
    assert outcome.ok and outcome.summary["headline"]["pass"] == 14
    mx = outcome.summary["metrics"]
    assert mx["eud_facets"]["overall_facet_accuracy"] == 1.0    # oracle
    assert mx["geometry_prf"]["macro_f1"] == 1.0
    assert mx["pipeline_outcome"]["geometry_ok_rate"] == 1.0
    assert "geometry_honesty" not in mx                          # no job → self-omitted
    # per-sample scores landed in the JSONL rows
    from shinrai_bench.logging_setup import read_jsonl
    rows = read_jsonl(outcome.experiment.samples_jsonl)
    row = next(r for r in rows if r["sample_id"] == "rect_two_holes")
    assert row["metrics"]["eud_facets"]["facet_accuracy"] == 1.0
    assert row["metrics"]["geometry_prf"]["macro_f1"] == 1.0
    shutil.rmtree(tmp, ignore_errors=True)


def _main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} metric tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
