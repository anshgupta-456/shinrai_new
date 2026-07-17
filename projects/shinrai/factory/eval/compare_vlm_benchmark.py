#!/usr/bin/env python3
# DEPRECATED: superseded by SHINRAI Benchmark Suite v2
# (projects/shinrai/factory/benchmark/ -- see docs/MIGRATION.md). Prefer per-model v2
# runs + comparing metrics.json / report.*. Kept for back-compat with ops call-sites.
"""Compare Factory VLM A/B/C benchmark reports → leaderboard JSON.

Reads per-backend ai_test_report*.json under a work dir and emits
vlm_benchmark_leaderboard.json with quality + latency rankings.

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

BACKEND_LABELS = {
    "gemma": "Gemma 26B-A4B QAT (TurboQuant KV, :8003)",
    "ernie": "ERNIE-4.5-VL-28B-A3B-Thinking (FastDeploy wint8, :8007)",
    "genie": "InternVL2.5-8B AgiBot lane (vLLM, :8008)",
}


def _load_backend_report(work: Path, backend: str) -> dict[str, Any] | None:
    for name in (f"ai_test_report_{backend}.json", "ai_test_report.json"):
        p = work / backend / name
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    return None


def _stats(results: list[dict[str, Any]]) -> dict[str, Any]:
    if not results:
        return {
            "n": 0,
            "ready": 0,
            "ready_rate": 0.0,
            "needs_clarify": 0,
            "failed": 0,
            "avg_verify_score": 0.0,
            "avg_elapsed_s": 0.0,
            "p50_elapsed_s": 0.0,
            "p95_elapsed_s": 0.0,
            "total_elapsed_s": 0.0,
        }
    n = len(results)
    ready = sum(1 for r in results if r.get("status") == "ready" and (r.get("scad_bytes") or 0) >= 40)
    clarify = sum(1 for r in results if r.get("status") == "needs_clarify")
    failed = n - ready - clarify
    scores = [float(r.get("verify_score") or 0) for r in results]
    elapsed = [float(r.get("elapsed_s") or 0) for r in results if r.get("elapsed_s")]
    elapsed_sorted = sorted(elapsed)
    p50 = elapsed_sorted[len(elapsed_sorted) // 2] if elapsed_sorted else 0.0
    p95 = elapsed_sorted[int(len(elapsed_sorted) * 0.95)] if elapsed_sorted else 0.0
    return {
        "n": n,
        "ready": ready,
        "ready_rate": round(ready / n, 4) if n else 0.0,
        "needs_clarify": clarify,
        "failed": failed,
        "avg_verify_score": round(statistics.mean(scores), 4) if scores else 0.0,
        "avg_elapsed_s": round(statistics.mean(elapsed), 2) if elapsed else 0.0,
        "p50_elapsed_s": round(p50, 2),
        "p95_elapsed_s": round(p95, 2),
        "total_elapsed_s": round(sum(elapsed), 2),
    }


def _tier_stats(results: list[dict[str, Any]]) -> dict[str, Any]:
    by: dict[str, list[dict[str, Any]]] = {}
    for r in results:
        by.setdefault(str(r.get("tier") or "unknown"), []).append(r)
    return {tier: _stats(rows) for tier, rows in sorted(by.items())}


def _rank(backends: dict[str, dict[str, Any]], key: str, *, higher_better: bool = True) -> list[str]:
    items = [(b, backends[b].get(key, 0)) for b in backends]
    return [b for b, _ in sorted(items, key=lambda x: x[1], reverse=higher_better)]


def build_leaderboard(work: Path, backends: list[str]) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    for b in backends:
        report = _load_backend_report(work, b)
        if not report:
            rows[b] = {"status": "missing", "label": BACKEND_LABELS.get(b, b)}
            continue
        results = report.get("results") or []
        overall = _stats(results)
        rows[b] = {
            "status": "ok",
            "label": BACKEND_LABELS.get(b, b),
            "vision_backend": report.get("vision_backend", b),
            "overall": overall,
            "by_tier": _tier_stats(results),
        }

    ok = {b: r["overall"] for b, r in rows.items() if r.get("status") == "ok"}
    quality_rank = _rank(ok, "ready_rate") if ok else []
    score_rank = _rank(ok, "avg_verify_score") if ok else []
    speed_rank = _rank(ok, "avg_elapsed_s", higher_better=False) if ok else []

    # Composite: ready_rate primary, verify score secondary, speed tertiary
    composite: list[tuple[str, float]] = []
    for b, o in ok.items():
        speed_penalty = 1.0 / (1.0 + o.get("avg_elapsed_s", 0) / 120.0)
        composite.append((b, o["ready_rate"] * 0.55 + o["avg_verify_score"] * 0.30 + speed_penalty * 0.15))
    composite.sort(key=lambda x: x[1], reverse=True)

    recommendation = composite[0][0] if composite else None
    return {
        "corpus": "ai-test-data",
        "work_dir": str(work),
        "backends": backends,
        "models": rows,
        "rankings": {
            "quality_ready_rate": quality_rank,
            "verify_score": score_rank,
            "speed_avg_elapsed_s": speed_rank,
            "composite": [b for b, _ in composite],
        },
        "recommendation": recommendation,
        "recommendation_note": (
            f"Pick {recommendation!r} for production if ready_rate leads on client corpus "
            "and p50 latency is acceptable on 48GB Ada with TurboQuant stack."
            if recommendation
            else "No complete backend reports — run ws-factory-vlm-benchmark.sh"
        ),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Compare Factory VLM benchmark reports")
    ap.add_argument("--work-dir", type=Path, required=True)
    ap.add_argument("--backends", default="gemma,ernie,genie")
    ap.add_argument("-o", "--output", type=Path, default=None)
    args = ap.parse_args()
    backends = [b.strip() for b in args.backends.split(",") if b.strip()]
    board = build_leaderboard(args.work_dir.expanduser().resolve(), backends)
    out = args.output or (args.work_dir / "vlm_benchmark_leaderboard.json")
    out.write_text(json.dumps(board, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    rec = board.get("recommendation")
    if rec:
        o = board["models"][rec]["overall"]
        print(
            f"  recommended: {rec} — ready {o['ready']}/{o['n']} ({o['ready_rate']:.1%}), "
            f"avg_score={o['avg_verify_score']}, p50={o['p50_elapsed_s']}s"
        )
    for b in backends:
        m = board["models"].get(b, {})
        if m.get("status") != "ok":
            print(f"  {b}: MISSING")
            continue
        o = m["overall"]
        print(
            f"  {b}: ready {o['ready']}/{o['n']} ({o['ready_rate']:.1%}) "
            f"score={o['avg_verify_score']} p50={o['p50_elapsed_s']}s total={o['total_elapsed_s']}s"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
