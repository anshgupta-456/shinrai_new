"""runner.py — the orchestrator (Phase 4).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Ties every layer together into a reproducible run:

  preflight (abort-on-fail) → experiment dir → for each enabled dataset, each sample:
    run the stage pipeline under per-stage budgets + infra-only retries, assign ONE
    terminal SampleStatus, stream a structured JSONL row, persist the prediction →
    aggregate the model/infra/inconclusive summary → metrics.json + finalized manifest.

This is where the status taxonomy earns its keep: a wedged endpoint becomes TIMEOUT,
an OCR outage OCR_ERROR, a garbled answer JSON_ERROR — each in its own bucket, none
masquerading as a wrong answer. Retries fire ONLY on infra-class statuses.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from .config import Config
from .datasets.base import Dataset, Sample
from .datasets.registry import load_enabled
from .experiment import Experiment, create_experiment
from .logging_setup import JsonlSink, setup_logging
from .metrics.base import Metric, aggregate_metrics, build_metrics
from .pipeline.base import Stage, StageContext, StageError
from .pipeline.stages import MODE_STAGES, STAGE_REGISTRY
from .records import SampleResult, StageResult
from .status import SampleStatus
from .summary import summarize


@dataclass
class RunOutcome:
    status: str                       # "ok" | "preflight_failed" | "no_datasets"
    experiment: Experiment | None = None
    summary: dict[str, Any] | None = None
    preflight: Any = None
    message: str = ""
    gate_ok: bool = True
    recommendations: list[Any] = field(default_factory=list)
    report_paths: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def _apply_cli_overrides(cfg: Config, *, mode: str | None, pred_dir: str | None,
                         model: str | None, limit: int | None,
                         datasets: list[str] | None, job_dir: str | None = None,
                         capture_dir: str | None = None) -> None:
    """Fold CLI flags into the effective config so the snapshot reflects the real run."""
    raw = cfg.raw
    if mode:
        raw.setdefault("pipeline", {})["mode"] = mode
    if pred_dir:
        raw.setdefault("pipeline", {}).setdefault("offline", {})["pred_dir"] = str(pred_dir)
    if job_dir:
        raw.setdefault("pipeline", {}).setdefault("full", {})["job_dir"] = str(job_dir)
    if capture_dir:
        raw.setdefault("pipeline", {}).setdefault("full", {})["capture_dir"] = str(capture_dir)
    if model:
        raw.setdefault("models", {})["default"] = model
    if limit is not None:
        raw.setdefault("evaluation", {}).setdefault("limits", {})["max_samples_per_dataset"] = limit
    if datasets:
        raw.setdefault("datasets", {})["enabled"] = datasets


def build_pipeline(cfg: Config) -> list[Stage]:
    """Instantiate the stages for the active mode (``MODE_STAGES``), skipping any
    not-yet-built stage — forward compatible."""
    mode = str(cfg.get("pipeline.mode") or "vision_eud")
    order = MODE_STAGES.get(mode) or cfg.get("pipeline.stages") or ["ocr", "vision_eud"]
    return [STAGE_REGISTRY[name]() for name in order if name in STAGE_REGISTRY]


def _run_stage_with_retry(stage: Stage, ctx: StageContext, *, retry_on: set[str],
                          max_attempts: int, backoff: float, logger: Any) -> StageResult:
    """Execute one stage, retrying ONLY infra-class statuses. Any unexpected
    exception is INFRA_ERROR (never a model verdict)."""
    attempt = 0
    while True:
        attempt += 1
        t0 = time.monotonic()
        try:
            sr = stage.run(ctx)
        except StageError as exc:
            sr = StageResult(stage=stage.name, status=exc.status, error=str(exc), detail=exc.detail)
        except Exception as exc:  # noqa: BLE001 — defensive: bug ≠ model failure
            sr = StageResult(stage=stage.name, status=SampleStatus.INFRA_ERROR,
                             error=f"unexpected {type(exc).__name__}: {exc}")
        sr.latency_ms = round((time.monotonic() - t0) * 1000, 2)
        sr.retries = attempt - 1
        if sr.status.value in retry_on and attempt < max_attempts:
            wait = backoff * (2 ** (attempt - 1))
            if logger:
                logger.warning("stage %s → %s (attempt %d/%d); retrying in %.1fs",
                               stage.name, sr.status.value, attempt, max_attempts, wait)
            time.sleep(min(wait, 30))
            continue
        return sr


def _score_metrics(res: SampleResult, sample: Sample, dataset: Dataset, prediction: dict,
                   metrics: dict[str, Metric], *, context: dict[str, Any], logger: Any) -> None:
    """Score a PASS sample with every applicable metric. A metric bug is logged +
    skipped — it must never turn a PASS into a failure."""
    applicable = set(dataset.eval_adapter().applicable_metrics()) & set(metrics)
    gk = dataset.golden_kind
    for name in sorted(applicable):
        metric = metrics[name]
        if not metric.applicable(gk, context):
            continue
        try:
            mr = metric.score(sample.golden or {}, prediction, context)
        except Exception as exc:  # noqa: BLE001 — enrichment must not fail the sample
            if logger:
                logger.warning("metric %s failed on %s: %s", name, sample.sample_id, exc)
            continue
        if mr is None:
            continue
        res.metrics[name] = mr.scores
        res.metric_contributions[name] = mr.contribution


def run_sample(sample: Sample, dataset: Dataset, cfg: Config, exp: Experiment,
               stages: list[Stage], *, mode: str, logger: Any,
               metrics: dict[str, Metric] | None = None) -> SampleResult:
    prompt_version = str((cfg.get(f"models.registry.{exp.model}") or {}).get("prompt_version", "unknown"))
    res = SampleResult(run_id=exp.run_id, dataset=dataset.name, sample_id=sample.sample_id,
                       model=exp.model, status=SampleStatus.PASS, prompt_version=prompt_version,
                       tier=sample.tier, language=sample.language).start_clock()
    out_dir = exp.sample_output_dir(sample.sample_id)
    ctx = StageContext(sample=sample, cfg=cfg, output_dir=out_dir, mode=mode, logger=logger)

    retry_on = set(cfg.get("run.retries.retry_on") or [])
    max_attempts = int(cfg.get("run.retries.max_attempts", 1))
    backoff = float(cfg.get("run.retries.backoff_s", 2))
    sample_total = cfg.get("run.budgets_s.sample_total")
    t0 = time.monotonic()

    terminal: SampleStatus | None = None
    terminal_stage: str | None = None
    for stage in stages:
        if not stage.applies(ctx):
            res.add_stage(StageResult(stage=stage.name, status=SampleStatus.SKIPPED,
                                      detail={"reason": f"n/a in mode={mode}"}))
            continue
        if sample_total and (time.monotonic() - t0) > float(sample_total):
            res.add_stage(StageResult(stage=stage.name, status=SampleStatus.TIMEOUT,
                                      error=f"sample budget {sample_total}s exceeded"))
            terminal, terminal_stage = SampleStatus.TIMEOUT, stage.name
            break
        sr = _run_stage_with_retry(stage, ctx, retry_on=retry_on, max_attempts=max_attempts,
                                   backoff=backoff, logger=logger)
        res.add_stage(sr)
        # Anything a stage RUN yields other than PASS is terminal for the sample —
        # including a SKIPPED raised via SkipSample (a stage that is *not applicable*
        # is handled by the applies()==False branch above and never reaches here).
        if sr.status != SampleStatus.PASS:
            terminal, terminal_stage, res.error = sr.status, stage.name, sr.error
            break

    res.status = terminal or SampleStatus.PASS
    res.terminal_stage = terminal_stage

    pred = ctx.artifacts.get("prediction")
    if pred is not None:
        pred_path = out_dir / "prediction.json"
        pred_path.write_text(json.dumps(pred, ensure_ascii=False, indent=2), encoding="utf-8")
        res.output_path = str(pred_path.relative_to(exp.run_dir))
    # Score a PASS sample when there is something to score: a prediction (offline/
    # vision) OR a full-pipeline job. Do NOT require a labeled golden — the real
    # customer manifest is unlabeled, yet geometry_honesty / pipeline_outcome read the
    # JOB (missing-STEP, not-quote-ready, verify score, ready/clarify bucket) and MUST
    # still run there, or the release gate goes vacuous on exactly the data it guards.
    # Metrics that need a golden (eud_facets/geometry_prf) self-skip on an empty one
    # and are only ever in a labeled dataset's applicable list anyway.
    if res.status == SampleStatus.PASS and metrics:
        job = ctx.artifacts.get("job")
        if pred is not None or job is not None:
            context = {"job": job} if job is not None else {}
            _score_metrics(res, sample, dataset, pred or {}, metrics, context=context, logger=logger)
    res.stop_clock()
    return res


def run_benchmark(cfg: Config, *, mode: str | None = None, pred_dir: str | None = None,
                  model: str | None = None, name: str = "run", limit: int | None = None,
                  datasets: list[str] | None = None, job_dir: str | None = None,
                  capture_dir: str | None = None, do_preflight: bool = True) -> RunOutcome:
    _apply_cli_overrides(cfg, mode=mode, pred_dir=pred_dir, model=model, limit=limit,
                         datasets=datasets, job_dir=job_dir, capture_dir=capture_dir)
    mode = str(cfg.get("pipeline.mode"))
    model = str(cfg.get("models.default"))
    logger = setup_logging("shinrai_bench.run", level=str(cfg.get("logging.level", "INFO")),
                           console=bool(cfg.get("logging.console", True)))

    # ── preflight (offline_pred needs no endpoints → local checks only) ──────
    if do_preflight and cfg.get("preflight.enabled", True):
        from .preflight import run_preflight
        # offline lanes need no endpoints: offline_pred, and full-mode job replay
        offline = mode == "offline_pred" or (
            mode == "full" and bool(str(cfg.get("pipeline.full.job_dir") or "").strip()))
        report = run_preflight(cfg, model_key=model, network=not offline)
        logger.info("preflight: %s", "PASS" if report.ok else "FAIL")
        if not report.ok and cfg.get("preflight.abort_on_fail", True):
            for c in report.blocking:
                logger.error("  blocking: %s -- %s", c.name, c.message)
            return RunOutcome("preflight_failed", preflight=report,
                              message="preflight failed; aborting before the run")

    enabled = load_enabled(cfg)
    if not enabled.available:
        return RunOutcome("no_datasets", message="no enabled datasets are available")
    for key, reason in enabled.unavailable:
        logger.warning("dataset %s unavailable: %s", key, reason)

    exp = create_experiment(cfg, name=name, model=model,
                            datasets=[d.name for d in enabled.available], pipeline_mode=mode)
    logger.info("experiment %s -> %s (mode=%s model=%s)", exp.run_id, exp.run_dir, mode, model)
    # re-snapshot config now that CLI overrides are folded in
    exp.manifest["selection"]["pipeline_mode"] = mode

    stages = build_pipeline(cfg)
    logger.info("pipeline: %s", " -> ".join(s.name for s in stages) or "(none)")
    metrics = build_metrics(cfg)
    logger.info("metrics: %s", list(metrics) or "(none)")
    contributions: dict[str, list[Any]] = {name: [] for name in metrics}

    results: list[SampleResult] = []
    with JsonlSink(exp.samples_jsonl) as sink:
        for ds in enabled.available:
            for sample in ds:
                res = run_sample(sample, ds, cfg, exp, stages, mode=mode, logger=logger, metrics=metrics)
                for name, contrib in res.metric_contributions.items():
                    contributions.setdefault(name, []).append(contrib)
                sink.write(res)
                results.append(res)
                logger.info("  %-24s %-12s %s", f"{ds.name}/{sample.sample_id}",
                            res.status.value, res.terminal_stage or "")

    summary = summarize(results)
    summary["metrics"] = aggregate_metrics(metrics, contributions)
    exp.write_metrics(summary)

    # report + QA gate (the report is a pure function of the run dir → regenerable)
    from .reporting.report import build_report, write_reports
    rows = [r.to_row() for r in results]
    report = build_report(summary, rows, exp.manifest, cfg)
    report_paths = write_reports(report, exp.run_dir, cfg.get("reporting.formats") or ["md", "json"])

    exp.finalize({
        "summary": summary["headline"],
        "gate": {"ok": report.gate_ok, "recommendations": [r.to_dict() for r in report.recommendations]},
        "datasets_unavailable": [{"key": k, "reason": r} for k, r in enabled.unavailable],
    })
    h = summary["headline"]
    logger.info("done: %d samples -- pass=%d model_fail=%d infra=%d timeout=%d skipped=%d "
                "(model_success=%.0f%%)", h["total"], h["pass"], h["model_failures"],
                h["infra_failures"], h["timeout"], h["skipped"], 100 * h["model_success_rate"])
    logger.info("gate: %s", "PASS" if report.gate_ok else "FAIL")
    return RunOutcome("ok", experiment=exp, summary=summary, gate_ok=report.gate_ok,
                      recommendations=report.recommendations, report_paths=report_paths)
