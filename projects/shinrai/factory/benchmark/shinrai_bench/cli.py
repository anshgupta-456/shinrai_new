"""cli.py — command-line entrypoint for the benchmark suite.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Phase 2 wires the ``preflight`` and ``version``/``info`` commands. ``run`` and
``report`` are added in later phases (the parser is structured so they slot in
without changing the existing commands). Invoke via ``python -m shinrai_bench …``
or the installed ``shinrai-bench`` console script.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from . import __version__
from .config import ConfigError, load_config
from .preflight import run_preflight


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="shinrai-bench",
        description="SHINRAI Benchmark Suite v2 — production evaluation for SHINRAI Factory.",
    )
    ap.add_argument("--version", action="version", version=f"shinrai-benchmark {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    pf = sub.add_parser("preflight", help="validate the machine + services before a run")
    pf.add_argument("--config", default=None, help="path to a config yaml (default: config/default.yaml)")
    pf.add_argument("--override", action="append", default=[], metavar="YAML",
                    help="config override file(s), layered in order (repeatable)")
    pf.add_argument("--model", default=None, help="model registry key to probe (default: models.default)")
    pf.add_argument("--ocr", default=None, help="ocr registry key to probe (default: ocr_engines.default)")
    pf.add_argument("--no-network", action="store_true",
                    help="skip endpoint reachability probes (local checks only)")
    pf.add_argument("--json", action="store_true", help="emit the report as JSON")

    info = sub.add_parser("info", help="print suite + resolved-config summary")
    info.add_argument("--config", default=None)
    info.add_argument("--override", action="append", default=[], metavar="YAML")

    dsp = sub.add_parser("datasets", help="enumerate the enabled datasets via the common interface")
    dsp.add_argument("--config", default=None)
    dsp.add_argument("--override", action="append", default=[], metavar="YAML")
    dsp.add_argument("--json", action="store_true", help="emit as JSON")

    rp = sub.add_parser("run", help="run the benchmark → a reproducible experiment dir")
    rp.add_argument("--config", default=None)
    rp.add_argument("--override", action="append", default=[], metavar="YAML")
    rp.add_argument("--mode", choices=["offline_pred", "vision_eud", "full"], default=None,
                    help="override pipeline.mode")
    rp.add_argument("--pred-dir", default=None, help="predictions dir for mode=offline_pred")
    rp.add_argument("--job-dir", default=None, help="captured-job dir for mode=full (offline replay)")
    rp.add_argument("--capture-dir", default=None, help="save live Factory jobs here (mode=full) for later replay")
    rp.add_argument("--model", default=None, help="model registry key (override models.default)")
    rp.add_argument("--only", default="", help="comma list of dataset keys (override datasets.enabled)")
    rp.add_argument("--limit", type=int, default=None, help="cap samples per dataset")
    rp.add_argument("--name", default="run", help="experiment name (dir label)")
    rp.add_argument("--no-preflight", action="store_true", help="skip preflight (not recommended)")
    rp.add_argument("--no-gate", action="store_true", help="do not exit non-zero on a gate failure")
    rp.add_argument("--json", action="store_true", help="print the run summary as JSON")

    rep = sub.add_parser("report", help="(re)generate a report from a stored experiment dir")
    rep.add_argument("experiment", help="path to an experiments/<run> directory")
    rep.add_argument("--config", default=None)
    rep.add_argument("--override", action="append", default=[], metavar="YAML")
    rep.add_argument("--format", choices=["md", "json", "html"], default="md",
                     help="what to print to stdout (default: md)")
    rep.add_argument("--write", action="store_true", help="also (re)write report.* into the dir")
    rep.add_argument("--no-gate", action="store_true", help="do not exit non-zero on a gate failure")

    return ap


def cmd_preflight(args: argparse.Namespace) -> int:
    cfg = load_config(args.config, *args.override)
    report = run_preflight(cfg, model_key=args.model, ocr_key=args.ocr, network=not args.no_network)
    if args.json:
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(report.render())
    return 0 if report.ok else 1


def cmd_info(args: argparse.Namespace) -> int:
    cfg = load_config(args.config, *args.override)
    summary = {
        "suite": {"name": cfg.get("suite.name"), "version": cfg.get("suite.version"),
                  "package_version": __version__},
        "config_sources": cfg.sources,
        "pipeline_mode": cfg.get("pipeline.mode"),
        "models_default": cfg.get("models.default"),
        "ocr_default": cfg.get("ocr_engines.default"),
        "datasets_enabled": cfg.get("datasets.enabled", []),
        "metrics": cfg.get("evaluation.metrics", []),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def cmd_datasets(args: argparse.Namespace) -> int:
    from .datasets.registry import load_enabled
    cfg = load_config(args.config, *args.override)
    enabled = load_enabled(cfg)
    if args.json:
        print(json.dumps(enabled.to_dict(), indent=2, ensure_ascii=False))
        return 0
    print(f"DATASETS  enabled={cfg.get('datasets.enabled', [])}")
    print("-" * 60)
    for ds in enabled.available:
        d = ds.describe()
        ea = d["eval_adapter"]
        print(f"  [{d['count']:>4}] {d['name']}  ({d['adapter']}, {d['language'] or '?'})")
        print(f"         annotations={d['annotations']}  labeled={d['labeled']}/{d['count']}  splits={d['splits']}")
        print(f"         images: {d['image_location']}")
        print(f"         metrics: {ea['metrics']}")
        if d["sample_preview"]:
            print(f"         preview: {', '.join(d['sample_preview'])}")
    for key, reason in enabled.unavailable:
        print(f"  [ -- ] {key}: UNAVAILABLE: {reason}")
    print("-" * 60)
    print(f"{len(enabled.available)} available, {len(enabled.unavailable)} unavailable")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from .runner import run_benchmark
    cfg = load_config(args.config, *args.override)
    only = [k.strip() for k in args.only.split(",") if k.strip()] or None
    outcome = run_benchmark(
        cfg, mode=args.mode, pred_dir=args.pred_dir, job_dir=args.job_dir,
        capture_dir=args.capture_dir, model=args.model,
        name=args.name, limit=args.limit, datasets=only,
        do_preflight=not args.no_preflight,
    )
    if not outcome.ok:
        print(f"run did not complete: {outcome.status} — {outcome.message}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(outcome.summary, indent=2, ensure_ascii=False))
    else:
        h = outcome.summary["headline"]
        print(f"\nexperiment: {outcome.experiment.run_dir}")
        print(f"  total={h['total']}  PASS={h['pass']}  model_fail={h['model_failures']}  "
              f"infra={h['infra_failures']}  timeout={h['timeout']}  skipped={h['skipped']}")
        print(f"  model_success_rate={h['model_success_rate']:.1%}  "
              f"infra_error_rate={h['infra_error_rate']:.1%}  valid_json_rate={h['valid_json_rate']:.1%}")
        for fmt, path in outcome.report_paths.items():
            print(f"  report.{fmt}: {path}")
        print(f"  GATE: {'PASS' if outcome.gate_ok else 'FAIL'}")
        for r in outcome.recommendations:
            if r.level != "ok":
                print(f"    [{r.level.upper()}] {r.message}")
    return 0 if (outcome.gate_ok or args.no_gate) else 1


def cmd_report(args: argparse.Namespace) -> int:
    from pathlib import Path

    from .reporting.report import report_from_experiment, write_reports
    cfg = load_config(args.config, *args.override)
    run_dir = args.experiment
    if not (Path(run_dir) / "metrics.json").is_file():
        print(f"not an experiment dir (no metrics.json): {run_dir}", file=sys.stderr)
        return 2
    report = report_from_experiment(run_dir, cfg)
    rendered = {"md": report.to_markdown, "json":
                lambda: json.dumps(report.to_json(), indent=2, ensure_ascii=False),
                "html": report.to_html}[args.format]()
    print(rendered)
    if args.write:
        paths = write_reports(report, run_dir, ["md", "json", "html"])
        for fmt, p in paths.items():
            print(f"# wrote report.{fmt}: {p}", file=sys.stderr)
    return 0 if (report.gate_ok or args.no_gate) else 1


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "preflight":
            return cmd_preflight(args)
        if args.command == "info":
            return cmd_info(args)
        if args.command == "datasets":
            return cmd_datasets(args)
        if args.command == "run":
            return cmd_run(args)
        if args.command == "report":
            return cmd_report(args)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    print(f"unknown command: {args.command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
