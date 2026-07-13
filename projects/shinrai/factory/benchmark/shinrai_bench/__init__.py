"""SHINRAI Benchmark Suite v2 — production-grade evaluation for SHINRAI Factory.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A modular, dataset-agnostic, reproducible framework that evaluates the Factory
pipeline (Drawing → OCR → Pipeline A → VLM → EUD → SketchIR → Verify → CAD) and,
above all, keeps infrastructure failures separate from model failures.

See docs/ARCHITECTURE.md for the design; this package's public surface is grown
phase by phase (see the plan in that doc). Phase 1 ships the core contracts:
the status taxonomy, the structured records, and the config loader.
"""
from __future__ import annotations

from .config import Config, ConfigError, load_config
from .datasets import (
    Dataset,
    DatasetUnavailable,
    GoldenAdapter,
    Sample,
    get_dataset,
    load_enabled,
)
from .experiment import Experiment, create_experiment
from .logging_setup import JsonlSink, read_jsonl, setup_logging
from .metrics import Metric, MetricResult, available_metrics, build_metrics
from .preflight import CheckResult, PreflightReport, run_preflight
from .records import SampleResult, StageResult
from .reporting import Recommendation, Report, build_report, report_from_experiment
from .runner import RunOutcome, run_benchmark, run_sample
from .summary import summarize
from .status import (
    FailureAttribution,
    SampleStatus,
    attribution_of,
    counts_toward_model_accuracy,
    is_scored,
)

__version__ = "2.0.0-alpha"

__all__ = [
    # config
    "Config",
    "ConfigError",
    "load_config",
    # records + status
    "SampleResult",
    "StageResult",
    "SampleStatus",
    "FailureAttribution",
    "attribution_of",
    "counts_toward_model_accuracy",
    "is_scored",
    # observability + safety rails (Phase 2)
    "run_preflight",
    "PreflightReport",
    "CheckResult",
    "create_experiment",
    "Experiment",
    "setup_logging",
    "JsonlSink",
    "read_jsonl",
    # dataset abstraction (Phase 3)
    "Dataset",
    "Sample",
    "GoldenAdapter",
    "DatasetUnavailable",
    "get_dataset",
    "load_enabled",
    # runner (Phase 4)
    "run_benchmark",
    "run_sample",
    "RunOutcome",
    "summarize",
    # metrics (Phase 5)
    "Metric",
    "MetricResult",
    "build_metrics",
    "available_metrics",
    # reporting + gate (Phase 6)
    "Report",
    "Recommendation",
    "build_report",
    "report_from_experiment",
    "__version__",
]
