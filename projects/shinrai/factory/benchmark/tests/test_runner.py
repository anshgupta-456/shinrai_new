"""Phase-4 tests — the runner, offline_pred mode, status mapping, retries, summary.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Fully offline: builds a predictions dir from the real goldens (oracle → PASS) and
injects a broken + a missing one, then runs the whole pipeline over the real
14-sample corpus and asserts every status routes to the right bucket. Hermetic.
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
from shinrai_bench.pipeline.base import InfraError, ModelError, Stage, StageContext  # noqa: E402
from shinrai_bench.pipeline.prediction import extract_json, validate_sketchir_envelope  # noqa: E402
from shinrai_bench.records import StageResult  # noqa: E402
from shinrai_bench.runner import _run_stage_with_retry, build_pipeline, run_benchmark  # noqa: E402
from shinrai_bench.status import SampleStatus  # noqa: E402

CONFIG = BENCH_ROOT / "config" / "default.yaml"
CORPUS_IR = BENCH_ROOT.parent / "eval" / "corpus" / "handwritten-sketch" / "ir"


# ── prediction parsing / validation ─────────────────────────────────────────
def test_extract_json_handles_fences_and_prose() -> None:
    assert extract_json('```json\n{"entities": []}\n```') == {"entities": []}
    assert extract_json('Sure!\n{"entities": [{"kind": "rect"}]} done')["entities"][0]["kind"] == "rect"
    # a "}" inside a string value + trailing prose (naive brace-counting would break)
    assert extract_json('{"note": "has } brace", "entities": []} trailing') == \
        {"note": "has } brace", "entities": []}
    for bad in ("", "no json here", "```json\n{oops```"):
        try:
            extract_json(bad)
            raise AssertionError(f"expected ValueError for {bad!r}")
        except ValueError:
            pass


def test_validate_envelope() -> None:
    validate_sketchir_envelope({"entities": [{"kind": "rect"}]})   # ok
    validate_sketchir_envelope({"ops": [{"kind": "extrude"}]})     # ops-only ok
    for bad in ("a string", ["a", "list"], {"units": "mm"}, {"entities": [{"no": "kind"}]}):
        try:
            validate_sketchir_envelope(bad)
            raise AssertionError(f"expected ValueError for {bad!r}")
        except ValueError:
            pass


# ── retry policy: infra retries, model does not ──────────────────────────────
class _FlakyStage(Stage):
    name = "flaky"

    def __init__(self, fail_times: int, exc):
        self._left = fail_times
        self._exc = exc

    def run(self, ctx):
        if self._left > 0:
            self._left -= 1
            raise self._exc
        return self.ok()


def _ctx() -> StageContext:
    cfg = load_config(str(CONFIG))
    return StageContext(sample=Sample("x", "d"), cfg=cfg, output_dir=Path("."), mode="offline_pred")


def test_infra_error_is_retried_model_error_is_not() -> None:
    # infra: fails twice, succeeds on the 3rd attempt
    sr = _run_stage_with_retry(_FlakyStage(2, InfraError("boom")), _ctx(),
                               retry_on={"INFRA_ERROR"}, max_attempts=3, backoff=0, logger=None)
    assert sr.status == SampleStatus.PASS and sr.retries == 2
    # model: never retried even though attempts remain
    sr2 = _run_stage_with_retry(_FlakyStage(5, ModelError("bad")), _ctx(),
                                retry_on={"INFRA_ERROR"}, max_attempts=3, backoff=0, logger=None)
    assert sr2.status == SampleStatus.MODEL_ERROR and sr2.retries == 0


def test_unexpected_exception_becomes_infra_not_model() -> None:
    class _Boom(Stage):
        name = "boom"
        def run(self, ctx):
            raise RuntimeError("kaboom")
    sr = _run_stage_with_retry(_Boom(), _ctx(), retry_on=set(), max_attempts=1, backoff=0, logger=None)
    assert sr.status == SampleStatus.INFRA_ERROR and "kaboom" in (sr.error or "")


def test_build_pipeline_default() -> None:
    cfg = load_config(str(CONFIG))
    stages = [s.name for s in build_pipeline(cfg)]
    assert stages == ["ocr", "vision_eud"]   # sketchir/verify/cad not implemented yet → skipped


# ── the deliverable: an offline_pred run over the real corpus ────────────────
def test_offline_pred_run_produces_experiment_dir() -> None:
    tmp = Path(tempfile.mkdtemp())
    pred_dir = tmp / "preds"
    pred_dir.mkdir()
    goldens = sorted(CORPUS_IR.glob("*.json"))
    assert len(goldens) == 14
    broken_id = goldens[0].stem        # → JSON_ERROR
    missing_id = goldens[1].stem       # → SKIPPED (no pred file written)
    for g in goldens:
        if g.stem == missing_id:
            continue
        if g.stem == broken_id:
            (pred_dir / f"{g.stem}.sketchir.json").write_text("{not valid json", encoding="utf-8")
        else:
            (pred_dir / f"{g.stem}.sketchir.json").write_text(g.read_text(encoding="utf-8"), encoding="utf-8")

    ov = tmp / "ov.yaml"
    ov.write_text(f'paths:\n  experiments_dir: "{(tmp / "experiments").as_posix()}"\n', encoding="utf-8")
    cfg = load_config(str(CONFIG), str(ov))
    outcome = run_benchmark(cfg, mode="offline_pred", pred_dir=str(pred_dir), name="unit")

    assert outcome.ok
    h = outcome.summary["headline"]
    assert h["total"] == 14
    assert h["pass"] == 12                     # 14 − 1 broken − 1 missing
    assert h["model_failures"] == 1            # the broken JSON
    assert h["skipped"] == 1                   # the missing pred
    assert h["infra_failures"] == 0 and h["timeout"] == 0
    assert h["model_success_rate"] == round(12 / 13, 4)    # SKIPPED excluded from the denom

    exp = outcome.experiment
    assert exp.samples_jsonl.is_file() and exp.manifest_path.is_file()
    assert (exp.run_dir / "config.snapshot.yaml").is_file()
    assert (exp.run_dir / "metrics.json").is_file()
    rows = read_jsonl(exp.samples_jsonl)
    assert len(rows) == 14
    by_id = {r["sample_id"]: r for r in rows}
    assert by_id[broken_id]["status"] == "JSON_ERROR" and by_id[broken_id]["attribution"] == "model"
    assert by_id[broken_id]["terminal_stage"] == "vision_eud"
    assert by_id[missing_id]["status"] == "SKIPPED" and by_id[missing_id]["attribution"] == "inconclusive"
    # a PASS sample: the offline_pred pipeline is vision_eud ONLY (mode-aware build),
    # so there is no spurious ocr record; prediction persisted.
    ok_row = next(r for r in rows if r["status"] == "PASS")
    stages = {s["stage"]: s["status"] for s in ok_row["stages"]}
    assert stages == {"vision_eud": "PASS"}
    assert ok_row["output_path"] and (exp.run_dir / ok_row["output_path"]).is_file()
    # manifest captured provenance
    man = json.loads(exp.manifest_path.read_text(encoding="utf-8"))
    assert man["selection"]["pipeline_mode"] == "offline_pred" and man["finished_at"]

    shutil.rmtree(tmp, ignore_errors=True)


def _main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} runner tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
