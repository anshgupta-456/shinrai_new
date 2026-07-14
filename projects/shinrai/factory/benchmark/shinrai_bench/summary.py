"""summary.py — aggregate per-sample rows into the run summary (fixes W10).

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

The whole point of the suite lives here: the headline presents THREE orthogonal
numbers — model success, infra-failure, inconclusive — instead of one muddy
"accuracy". Accuracy is measured over the model-attributable denominator only, so a
broken stack can never depress it. Consumes ``SampleResult`` rows (or their dicts),
so it works live or by replaying ``samples.jsonl``. Metric averages plug in at Phase 5.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from .status import SampleStatus


def _pct(n: int, d: int) -> float:
    return round(n / d, 4) if d else 0.0


def _rows(results: list[Any]) -> list[dict[str, Any]]:
    return [r.to_row() if hasattr(r, "to_row") else r for r in results]


def _percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {"avg": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0}
    s = sorted(values)

    def pct(p: float) -> float:
        idx = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
        return round(s[idx], 2)

    return {"avg": round(sum(s) / len(s), 2), "p50": pct(50), "p95": pct(95), "p99": pct(99)}


def _status_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    c = Counter(r.get("status") for r in rows)
    return {s.value: c.get(s.value, 0) for s in SampleStatus}


#: the full-pipeline (mode=full) outcome vocabulary — distinguishes a full run from
#: an offline geometry_ok/geometry_wrong outcome so quote-ready is only reported when meaningful.
_FULL_OUTCOMES = {"ready", "needs_clarify", "verify_fail", "wrong_cad"}


def _group_status(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        buckets.setdefault(str(r.get(key)), []).append(r)
    out = {}
    for name, rs in sorted(buckets.items()):
        counts = _status_counts(rs)
        n_pass = counts["PASS"]
        model_fail = counts["MODEL_ERROR"] + counts["JSON_ERROR"]
        row: dict[str, Any] = {
            "total": len(rs),
            "pass": n_pass,
            "model_success_rate": _pct(n_pass, n_pass + model_fail),
            "status": {k: v for k, v in counts.items() if v},
        }
        # per-tier quote-ready rate (full mode) = ready / terminal-with-an-outcome.
        outcomes = [((r.get("metrics") or {}).get("pipeline_outcome") or {}).get("outcome") for r in rs]
        full = [o for o in outcomes if o in _FULL_OUTCOMES]
        if full:
            row["quote_ready_rate"] = round(sum(1 for o in full if o == "ready") / len(full), 4)
        out[name] = row
    return out


def summarize(results: list[Any]) -> dict[str, Any]:
    rows = _rows(results)
    total = len(rows)
    counts = _status_counts(rows)
    attribution = Counter(r.get("attribution") for r in rows)

    n_pass = counts["PASS"]
    model_fail = counts["MODEL_ERROR"] + counts["JSON_ERROR"]
    infra_fail = counts["OCR_ERROR"] + counts["INFRA_ERROR"]
    timeout = counts["TIMEOUT"]
    skipped = counts["SKIPPED"]
    model_denom = n_pass + model_fail

    totals = [
        r["latency_ms"]["total"]
        for r in rows
        if isinstance(r.get("latency_ms"), dict) and isinstance(r["latency_ms"].get("total"), (int, float))
    ]

    return {
        "headline": {
            "total": total,
            "pass": n_pass,
            "model_failures": model_fail,
            "infra_failures": infra_fail,
            "timeout": timeout,
            "skipped": skipped,
            # accuracy denominator excludes infra + inconclusive (the core guarantee)
            "model_success_rate": _pct(n_pass, model_denom),
            "infra_error_rate": _pct(infra_fail, total),
            "timeout_rate": _pct(timeout, total),
            "valid_json_rate": _pct(n_pass, n_pass + counts["JSON_ERROR"]),
        },
        "status_distribution": counts,
        "attribution": {k: v for k, v in attribution.items() if k},
        "latency_ms_total": _percentiles(totals),
        "per_dataset": _group_status(rows, "dataset"),
        "per_tier": _group_status(rows, "tier"),
    }
