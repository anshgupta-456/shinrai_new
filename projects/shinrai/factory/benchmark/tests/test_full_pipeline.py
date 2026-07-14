"""Phase-7 tests — full mode via captured-job replay + the TRUST gate.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

No WS needed: the Factory API's output (a job dict) is replayed from disk, so the
whole full-mode path — job → geometry_honesty (false-ready) → pipeline_outcome → gate —
is exercised on a laptop. The live API path is WS-gated (unit-covered by the offline
branch + error mapping). Hermetic.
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
from shinrai_bench.logging_setup import read_jsonl  # noqa: E402
from shinrai_bench.pipeline.base import InfraError, SkipSample, StageContext, StageTimeout  # noqa: E402
from shinrai_bench.pipeline.stages.factory import FactoryStage  # noqa: E402
from shinrai_bench.runner import build_pipeline, run_benchmark  # noqa: E402
from shinrai_bench.status import SampleStatus  # noqa: E402

CONFIG = BENCH_ROOT / "config" / "default.yaml"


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


def _ctx(cfg, sample_id="a", *, mode="full") -> StageContext:
    return StageContext(sample=Sample(sample_id, "ai_test_pdf"), cfg=cfg,
                        output_dir=Path("."), mode=mode)


def test_build_pipeline_full_is_factory_only() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        ov = tmp / "ov.yaml"
        ov.write_text("pipeline:\n  mode: full\n", encoding="utf-8")
        cfg = load_config(str(CONFIG), str(ov))
        assert [s.name for s in build_pipeline(cfg)] == ["factory"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_factory_stage_offline_job_states() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        jd = tmp / "jobs"
        jd.mkdir()
        cfg = load_config(str(CONFIG))
        cfg.raw.setdefault("pipeline", {}).setdefault("full", {})["job_dir"] = jd.as_posix()
        stage = FactoryStage()

        # missing job → SkipSample
        try:
            stage.run(_ctx(cfg, "missing"))
            raise AssertionError("expected SkipSample")
        except SkipSample:
            pass

        # non-terminal job → TIMEOUT
        (jd / "proc.job.json").write_text(json.dumps({"id": "proc", "status": "processing"}), encoding="utf-8")
        try:
            stage.run(_ctx(cfg, "proc"))
            raise AssertionError("expected StageTimeout")
        except StageTimeout:
            pass

        # corrupt capture → INFRA_ERROR (benchmark-data fault, not a model verdict)
        (jd / "bad.job.json").write_text("{not json", encoding="utf-8")
        try:
            stage.run(_ctx(cfg, "bad"))
            raise AssertionError("expected InfraError")
        except InfraError:
            pass

        # clean terminal job → PASS + artifacts populated
        (jd / "a.job.json").write_text(json.dumps(_job("a", holes=2, step_ok=True)), encoding="utf-8")
        ctx = _ctx(cfg, "a")
        sr = stage.run(ctx)
        assert sr.status == SampleStatus.PASS
        assert ctx.artifacts["job"]["status"] == "ready"
        assert ctx.artifacts["prediction"]["features"][0]["kind"] == "hole"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_full_run_detects_false_ready_and_blocks_gate() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        root = tmp / "ds"
        root.mkdir()
        (root / "a.pdf").write_bytes(b"%PDF-1.4")
        (root / "b.pdf").write_bytes(b"%PDF-1.4")
        manifest = {"samples": [
            {"id": "a", "tier": "standard", "path": "a.pdf", "filename": "a.pdf", "pages": 1, "bytes": 8,
             "expected_family": "plate", "expected_geometry": {"hole_count": 2}},
            {"id": "b", "tier": "standard", "path": "b.pdf", "filename": "b.pdf", "pages": 1, "bytes": 8,
             "expected_family": "plate", "expected_geometry": {"hole_count": 2}},
        ]}
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        jd = tmp / "jobs"
        jd.mkdir()
        (jd / "a.job.json").write_text(json.dumps(_job("a", holes=2, step_ok=True)), encoding="utf-8")   # correct
        (jd / "b.job.json").write_text(json.dumps(_job("b", holes=1, step_ok=False)), encoding="utf-8")  # FALSE-READY

        ov = tmp / "ov.yaml"
        ov.write_text(
            "paths:\n  experiments_dir: \"" + (tmp / "exp").as_posix() + "\"\n"
            "datasets:\n  enabled: [\"ai_test_pdf\"]\n  registry:\n    ai_test_pdf:\n      root: \""
            + root.as_posix() + "\"\n", encoding="utf-8")
        cfg = load_config(str(CONFIG), str(ov))

        outcome = run_benchmark(cfg, mode="full", job_dir=str(jd), name="fulltest")
        assert outcome.ok
        h = outcome.summary["headline"]
        assert h["total"] == 2 and h["pass"] == 2            # both jobs terminal → reliability PASS

        mx = outcome.summary["metrics"]
        assert "geometry_honesty" in mx and mx["geometry_honesty"]["false_ready"] == 1
        assert "pipeline_outcome" in mx
        assert "eud_facets" not in mx                        # expected_geometry golden → not applicable
        # the TRUST gate blocks the release
        assert outcome.gate_ok is False
        assert any(r.key == "false_ready" and r.level == "block" for r in outcome.recommendations)

        rows = {r["sample_id"]: r for r in read_jsonl(outcome.experiment.samples_jsonl)}
        assert rows["b"]["metrics"]["geometry_honesty"]["false_ready"] == 1.0
        assert rows["a"]["metrics"]["geometry_honesty"]["false_ready"] == 0.0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_unlabeled_manifest_still_scores_honesty() -> None:
    # The REAL customer manifest (build_ai_test_manifest.py) has NO expected_geometry,
    # so samples are unlabeled (golden=None). geometry_honesty + pipeline_outcome read
    # the JOB, so they MUST still run — else the release gate goes vacuous on real data.
    tmp = Path(tempfile.mkdtemp())
    try:
        root = tmp / "ds"
        root.mkdir()
        (root / "u1.pdf").write_bytes(b"%PDF-1.4")
        manifest = {"samples": [                     # note: no expected_family/expected_geometry
            {"id": "u1", "tier": "standard", "path": "u1.pdf", "filename": "u1.pdf", "pages": 1, "bytes": 8},
        ]}
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        jd = tmp / "jobs"
        jd.mkdir()
        # a "ready" job that is missing its STEP file → false-ready by self-consistency
        (jd / "u1.job.json").write_text(json.dumps(_job("u1", holes=2, step_ok=False)), encoding="utf-8")
        ov = tmp / "ov.yaml"
        ov.write_text(
            "paths:\n  experiments_dir: \"" + (tmp / "exp").as_posix() + "\"\n"
            "datasets:\n  enabled: [\"ai_test_pdf\"]\n  registry:\n    ai_test_pdf:\n      root: \""
            + root.as_posix() + "\"\n", encoding="utf-8")
        cfg = load_config(str(CONFIG), str(ov))
        outcome = run_benchmark(cfg, mode="full", job_dir=str(jd), name="unlabeled")
        assert outcome.ok
        mx = outcome.summary["metrics"]
        assert mx["geometry_honesty"]["false_ready"] == 1            # ran despite golden=None
        assert "quote_ready_rate" in outcome.summary["per_tier"]["standard"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} full-pipeline tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
