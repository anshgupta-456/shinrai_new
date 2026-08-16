"""P4-M9 CPU eval suite — deterministic fixtures + regression/citation gates."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sil.eval.baselines import assert_no_regression, compare_to_baseline, load_baselines
from sil.eval.cli import main as sil_eval_main
from sil.eval.runner import run_citation_fail_counter, run_suite
from sil.response.citation_ladder import verify_citations


def test_cpu_suite_passes() -> None:
    report = run_suite("cpu")
    assert report.free_form_still_blocked is True
    assert report.regressions == ()
    failed = [r.case_id for r in report.results if not r.passed]
    assert failed == [], f"failed cases: {failed}"
    assert report.ok is True
    assert report.scores["intent_accuracy"] >= 1.0
    assert report.scores["citation_pass_rate"] >= 1.0
    assert report.scores["tool_mint_rate"] >= 1.0
    assert report.scores["free_form_blocked"] >= 1.0
    assert report.scores["citation_fail_detected"] >= 1.0


def test_citation_verify_fail_counter_path() -> None:
    result = run_citation_fail_counter()
    assert result.passed is True
    assert result.scores["citation_fail_detected"] == 1.0
    verdict = verify_citations(
        "Claim without cite",
        citation_map={},
        citation_sidecar={},
        citation_required=True,
    )
    assert verdict.ok is False
    assert verdict.uncited_when_required is True


def test_regression_gate_fails_on_baseline_drop() -> None:
    baselines = load_baselines()
    bad = {
        "intent_accuracy": 0.5,
        "recipe_compile_rate": 1.0,
        "citation_pass_rate": 1.0,
        "tool_mint_rate": 1.0,
        "overall_pass_rate": 0.5,
        "free_form_blocked": 1.0,
        "citation_fail_detected": 1.0,
    }
    _, regs = compare_to_baseline(bad, baselines, profile="cpu")
    assert any(r.startswith("intent_accuracy:") for r in regs)
    with pytest.raises(AssertionError, match="eval regression"):
        assert_no_regression(bad, baselines, profile="cpu")


def test_gpu_profile_documented_not_required() -> None:
    # Profile file exists and is loadable; CI does not require live Spark.
    from sil.eval.runner import load_profile

    prof = load_profile("gpu_spark")
    assert prof["requires_live_spark"] is True
    assert "chat" in prof["suites"]


def test_cli_cpu_exit_zero(capsys: pytest.CaptureFixture[str]) -> None:
    code = sil_eval_main(["run", "--profile", "cpu", "--json"])
    assert code == 0
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["ok"] is True
    assert payload["free_form_still_blocked"] is True


def test_baselines_file_checked_in() -> None:
    path = Path(__file__).resolve().parents[2] / "testdata" / "eval" / "baselines.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert "min_scores" in raw
    assert raw["min_scores"]["free_form_blocked"] == 1.0
