"""Phase-1 contract tests — offline-safe (no network, no GPU, no datasets required).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Runs under pytest (``uv run pytest``) or standalone (``python tests/test_contracts.py``)
so CI needs nothing beyond PyYAML. These lock the guarantees the whole suite rests on.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parents[1]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))

from shinrai_bench import ConfigError, __version__, load_config  # noqa: E402
from shinrai_bench.records import SampleResult, StageResult  # noqa: E402
from shinrai_bench.status import (  # noqa: E402
    DESCRIPTIONS,
    INCONCLUSIVE,
    INFRA_FAILURES,
    MODEL_FAILURES,
    SCORED,
    SampleStatus,
    attribution_of,
    counts_toward_model_accuracy,
)

CONFIG = BENCH_ROOT / "config" / "default.yaml"


def test_statuses_partition_into_attribution_groups() -> None:
    """The 4 semantic groups must exactly partition the 7 statuses (no gap, no overlap)."""
    groups = [SCORED, MODEL_FAILURES, INFRA_FAILURES, INCONCLUSIVE]
    union: set[SampleStatus] = set().union(*groups)
    assert union == set(SampleStatus)
    assert sum(len(g) for g in groups) == len(set(SampleStatus))  # disjoint
    for status in SampleStatus:
        assert status in DESCRIPTIONS
        assert attribution_of(status)  # total function


def test_infra_and_timeout_never_count_as_model_wrong() -> None:
    """W1/W3 fix: a timeout or infra outage must never depress model accuracy."""
    assert counts_toward_model_accuracy(SampleStatus.PASS)
    assert counts_toward_model_accuracy(SampleStatus.MODEL_ERROR)
    assert counts_toward_model_accuracy(SampleStatus.JSON_ERROR)
    assert not counts_toward_model_accuracy(SampleStatus.TIMEOUT)
    assert not counts_toward_model_accuracy(SampleStatus.OCR_ERROR)
    assert not counts_toward_model_accuracy(SampleStatus.INFRA_ERROR)
    assert not counts_toward_model_accuracy(SampleStatus.SKIPPED)


def test_json_error_is_model_attributed_but_distinct() -> None:
    """W2 fix: invalid JSON is a model failure, tracked apart from a wrong answer."""
    assert attribution_of(SampleStatus.JSON_ERROR).value == "model"
    assert SampleStatus.JSON_ERROR in MODEL_FAILURES
    assert SampleStatus.JSON_ERROR not in SCORED  # never enters the accuracy numerator


def test_sample_result_row_is_json_safe_and_complete() -> None:
    r = SampleResult(
        run_id="r1", dataset="handwritten_sketch", sample_id="rect_two_holes",
        model="gemma26b", status=SampleStatus.PASS, prompt_version="eud.v1", tier="standard",
    ).start_clock()
    r.add_stage(StageResult(stage="ocr", status=SampleStatus.PASS, latency_ms=420.0))
    r.add_stage(StageResult(stage="vision_eud", status=SampleStatus.PASS, latency_ms=5300.0,
                            detail={"confidence": 0.83}))
    r.metrics = {"facet_accuracy": 0.86}
    r.gpu = {"mem_used_mb": 39700}
    r.stop_clock()
    row = r.to_row()
    json.dumps(row)  # must not raise
    required = {"run_id", "dataset", "sample_id", "model", "prompt_version", "status",
                "attribution", "terminal_stage", "tier", "language", "metrics", "latency_ms",
                "gpu", "retries", "error", "output_path", "stages", "started_at", "finished_at"}
    assert required <= set(row)
    assert row["attribution"] == "ok"
    assert row["latency_ms"]["ocr"] == 420.0 and "total" in row["latency_ms"]
    assert row["stages"][1]["detail"]["confidence"] == 0.83


def test_config_loads_env_interpolates_and_resolves_paths() -> None:
    os.environ["FACTORY_GENIUS_URL"] = "http://ws.local:8003/v1"
    os.environ["FACTORY_AI_TEST_DATASET"] = "/mnt/e/ai/datasets/factory/ai-test-data"
    cfg = load_config(str(CONFIG))
    assert cfg.get("suite.version") == "2.0.0"
    assert __version__.startswith("2.")
    assert cfg.get("evaluation.tolerances.number_rel_tol") == 0.02
    # ${ENV} interpolation reaches nested values
    assert cfg.get("datasets.registry.ai_test_pdf.root") == "/mnt/e/ai/datasets/factory/ai-test-data"
    # repo-relative path → absolute, pointing at the real corpus
    root = cfg.path("datasets.registry.handwritten_sketch.root")
    assert root.is_absolute() and root.name == "handwritten-sketch"
    # require() is strict
    try:
        cfg.require("does.not.exist")
    except ConfigError:
        pass
    else:
        raise AssertionError("require() must raise on a missing key")


def test_config_deep_merge_override() -> None:
    """An override layer replaces scalars while preserving untouched sibling keys."""
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as fh:
        fh.write("run:\n  concurrency: 8\nevaluation:\n  tolerances:\n    number_rel_tol: 0.05\n")
        override = fh.name
    try:
        cfg = load_config(str(CONFIG), override)
        assert cfg.get("run.concurrency") == 8            # overridden
        assert cfg.get("run.seed") == 1234                 # sibling preserved
        assert cfg.get("evaluation.tolerances.number_rel_tol") == 0.05
        assert cfg.get("suite.version") == "2.0.0"         # untouched branch intact
        assert len(cfg.sources) == 2
    finally:
        os.unlink(override)


def _main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} contract tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
