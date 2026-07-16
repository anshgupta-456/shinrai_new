#!/usr/bin/env python3
"""compare_models.py — run several VLMs on the SAME lane + print a side-by-side.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The "proper test": score Gemma vs Qwen (or any registry models) under identical
conditions and print a comparison of the reliability + accuracy numbers. Each model
gets its own reproducible experiment dir (report.md/json + metrics.json); this just
collects the headlines into one table.

    # smoke first (2 samples/model) to validate the live plumbing:
    python scripts/compare_models.py --models gemma26b,qwen9b --limit 2
    # then the full labeled corpus:
    python scripts/compare_models.py --models gemma26b,qwen9b

Runs on the WS (needs the model endpoints up). vision_eud scores against the 14
labeled golden sketches → real facet-accuracy / macro-F1 you can compare.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

BENCH_ROOT = Path(__file__).resolve().parents[1]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))

from shinrai_bench.config import load_config  # noqa: E402
from shinrai_bench.runner import run_benchmark  # noqa: E402


def _row(summary: dict[str, Any]) -> dict[str, Any]:
    h = summary.get("headline", {})
    mx = summary.get("metrics", {}) or {}
    dist = summary.get("status_distribution", {}) or {}
    lat = summary.get("latency_ms_total", {}) or {}
    return {
        "samples": h.get("total"),
        "PASS": h.get("pass"),
        "model_success_rate": h.get("model_success_rate"),
        "valid_json_rate": h.get("valid_json_rate"),
        "facet_accuracy": (mx.get("eud_facets") or {}).get("overall_facet_accuracy"),
        "macro_f1": (mx.get("geometry_prf") or {}).get("macro_f1"),
        "JSON_ERROR": dist.get("JSON_ERROR", 0),
        "MODEL_ERROR": dist.get("MODEL_ERROR", 0),
        "INFRA_ERROR": dist.get("INFRA_ERROR", 0) + dist.get("OCR_ERROR", 0),
        "TIMEOUT": dist.get("TIMEOUT", 0),
        "avg_latency_ms": lat.get("avg"),
    }


_ROWS = ["samples", "PASS", "model_success_rate", "valid_json_rate", "facet_accuracy",
         "macro_f1", "JSON_ERROR", "MODEL_ERROR", "INFRA_ERROR", "TIMEOUT", "avg_latency_ms"]
_PCT = {"model_success_rate", "valid_json_rate"}


def _fmt(key: str, val: Any) -> str:
    if val is None:
        return "-"
    if key in _PCT and isinstance(val, (int, float)):
        return f"{val:.1%}"
    if key in ("facet_accuracy", "macro_f1") and isinstance(val, (int, float)):
        return f"{val:.3f}"
    return str(val)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compare VLMs on the same benchmark lane.")
    ap.add_argument("--models", default="gemma26b,qwen9b", help="comma list of model registry keys")
    ap.add_argument("--mode", default="vision_eud", choices=["vision_eud", "full", "offline_pred"])
    ap.add_argument("--only", default="handwritten_sketch", help="dataset key (labeled → real accuracy)")
    ap.add_argument("--limit", type=int, default=None, help="cap samples/model (smoke: --limit 2)")
    ap.add_argument("--config", default=None)
    ap.add_argument("--override", action="append", default=[])
    ap.add_argument("--json", action="store_true", help="also dump the raw comparison as JSON")
    args = ap.parse_args(argv)

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    collected: dict[str, dict[str, Any]] = {}
    run_dirs: dict[str, str] = {}

    for m in models:
        print(f"\n=== running {m} ({args.mode} / {args.only}) ===", flush=True)
        cfg = load_config(args.config, *args.override)   # fresh cfg per model
        outcome = run_benchmark(cfg, mode=args.mode, model=m,
                                datasets=[args.only] if args.only else None,
                                limit=args.limit, name=f"cmp-{m}")
        if not outcome.ok:
            collected[m] = {"error": f"{outcome.status}: {outcome.message}"}
            print(f"  {m}: DID NOT RUN -- {outcome.status} ({outcome.message})", file=sys.stderr)
            continue
        collected[m] = _row(outcome.summary)
        run_dirs[m] = str(outcome.experiment.run_dir)

    # ── side-by-side table ───────────────────────────────────────────────────
    ok_models = [m for m in models if "error" not in collected[m]]
    print("\n" + "=" * (24 + 14 * len(models)))
    print(f"MODEL COMPARISON  mode={args.mode}  dataset={args.only}")
    print("=" * (24 + 14 * len(models)))
    header = f"{'metric':<22}" + "".join(f"{m:>14}" for m in models)
    print(header)
    print("-" * len(header))
    for key in _ROWS:
        cells = "".join(f"{_fmt(key, collected[m].get(key) if 'error' not in collected[m] else None):>14}"
                        for m in models)
        print(f"{key:<22}{cells}")
    for m in models:
        if "error" in collected[m]:
            print(f"\n  ! {m}: {collected[m]['error']}")
    print("-" * len(header))
    for m in ok_models:
        print(f"  {m} → {run_dirs[m]}/report.md")

    if args.json:
        print("\n" + json.dumps({"models": collected, "run_dirs": run_dirs}, indent=2, ensure_ascii=False))
    return 0 if ok_models else 1


if __name__ == "__main__":
    raise SystemExit(main())
