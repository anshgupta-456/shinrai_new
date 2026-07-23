"""compare_runs.py — A/B: this model's run vs the previous model's run.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Diffs the current metrics.json against a baseline metrics.json (the PREVIOUS
model's saved run) and reports, per scope (overall + each dataset) and per
metric, the delta and whether it is a material improvement / regression /
neutral change. Higher-is-better for quality metrics; lower-is-better for
latency. Writes outputs/ab_comparison.{csv,md} and prints a headline.

Workflow:
  # after the previous model's eval:
  cp evaluation/outputs/metrics.json evaluation/outputs/baseline_metrics.json
  # ... switch model, re-run the eval to regenerate metrics.json ...
  python evaluation/scripts/compare_runs.py

Run:  python evaluation/scripts/compare_runs.py [--baseline PATH] [--current PATH]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

from utils import REPO_ROOT, Config, load_config, setup_logging

# metric → higher_is_better
_QUALITY = {
    "exact_match": True, "token_f1": True, "answer_accuracy": True,
    "semantic_similarity": True, "recall@5": True, "recall@10": True,
    "precision@5": True, "mrr": True, "hit_rate": True, "citation_accuracy": True,
}
_LATENCY = ["avg_retrieval_latency_ms", "avg_generation_latency_ms",
            "avg_total_latency_ms", "p95_total_latency_ms"]


def _load(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _verdict_quality(delta: float, thresh: float) -> str:
    if delta > thresh:
        return "improved"
    if delta < -thresh:
        return "regressed"
    return "neutral"


def _verdict_latency(base: float, cur: float, pct: float) -> str:
    if base <= 0:
        return "neutral"
    rel = (cur - base) / base
    if rel > pct:
        return "regressed"   # slower
    if rel < -pct:
        return "improved"    # faster
    return "neutral"


def compare(cfg: Config, base: dict[str, Any], cur: dict[str, Any], log) -> list[dict[str, Any]]:
    material = float(cfg.get("evaluation.ab.material_delta", 0.02))
    lat_pct = float(cfg.get("evaluation.ab.latency_material_pct", 0.10))
    base_scopes = base.get("scopes", {})
    cur_scopes = cur.get("scopes", {})
    scopes = ["overall"] + sorted(s for s in cur_scopes if s != "overall")
    rows: list[dict[str, Any]] = []
    for scope in scopes:
        b = base_scopes.get(scope, {})
        c = cur_scopes.get(scope, {})
        if not c:
            continue
        for metric in list(_QUALITY) + _LATENCY:
            bv, cv = _num(b.get(metric)), _num(c.get(metric))
            if bv is None and cv is None:
                continue
            if metric in _LATENCY:
                delta = (cv - bv) if (bv is not None and cv is not None) else None
                verdict = (_verdict_latency(bv, cv, lat_pct)
                           if (bv is not None and cv is not None) else "new")
                pct = round((cv - bv) / bv * 100, 1) if (bv and cv is not None) else ""
            else:
                delta = (cv - bv) if (bv is not None and cv is not None) else None
                verdict = (_verdict_quality(delta, material) if delta is not None else "new")
                pct = ""
            rows.append({
                "scope": scope, "metric": metric,
                "baseline": "" if bv is None else round(bv, 4),
                "current": "" if cv is None else round(cv, 4),
                "delta": "" if delta is None else round(delta, 4),
                "pct_change": pct, "verdict": verdict,
            })
    return rows


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = ["scope", "metric", "baseline", "current", "delta", "pct_change", "verdict"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def _write_md(path: Path, rows: list[dict[str, Any]], base_path: Path, cur_path: Path) -> None:
    imp = sum(1 for r in rows if r["verdict"] == "improved")
    reg = sum(1 for r in rows if r["verdict"] == "regressed")
    lines = [
        "# A/B comparison — current vs previous model",
        "",
        f"- **baseline (previous model):** `{base_path}`",
        f"- **current (this model):** `{cur_path}`",
        f"- **improved metrics:** {imp} · **regressed metrics:** {reg}",
        "",
    ]
    scope = None
    for r in rows:
        if r["scope"] != scope:
            scope = r["scope"]
            lines += ["", f"## Scope: `{scope}`", "",
                      "| metric | previous | current | Δ | % | verdict |",
                      "|---|---|---|---|---|---|"]
        mark = {"improved": "🟢", "regressed": "🔴", "neutral": "⚪", "new": "🆕"}.get(r["verdict"], "")
        lines.append(
            f"| {r['metric']} | {r['baseline']} | {r['current']} | {r['delta']} | "
            f"{r['pct_change']} | {mark} {r['verdict']} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="A/B compare current vs previous model metrics.")
    ap.add_argument("--config", default=None)
    ap.add_argument("--baseline", default=None, help="previous model metrics.json")
    ap.add_argument("--current", default=None, help="current metrics.json")
    args = ap.parse_args()

    cfg = load_config(args.config)
    log = setup_logging(cfg, "compare_runs")

    cur_path = Path(args.current) if args.current else cfg.path("paths.metrics_json")
    base_raw = str(args.baseline or cfg.get("evaluation.ab.baseline_metrics") or "")
    if not base_raw:
        log.error("no baseline configured (evaluation.ab.baseline_metrics)")
        return 1
    base_path = Path(base_raw) if Path(base_raw).is_absolute() else (REPO_ROOT / base_raw)

    cur = _load(cur_path)
    if cur is None:
        log.error("current metrics not found: %s — run compute_metrics.py first", cur_path)
        return 1
    base = _load(base_path)
    if base is None:
        log.error("baseline metrics not found: %s\n"
                  "  Save the PREVIOUS model's run first:\n"
                  "    cp %s %s", base_path, cur_path, base_path)
        return 1

    rows = compare(cfg, base, cur, log)
    _write_csv(cfg.path("paths.ab_comparison_csv"), rows)
    _write_md(cfg.path("paths.ab_comparison_md"), rows, base_path, cur_path)

    imp = sum(1 for r in rows if r["verdict"] == "improved")
    reg = sum(1 for r in rows if r["verdict"] == "regressed")
    log.info("A/B done: %d improved, %d regressed → %s",
             imp, reg, cfg.path("paths.ab_comparison_md"))
    overall = [r for r in rows if r["scope"] == "overall" and r["metric"] in
               ("answer_accuracy", "recall@5", "hit_rate", "citation_accuracy")]
    for r in overall:
        log.info("  overall %s: %s → %s (%s)", r["metric"], r["baseline"], r["current"], r["verdict"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
