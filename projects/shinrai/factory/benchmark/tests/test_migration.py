"""Phase-8 tests — the release gate parity bits (tier floors · coverage · capture).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Covers the v2 pieces that make it a drop-in for the v1 ws-factory-pixelrag-tier-eval
gate: per-tier quote-ready rate, the tier-floor + coverage gate checks, the capture
bridge, and the factory-release config. Hermetic + offline.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parents[1]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))

from shinrai_bench.config import load_config  # noqa: E402
from shinrai_bench.datasets.base import Sample  # noqa: E402
from shinrai_bench.pipeline.base import StageContext  # noqa: E402
from shinrai_bench.pipeline.stages.factory import FactoryStage  # noqa: E402
from shinrai_bench.reporting.report import evaluate_gate  # noqa: E402
from shinrai_bench.runner import run_benchmark  # noqa: E402

CONFIG = BENCH_ROOT / "config" / "default.yaml"
WS = BENCH_ROOT / "config" / "ws.yaml"
RELEASE = BENCH_ROOT / "config" / "factory-release.yaml"


def _job(job_id: str, *, holes: int, step_ok: bool, status: str = "ready") -> dict:
    return {
        "id": job_id, "status": status, "quote_ready": status == "ready",
        "readiness": "quote_ready" if status == "ready" else "draft",
        "step_available": step_ok, "dxf_available": True,
        "verify_report": {"part_family": "plate", "score": 0.92},
        "ir": {"units": "mm", "entities": [{"kind": "rect", "width": 100, "height": 50}],
               "features": [{"kind": "hole", "center": [25, 25], "diameter": 6}] * holes,
               "ops": [{"kind": "extrude", "height": 8}], "metadata": {}},
        "geometry_metrics": {},
    }


def test_factory_release_config_loads() -> None:
    cfg = load_config(str(CONFIG), str(RELEASE))
    floors = cfg.get("evaluation.thresholds.tier_ready_floors")
    assert floors == {"easy": 0.80, "standard": 0.60, "complex": 0.40}
    assert set(cfg.get("evaluation.gate.block_on")) >= {"false_ready", "tier_ready", "coverage"}
    assert cfg.get("evaluation.gate.require_total") == 69


def test_tier_and_coverage_gate_block() -> None:
    cfg = load_config(str(CONFIG), str(RELEASE))
    summary = {
        "headline": {"total": 2, "pass": 2, "model_failures": 0, "infra_failures": 0,
                     "timeout": 0, "skipped": 0, "model_success_rate": 1.0,
                     "infra_error_rate": 0.0, "timeout_rate": 0.0, "valid_json_rate": 1.0},
        "per_tier": {"standard": {"total": 2, "pass": 2, "quote_ready_rate": 0.50}},  # < 0.60 floor
        "metrics": {},
    }
    recs = {r.key: r for r in evaluate_gate(summary, cfg)}
    assert recs["tier_ready"].level == "block"        # 50% < 60% standard floor
    assert recs["coverage"].level == "block"          # 2 != 69
    # without the release policy, neither is even flagged
    base = load_config(str(CONFIG))
    keys = {r.key for r in evaluate_gate(summary, base)}
    assert "tier_ready" not in keys and "coverage" not in keys


def test_capture_writes_job() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        cap = tmp / "captures"
        cfg = load_config(str(CONFIG))
        cfg.raw.setdefault("pipeline", {}).setdefault("full", {})["capture_dir"] = cap.as_posix()
        ctx = StageContext(sample=Sample("job42", "ai_test_pdf"), cfg=cfg,
                           output_dir=tmp, mode="full")
        FactoryStage()._maybe_capture(ctx, _job("job42", holes=2, step_ok=True))
        saved = cap / "job42.job.json"
        assert saved.is_file()
        assert json.loads(saved.read_text(encoding="utf-8"))["id"] == "job42"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_full_run_computes_per_tier_quote_ready() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        root = tmp / "ds"
        root.mkdir()
        # two samples in the SAME tier: one ready, one needs_clarify → quote_ready 0.5
        manifest = {"samples": [
            {"id": "ok", "tier": "standard", "path": "ok.pdf", "filename": "ok.pdf", "pages": 1, "bytes": 8,
             "expected_family": "plate", "expected_geometry": {"hole_count": 2}},
            {"id": "clar", "tier": "standard", "path": "clar.pdf", "filename": "clar.pdf", "pages": 1, "bytes": 8,
             "expected_family": "plate", "expected_geometry": {"hole_count": 2}},
        ]}
        for s in ("ok", "clar"):
            (root / f"{s}.pdf").write_bytes(b"%PDF-1.4")
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        jd = tmp / "jobs"
        jd.mkdir()
        (jd / "ok.job.json").write_text(json.dumps(_job("ok", holes=2, step_ok=True)), encoding="utf-8")
        (jd / "clar.job.json").write_text(
            json.dumps(_job("clar", holes=2, step_ok=True, status="needs_clarify")), encoding="utf-8")

        ov = tmp / "ov.yaml"
        ov.write_text(
            "paths:\n  experiments_dir: \"" + (tmp / "exp").as_posix() + "\"\n"
            "datasets:\n  enabled: [\"ai_test_pdf\"]\n  registry:\n    ai_test_pdf:\n      root: \""
            + root.as_posix() + "\"\n", encoding="utf-8")
        cfg = load_config(str(CONFIG), str(ov))
        outcome = run_benchmark(cfg, mode="full", job_dir=str(jd), name="tiertest")
        assert outcome.ok and outcome.summary["headline"]["pass"] == 2
        assert outcome.summary["per_tier"]["standard"]["quote_ready_rate"] == 0.5
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} migration tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
