"""SIL eval public surface (P4-M9)."""

from __future__ import annotations

from sil.eval.baselines import assert_no_regression, compare_to_baseline, load_baselines
from sil.eval.metrics import aggregate_scores
from sil.eval.runner import load_cases, load_profile, run_suite
from sil.eval.types import CaseResult, EvalCase, EvalReport
from sil.response.citation_ladder import CitationVerdict, verify_citations

__all__ = [
    "CaseResult",
    "CitationVerdict",
    "EvalCase",
    "EvalReport",
    "aggregate_scores",
    "assert_no_regression",
    "compare_to_baseline",
    "load_baselines",
    "load_cases",
    "load_profile",
    "run_suite",
    "verify_citations",
]
