"""generate_report.py — human-readable evaluation report (improvement pass).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Reads metrics.json + results.csv + the analysis CSVs (document_metrics /
failure_analysis / chunk_statistics / ocr_report / ingest_manifest / ab_comparison)
and writes to reports/:
  * evaluation_report_ja.md — 日本語企業向け正式報告書（要旨・実施内容・OCR・A/B・判定・付録）
  * report.md               — English Markdown (PDF-ready via pandoc)
  * report.html             — standalone HTML (charts embedded as base64)
  * charts/*.png            — answer / retrieval / latency charts

Run:  python evaluation/scripts/generate_report.py
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

from utils import Config, load_config, setup_logging
from analysis import question_signals
from report_ja import render_japanese_report
from status_taxonomy import ALL as _STATUS_ORDER

_ANSWER_METRICS = ["exact_match", "token_f1", "answer_accuracy", "numeric_accuracy", "semantic_similarity"]
_RETRIEVAL_METRICS = ["recall@5", "recall@10", "precision@5", "mrr", "hit_rate", "citation_accuracy"]
# Retrieval-lane health (M0 degraded-mode visibility): which lanes actually fired.
_HEALTH_METRICS = ["dense_used_rate", "rerank_used_rate", "degraded_rate", "abstain_rate"]


# ─────────────────────────────── readers ────────────────────────────────────
def _read_csv(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _read_optional_csv(cfg: Config, dotted: str, *, default_name: str) -> list[dict[str, Any]]:
    """Read a CSV path from config when present; otherwise try outputs_dir/default_name."""
    raw = cfg.get(dotted)
    if raw:
        return _read_csv(cfg.path(dotted))
    return _read_csv(cfg.path("paths.outputs_dir") / default_name)


def _latency_metric_names(report: dict[str, Any]) -> list[str]:
    pcts = report.get("config", {}).get("percentiles", [50, 95, 99])
    names: list[str] = []
    for fam in ("retrieval", "generation", "total"):
        names.append(f"avg_{fam}_latency_ms")
        names += [f"{fam}_latency_p{p}_ms" for p in pcts]
    return names


# ─────────────────────────────── charts ─────────────────────────────────────
def _bar_chart(title: str, datasets: list[str], series: dict[str, list[Any]], ylabel: str) -> bytes | None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
    except Exception:  # noqa: BLE001 — charts optional; text report still stands
        return None
    fig, ax = plt.subplots(figsize=(max(6, len(datasets) * 1.4), 4.2))
    n = len(series)
    width = 0.8 / max(1, n)
    x = np.arange(len(datasets))
    for i, (label, vals) in enumerate(series.items()):
        ax.bar(x + i * width - 0.4 + width / 2, [float(v) if _isnum(v) else 0 for v in vals], width, label=label)
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    ax.set_xticks(x)
    ax.set_xticklabels(datasets, rotation=20, ha="right")
    ax.legend(fontsize=8, ncol=min(n, 3))
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    buf = BytesIO()
    fig.savefig(buf, format="png", dpi=120)
    plt.close(fig)
    return buf.getvalue()


def _isnum(v: Any) -> bool:
    try:
        float(v)
        return v != "" and v is not None
    except (TypeError, ValueError):
        return False
def _safe_float(v: Any, default: float = 99.0) -> float:
    """Convert CSV values to float safely for sorting."""
    try:
        if v is None:
            return default

        if isinstance(v, str):
            v = v.strip()
            if v == "":
                return default

        return float(v)
    except (TypeError, ValueError):
        return default


def build_charts(report: dict[str, Any], charts_dir: Path) -> dict[str, bytes]:
    charts_dir.mkdir(parents=True, exist_ok=True)
    scopes = report["scopes"]
    dataset_order = [s for s in scopes if s != "overall"] or ["overall"]
    out: dict[str, bytes] = {}
    specs = [
        ("answer", "Answer quality", _ANSWER_METRICS, "score (0–1)"),
        ("retrieval", "Retrieval quality", _RETRIEVAL_METRICS, "score (0–1)"),
        ("latency", "Latency (ms)", _latency_metric_names(report), "milliseconds"),
    ]
    for key, title, metrics, ylabel in specs:
        series = {m: [scopes.get(ds, {}).get(m) for ds in dataset_order] for m in metrics}
        series = {m: v for m, v in series.items() if any(x is not None for x in v)}
        if not series:
            continue
        png = _bar_chart(title, dataset_order, series, ylabel)
        if png:
            (charts_dir / f"{key}.png").write_bytes(png)
            out[key] = png
    return out


# ─────────────────────────── analysis over results ──────────────────────────
def top_successes(rows: list[dict[str, Any]], cfg: Config, n: int) -> list[dict[str, Any]]:
    primary_k = int(cfg.get("evaluation.retrieval_scoring.primary_k", 5))
    f1_threshold = float(cfg.get("evaluation.answer.accuracy_f1_threshold", 0.5))
    scored = []
    for r in rows:
        sig = question_signals(r, primary_k, f1_threshold)
        if sig["f1"] is None:
            continue
        scored.append({
            "dataset": r.get("dataset", ""),
            "f1": round(sig["f1"], 3),
            "hit": sig["hit_primary"],
            "question": (r.get("question", "") or "")[:160],
            "expected": (sig["gold"] or "")[:160],
            "predicted": (sig["pred"] or "")[:160],
        })
    return sorted(scored, key=lambda s: -s["f1"])[:n]


def exec_summary(report: dict[str, Any], failures: list[dict[str, Any]], cfg: Config) -> list[str]:
    o = report["scopes"].get("overall", {})
    counts = o.get("counts", {})
    datasets = [s for s in report["scopes"] if s != "overall"]
    best = worst = None
    scored_ds = [(s, report["scopes"][s].get("answer_accuracy")) for s in datasets]
    scored_ds = [(s, v) for s, v in scored_ds if v is not None]
    if scored_ds:
        best = max(scored_ds, key=lambda t: t[1])
        worst = min(scored_ds, key=lambda t: t[1])
    lines = [
        f"- Evaluated **{counts.get('n', 0)}** questions across **{len(datasets)}** dataset(s) "
        f"in `{cfg.get('evaluation.mode')}` mode (retrieval via `{cfg.get('shinrai.retrieval.via')}`).",
        f"- Answer accuracy (F1≥{report.get('config', {}).get('f1_threshold')}): "
        f"**{_fmt(o.get('answer_accuracy'))}** · Exact Match {_fmt(o.get('exact_match'))} · token-F1 {_fmt(o.get('token_f1'))}.",
        f"- Retrieval: Hit Rate **{_fmt(o.get('hit_rate'))}** · Recall@5 {_fmt(o.get('recall@5'))} · "
        f"Recall@10 {_fmt(o.get('recall@10'))} · MRR {_fmt(o.get('mrr'))}.",
        f"- Citation accuracy **{_fmt(o.get('citation_accuracy'))}** · avg total latency "
        f"{_fmt(o.get('avg_total_latency_ms'))} ms · P95 {_fmt(o.get('p95_total_latency_ms'))} ms.",
        f"- Failures flagged: **{len(failures)}** / {counts.get('n', 0)}.",
    ]
    if best and worst and best[0] != worst[0]:
        lines.append(f"- Strongest dataset: **{best[0]}** ({_fmt(best[1])}); weakest: **{worst[0]}** ({_fmt(worst[1])}).")
    return lines


def failure_breakdown(failures: list[dict[str, Any]]) -> Counter:
    return Counter(f.get("reason", "Unknown") for f in failures)


def recommendations(report: dict[str, Any], failures: list[dict[str, Any]], cfg: Config) -> list[str]:
    o = report["scopes"].get("overall", {})
    rec_cfg = cfg.get("evaluation.report.recommendation", {}) or {}
    hit_floor = float(rec_cfg.get("retrieval_hit_floor", 0.7))
    cite_floor = float(rec_cfg.get("citation_floor", 0.7))
    ans_floor = float(rec_cfg.get("answer_floor", 0.6))
    p95_ceiling = float(rec_cfg.get("p95_latency_ceiling_ms", 20000))
    breakdown = failure_breakdown(failures)
    recs: list[str] = []

    def below(v, floor):
        return v is not None and _isnum(v) and float(v) < floor

    if below(o.get("hit_rate"), hit_floor):
        recs.append(f"Retrieval hit-rate is low ({_fmt(o.get('hit_rate'))}): relevant documents often miss the "
                    "top-k. Consider increasing top_k (via `gbrain_direct`) or revisiting reranker `top_n`.")
    if below(o.get("citation_accuracy"), cite_floor):
        recs.append(f"Citation accuracy is low ({_fmt(o.get('citation_accuracy'))}): answers cite non-relevant "
                    "documents. Inspect the Wrong-citation failures below.")
    if below(o.get("answer_accuracy"), ans_floor):
        recs.append(f"Answer accuracy is low ({_fmt(o.get('answer_accuracy'))}): compare the Wrong-answer vs "
                    "retrieval-miss split in Failure Analysis to localize the cause. "
                    f"Numeric-only accuracy is {_fmt(o.get('numeric_accuracy'))} — if it far exceeds "
                    "answer_accuracy the gap is a scoring artifact, not the RAG.")
    dr = o.get("degraded_rate")
    if dr is not None and _isnum(dr) and float(dr) > 0:
        recs.append(f"Degraded-mode incidence is {_fmt(dr)} (dense_used {_fmt(o.get('dense_used_rate'))}, "
                    f"rerank_used {_fmt(o.get('rerank_used_rate'))}): a retrieval lane fell back during the run "
                    "(embed/rerank unreachable) — results are NOT a clean measurement; re-run with the full stack up.")
    if breakdown.get("Parser failure"):
        recs.append(f"{breakdown['Parser failure']} question(s) trace to Parser failures — some documents failed "
                    "to ingest. Check `ingest_manifest.csv` for status=failed and the sidecar logs.")
    if breakdown.get("No relevant chunk retrieved"):
        recs.append(f"{breakdown['No relevant chunk retrieved']} question(s) retrieved no relevant chunk at all — "
                    "an indexing/coverage gap rather than ranking; verify those docs indexed.")
    if breakdown.get("Hallucination"):
        recs.append(f"{breakdown['Hallucination']} likely hallucination(s) (substantive answer, no citation, low "
                    "F1) — the abstention/grounding gate could be tightened.")
    p95 = o.get("p95_total_latency_ms")
    if p95 is not None and _isnum(p95) and float(p95) > p95_ceiling:
        recs.append(f"P95 total latency is high ({_fmt(p95)} ms > {p95_ceiling:.0f}): use `retrieval_only` mode "
                    "for large sweeps, or profile generation latency.")
    if not recs:
        recs.append("All headline metrics are within the configured healthy ranges — no critical issues flagged.")
    return recs


# ─────────────────────────────── rendering ──────────────────────────────────
def _fmt(v: Any) -> str:
    if v is None or v == "":
        return "—"
    if isinstance(v, float):
        return f"{v:.4f}" if abs(v) < 100 else f"{v:.1f}"
    return str(v)


def _scope_table(scopes: dict[str, Any], metric_names: list[str]) -> str:
    order = ["overall"] + sorted(k for k in scopes if k != "overall")
    out = "| metric | " + " | ".join(order) + " |\n|" + "---|" * (len(order) + 1) + "\n"
    for m in metric_names:
        if not any(scopes.get(s, {}).get(m) is not None for s in order):
            continue
        out += f"| {m} | " + " | ".join(_fmt(scopes.get(s, {}).get(m)) for s in order) + " |\n"
    return out


def _rows_table(rows: list[dict[str, Any]], cols: list[tuple[str, str]]) -> str:
    if not rows:
        return "_none_\n"
    out = "| " + " | ".join(label for label, _ in cols) + " |\n|" + "---|" * len(cols) + "\n"
    for r in rows:
        out += "| " + " | ".join(str(r.get(key, "")).replace("|", "\\|").replace("\n", " ") for _, key in cols) + " |\n"
    return out


def render_markdown(report, results_rows, doc_metrics, failures, chunk_stats, charts, cfg) -> str:
    scopes = report["scopes"]
    L: list[str] = []
    L.append("# SHINRAI RAG — Evaluation Report")
    L.append(f"\n_Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')} · "
             f"mode `{cfg.get('evaluation.mode')}` · retrieval via `{cfg.get('shinrai.retrieval.via')}`_\n")

    L.append("## 1. Executive Summary\n")
    L += exec_summary(report, failures, cfg)

    L.append("\n## 2. Dataset Summary\n")
    counts = scopes.get("overall", {}).get("counts", {})
    L.append(f"- Questions: **{counts.get('n', 0)}** (with gold answer: {counts.get('n_answer', 0)}, "
             f"with retrieval ground-truth: {counts.get('n_retrieval', 0)})")
    L.append(f"- Datasets: {', '.join(s for s in scopes if s != 'overall') or '—'}")
    L.append(f"- Documents evaluated: {len(doc_metrics)}")

    L.append("\n## 3. Overall Metrics\n")
    L.append("**Answer**\n")
    L.append(_scope_table({"overall": scopes.get("overall", {})}, _ANSWER_METRICS))
    L.append("\n**Retrieval**\n")
    L.append(_scope_table({"overall": scopes.get("overall", {})}, _RETRIEVAL_METRICS))

    L.append("\n## 4. Metrics per Dataset\n")
    L.append("**Answer**\n")
    L.append(_scope_table(scopes, _ANSWER_METRICS))
    if "answer" in charts:
        L.append("\n![Answer quality](charts/answer.png)\n")
    L.append("\n**Retrieval**\n")
    L.append(_scope_table(scopes, _RETRIEVAL_METRICS))
    if "retrieval" in charts:
        L.append("\n![Retrieval quality](charts/retrieval.png)\n")

    if any(scopes.get(s, {}).get(m) is not None for s in scopes for m in _HEALTH_METRICS):
        L.append("\n**Retrieval health (lane usage — degraded mode)**\n")
        L.append(_scope_table(scopes, _HEALTH_METRICS))
        L.append("\n_`dense_used_rate`/`rerank_used_rate` = fraction of queries where that "
                 "lane fired; `degraded_rate` = a lane silently fell back (embed/rerank down); "
                 "`abstain_rate` = honest no-evidence responses._\n")

    L.append("\n## 5. Metrics per Document\n")
    if doc_metrics:
        primary_k = report.get("config", {}).get("primary_k", 5)
        cap = int(cfg.get("evaluation.report.max_document_rows", 100))
        shown = doc_metrics[:cap]
        L.append(_rows_table(shown, [
            ("document", "document"), ("dataset", "dataset"), ("n", "n_questions"),
            ("accuracy", "answer_accuracy"), (f"recall@{primary_k}", f"recall@{primary_k}"),
            ("latency_ms", "avg_total_latency_ms"), ("citation_acc", "citation_accuracy"),
        ]))
        if len(doc_metrics) > cap:
            L.append(f"\n_(showing {cap} of {len(doc_metrics)} documents — see document_metrics.csv)_\n")
    else:
        L.append("_document_metrics.csv not found — run compute_metrics.py._\n")

    L.append("\n## 6. Latency Analysis\n")
    L.append(_scope_table(scopes, _latency_metric_names(report)))
    if "latency" in charts:
        L.append("\n![Latency](charts/latency.png)\n")

    L.append("\n## 7. Chunk Statistics\n")
    if chunk_stats:
        L.append(_rows_table(chunk_stats, [
            ("scope", "scope"), ("docs", "n_documents"), ("avg_size", "avg_chunk_size"),
            ("median_size", "median_chunk_size"), ("avg/doc", "avg_chunks_per_document"),
            ("total", "total_chunks"), ("dup_ratio", "duplicate_chunk_ratio"),
            ("avg_retrieved_len", "avg_retrieved_chunk_length"), ("overlap_chars", "avg_chunk_overlap_chars"),
        ]))
        L.append("\n_Chunk sizes / duplicates / overlap are observed via retrieved chunks; "
                 "chunk count per document is exact (ingest manifest)._\n")
    else:
        L.append("_chunk_statistics.csv not found — run compute_metrics.py (after run_evaluation)._\n")

    L.append("\n## 8. Failure Analysis\n")
    bd = failure_breakdown(failures)
    L.append(f"Total flagged failures: **{len(failures)}**\n")
    if bd:
        L.append("| category | count | share |\n|---|---|---|")
        for reason, cnt in bd.most_common():
            share = f"{cnt / len(failures) * 100:.1f}%" if failures else "—"
            L.append(f"| {reason} | {cnt} | {share} |")
        L.append("")

    # M0 status taxonomy: EVERY sample classified, with INDEX_GAP / RETRIEVAL_MISS
    # / RETRIEVAL_AMBIGUOUS split out (three different fixes) from the old single
    # "no relevant chunk" bucket.
    status_rows = _read_optional_csv(cfg, "paths.status_taxonomy_csv", default_name="status_taxonomy.csv")
    if status_rows:
        sc = Counter(r.get("status", "") for r in status_rows)
        total = len(status_rows)
        L.append(f"\n**Status taxonomy (M0)** — every sample classified ({total} total):\n")
        L.append("| status | count | share |\n|---|---|---|")
        seen = set()
        for st in _STATUS_ORDER:
            if sc.get(st):
                L.append(f"| {st} | {sc[st]} | {sc[st] / total * 100:.1f}% |")
                seen.add(st)
        for st, c in sc.items():  # any status outside the canonical order
            if st and st not in seen and c:
                L.append(f"| {st} | {c} | {c / total * 100:.1f}% |")
        L.append("")

    L.append("\n## 9. Top Improvements (best-answered)\n")
    n_succ = int(cfg.get("evaluation.report.top_n_success", 20))
    L.append(_rows_table(top_successes(results_rows, cfg, n_succ), [
        ("dataset", "dataset"), ("F1", "f1"), ("question", "question"),
        ("expected", "expected"), ("predicted", "predicted"),
    ]))

    L.append("\n## 10. Top Failures\n")
    n_fail = int(cfg.get("evaluation.report.top_n_failure", 20))
    primary_k = report.get("config", {}).get("primary_k", 5)
    # fail_sorted = sorted(failures, key=lambda f: (f.get("f1") if _isnum(f.get("f1")) else 99, f.get("reason", "")))
    # L.append(_rows_table(fail_sorted[:n_fail], [
    #     ("dataset", "dataset"), ("reason", "reason"), ("question", "question"),
    #     ("expected", "expected"), ("predicted", "predicted"), ("F1", "f1"),
    # ]))
    fail_sorted = sorted(
        failures,
        key=lambda f: (
            _safe_float(f.get("f1")),
            str(f.get("reason", ""))
        )
    )
    L.append(_rows_table(fail_sorted[:n_fail], [
        ("dataset", "dataset"), ("reason", "reason"), ("question", "question"),
        ("expected", "expected"), ("predicted", "predicted"), ("F1", "f1"),
    ]))

    L.append("\n## 11. Recommendations\n")
    for r in recommendations(report, failures, cfg):
        L.append(f"- {r}")
    L.append("")
    return "\n".join(L)


def render_html(md_report, results_rows, doc_metrics, failures, chunk_stats, charts, cfg) -> str:
    scopes = md_report["scopes"]

    def scope_html(metric_names: list[str]) -> str:
        order = ["overall"] + sorted(k for k in scopes if k != "overall")
        head = "".join(f"<th>{s}</th>" for s in order)
        body = ""
        for m in metric_names:
            if not any(scopes.get(s, {}).get(m) is not None for s in order):
                continue
            body += f"<tr><th>{m}</th>" + "".join(f"<td>{_fmt(scopes.get(s, {}).get(m))}</td>" for s in order) + "</tr>"
        return f"<table><thead><tr><th>metric</th>{head}</tr></thead><tbody>{body}</tbody></table>"

    def rows_html(rows: list[dict[str, Any]], cols: list[tuple[str, str]]) -> str:
        if not rows:
            return "<p><em>none</em></p>"
        head = "".join(f"<th>{label}</th>" for label, _ in cols)
        body = "".join("<tr>" + "".join(f"<td>{_fmt(r.get(k))}</td>" for _, k in cols) + "</tr>" for r in rows)
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    def img(key: str) -> str:
        if key not in charts:
            return ""
        return f'<img alt="{key}" src="data:image/png;base64,{base64.b64encode(charts[key]).decode()}"/>'

    from jinja2 import Template
    primary_k = md_report.get("config", {}).get("primary_k", 5)
    bd = failure_breakdown(failures)
    return Template(_HTML_TEMPLATE).render(
        generated=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        mode=cfg.get("evaluation.mode"), via=cfg.get("shinrai.retrieval.via"),
        summary=exec_summary(md_report, failures, cfg),
        counts=scopes.get("overall", {}).get("counts", {}),
        datasets=", ".join(s for s in scopes if s != "overall") or "—",
        answer_table=scope_html(_ANSWER_METRICS), answer_img=img("answer"),
        retrieval_table=scope_html(_RETRIEVAL_METRICS), retrieval_img=img("retrieval"),
        health_table=scope_html(_HEALTH_METRICS),
        has_health=any(scopes.get(s, {}).get(m) is not None for s in scopes for m in _HEALTH_METRICS),
        latency_table=scope_html(_latency_metric_names(md_report)), latency_img=img("latency"),
        doc_table=rows_html(doc_metrics[: int(cfg.get("evaluation.report.max_document_rows", 100))], [
            ("document", "document"), ("dataset", "dataset"), ("n", "n_questions"),
            ("accuracy", "answer_accuracy"), (f"recall@{primary_k}", f"recall@{primary_k}"),
            ("latency_ms", "avg_total_latency_ms"), ("citation", "citation_accuracy")]),
        chunk_table=rows_html(chunk_stats, [
            ("scope", "scope"), ("docs", "n_documents"), ("avg_size", "avg_chunk_size"),
            ("median_size", "median_chunk_size"), ("avg/doc", "avg_chunks_per_document"),
            ("dup_ratio", "duplicate_chunk_ratio"), ("overlap", "avg_chunk_overlap_chars")]),
        breakdown=[(k, v, f"{v/len(failures)*100:.1f}%" if failures else "—") for k, v in bd.most_common()],
        n_failures=len(failures),
        success=rows_html(top_successes(results_rows, cfg, int(cfg.get("evaluation.report.top_n_success", 20))), [
            ("dataset", "dataset"), ("F1", "f1"), ("question", "question"),
            ("expected", "expected"), ("predicted", "predicted")]),
        # failures=rows_html(sorted(failures, key=lambda f: (f.get("f1") if _isnum(f.get("f1")) else 99))[
        #     : int(cfg.get("evaluation.report.top_n_failure", 20))], [
        #     ("dataset", "dataset"), ("reason", "reason"), ("question", "question"),
        #     ("expected", "expected"), ("predicted", "predicted")]),
        failures=rows_html(
            sorted(
            failures,
                key=lambda f: (
                _safe_float(f.get("f1")),
                str(f.get("reason", ""))
            )
        )[: int(cfg.get("evaluation.report.top_n_failure", 20))],
        [
            ("dataset", "dataset"),
            ("reason", "reason"),
            ("question", "question"),
            ("expected", "expected"),
            ("predicted", "predicted"),
            ("F1", "f1"),
        ],  
    ),
        recommendations=recommendations(md_report, failures, cfg),
    )


_HTML_TEMPLATE = """<!doctype html><html><head><meta charset="utf-8">
<title>SHINRAI RAG Evaluation Report</title><style>
 body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;margin:2rem auto;max-width:1050px;color:#1a1a1a;line-height:1.5}
 h1{border-bottom:3px solid #2b6cb0;padding-bottom:.3rem} h2{margin-top:2rem;color:#2b6cb0}
 table{border-collapse:collapse;width:100%;margin:1rem 0;font-size:.85rem}
 th,td{border:1px solid #ddd;padding:.35rem .55rem;text-align:left} thead th{background:#f0f5fb} tbody th{background:#fafafa}
 img{max-width:100%;height:auto;margin:1rem 0;border:1px solid #eee;border-radius:6px} code{background:#f0f0f0;padding:.1rem .3rem;border-radius:3px}
 .meta{color:#666;font-size:.9rem} ul{margin:.5rem 0}
</style></head><body>
<h1>SHINRAI RAG — Evaluation Report</h1>
<p class="meta">Generated {{generated}} · mode <code>{{mode}}</code> · retrieval via <code>{{via}}</code></p>
<h2>1. Executive Summary</h2><ul>{% for s in summary %}<li>{{s}}</li>{% endfor %}</ul>
<h2>2. Dataset Summary</h2><p>Questions: <b>{{counts.get('n',0)}}</b> (gold: {{counts.get('n_answer',0)}}, retrieval GT: {{counts.get('n_retrieval',0)}})<br>Datasets: {{datasets}}</p>
<h2>3–4. Metrics (overall + per dataset)</h2><h3>Answer</h3>{{answer_table}}{{answer_img|safe}}<h3>Retrieval</h3>{{retrieval_table}}{{retrieval_img|safe}}{% if has_health %}<h3>Retrieval health (degraded mode)</h3>{{health_table}}{% endif %}
<h2>5. Metrics per Document</h2>{{doc_table}}
<h2>6. Latency Analysis</h2>{{latency_table}}{{latency_img|safe}}
<h2>7. Chunk Statistics</h2>{{chunk_table}}
<h2>8. Failure Analysis</h2><p>Total flagged: <b>{{n_failures}}</b></p>
<table><thead><tr><th>category</th><th>count</th><th>share</th></tr></thead><tbody>
{% for k,v,pct in breakdown %}<tr><td>{{k}}</td><td>{{v}}</td><td>{{pct}}</td></tr>{% endfor %}</tbody></table>
<h2>9. Top Improvements</h2>{{success}}
<h2>10. Top Failures</h2>{{failures}}
<h2>11. Recommendations</h2><ul>{% for r in recommendations %}<li>{{r}}</li>{% endfor %}</ul>
</body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate the evaluation report.")
    ap.add_argument("--config", default=None)
    args = ap.parse_args()
    cfg = load_config(args.config)
    log = setup_logging(cfg, "generate_report")

    metrics_path = cfg.path("paths.metrics_json")
    if not metrics_path.exists():
        log.error("metrics.json not found — run compute_metrics.py first")
        return 1
    report = json.loads(metrics_path.read_text(encoding="utf-8"))
    results_rows = _read_csv(cfg.path("paths.results_csv"))
    doc_metrics = _read_csv(cfg.path("paths.document_metrics_csv"))
    failures = _read_csv(cfg.path("paths.failure_analysis_csv"))
    chunk_stats = _read_csv(cfg.path("paths.chunk_statistics_csv"))
    ocr_rows = _read_csv(cfg.path("paths.ocr_report_csv"))
    manifest_rows = _read_csv(cfg.path("paths.ingest_manifest"))
    ab_rows = _read_optional_csv(cfg, "paths.ab_comparison_csv", default_name="ab_comparison.csv")

    reports_dir = cfg.path("paths.reports_dir")
    reports_dir.mkdir(parents=True, exist_ok=True)
    charts = build_charts(report, reports_dir / "charts")

    ja_md = render_japanese_report(
        report, results_rows, doc_metrics, failures, chunk_stats,
        ocr_rows, manifest_rows, ab_rows or None, cfg, charts,
    )
    ja_name = str(cfg.get("evaluation.report.japanese_filename", "evaluation_report_ja.md"))
    (reports_dir / ja_name).write_text(ja_md, encoding="utf-8")

    md = render_markdown(report, results_rows, doc_metrics, failures, chunk_stats, charts, cfg)
    (reports_dir / "report.md").write_text(md, encoding="utf-8")
    try:
        html = render_html(report, results_rows, doc_metrics, failures, chunk_stats, charts, cfg)
        (reports_dir / "report.html").write_text(html, encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 — MD still produced even if Jinja2 missing
        log.warning("HTML report skipped (%s); markdown report written", exc)

    log.info("report written → %s (%s, report.md, report.html, charts/)",
             reports_dir, ja_name)
    if not charts:
        log.info("charts skipped (matplotlib not installed) — tables still complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
