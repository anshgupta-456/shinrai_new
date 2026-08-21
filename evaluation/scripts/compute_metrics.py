"""compute_metrics.py — turn results.csv into metrics.{csv,json}.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

A PURE function of outputs/results.csv (+ config thresholds) — it makes no
network calls. Metrics, overall and per-dataset:

  Answer     : Exact Match · token-F1 · Answer Accuracy (numeric match, gold
               span in prediction, or F1≥threshold) · Semantic Similarity
               (optional, embedding cosine)
  Retrieval  : Recall@5 · Recall@10 · Precision@5 · MRR · Hit Rate
               (document-level: chunks aggregated to their document_id)
  Citation   : Citation Accuracy (a cited document is a relevant document)
  Latency    : avg retrieval / generation / total · P95 total (ms)

Run:  python evaluation/scripts/compute_metrics.py
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from utils import (
    Config,
    _as_bool,
    clean_prediction,
    load_config,
    gold_paraphrase_in_pred,
    gold_span_in_pred,
    normalize_answer,
    numeric_match,
    setup_logging,
    tokenize_for_f1,
)


# ─────────────────────────── answer metrics ─────────────────────────────────
def exact_match(pred: str, gold: str, normalize: bool) -> float:
    if normalize:
        return 1.0 if normalize_answer(pred) == normalize_answer(gold) else 0.0
    return 1.0 if pred.strip() == gold.strip() else 0.0


def score_answer(
    pred: str,
    gold: str,
    f1_threshold: float,
    *,
    numeric_tolerant: bool = True,
    rel_tol: float = 0.01,
    abs_tol: float = 0.5,
    span_containment: bool = True,
) -> dict[str, Any]:
    """The ONE answer-scoring authority (used by metrics AND failure analysis so
    they never disagree). Cleans leaked scaffolding, then decides accuracy:
      * numeric gold → numeric match drives it (word overlap can't rescue a wrong
        number, nor sink a right one buried in prose);
      * non-numeric gold → gold span contained in the prediction (cited sentence
        around a short extractive span), else a long-gold content-word restatement,
        else token-F1 ≥ threshold.
    Returns {pred_clean, f1, em_norm, numeric (True|False|None), accurate}."""
    pred_clean = clean_prediction(pred)
    f1 = token_f1(pred_clean, gold)
    num = numeric_match(pred_clean, gold, rel_tol, abs_tol) if numeric_tolerant else None
    if num is not None:
        accurate = bool(num)
    elif span_containment and gold_span_in_pred(pred_clean, gold):
        accurate = True
    elif span_containment and gold_paraphrase_in_pred(pred_clean, gold):
        accurate = True
    else:
        accurate = f1 >= f1_threshold
    return {
        "pred_clean": pred_clean,
        "f1": f1,
        "em_norm": exact_match(pred_clean, gold, True),
        "numeric": num,
        "accurate": accurate,
    }


def token_f1(pred: str, gold: str) -> float:
    p, g = tokenize_for_f1(pred), tokenize_for_f1(gold)
    if not p and not g:
        return 1.0
    if not p or not g:
        return 0.0
    common: dict[str, int] = defaultdict(int)
    gp: dict[str, int] = defaultdict(int)
    for t in p:
        gp[t] += 1
    gg: dict[str, int] = defaultdict(int)
    for t in g:
        gg[t] += 1
    overlap = sum(min(gp[t], gg[t]) for t in gp if t in gg)
    if overlap == 0:
        return 0.0
    precision = overlap / len(p)
    recall = overlap / len(g)
    return 2 * precision * recall / (precision + recall)


# ─────────────────────────── retrieval metrics ──────────────────────────────
def _split(field: str) -> list[str]:
    return [x for x in (field or "").split("|") if x != ""]


def _gold_chunk_ids(question_row: dict | None) -> set[str]:
    """Chunk-level gold from a probe question's ``metadata`` JSON, or empty.

    Tolerant by design: a malformed or absent metadata blob yields no chunk gold,
    so the document-level metrics are computed exactly as before rather than the
    whole run failing on one bad row.
    """
    if not question_row:
        return set()
    raw = (question_row.get("metadata") or "").strip()
    if not raw:
        return set()
    try:
        meta = json.loads(raw)
    except (ValueError, TypeError):
        return set()
    ids = meta.get("gold_chunk_ids") if isinstance(meta, dict) else None
    return {str(x) for x in ids if str(x).strip()} if isinstance(ids, list) else set()


def ranked_docs(retrieved_document_ids: str) -> list[str]:
    """Chunk-level document_ids (rank order) → unique docs, first occurrence."""
    seen: set[str] = set()
    out: list[str] = []
    for d in _split(retrieved_document_ids):
        if d and d not in seen:
            seen.add(d)
            out.append(d)
    return out


def recall_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    if not relevant:
        return float("nan")
    hit = len(set(ranked[:k]) & relevant)
    return hit / len(relevant)


def precision_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    if k <= 0:
        return float("nan")
    return len(set(ranked[:k]) & relevant) / k


def reciprocal_rank(ranked: list[str], relevant: set[str]) -> float:
    for i, d in enumerate(ranked, start=1):
        if d in relevant:
            return 1.0 / i
    return 0.0


def hit_rate(ranked: list[str], relevant: set[str], k: int) -> float:
    return 1.0 if set(ranked[:k]) & relevant else 0.0


# ─────────────────────────── semantic similarity ────────────────────────────
def build_semantic_scorer(model_name: str, log):
    """Return f(pred, gold)->cosine, or None when disabled/unavailable."""
    if not model_name:
        return None
    try:
        from sentence_transformers import SentenceTransformer, util  # type: ignore
    except Exception as exc:  # noqa: BLE001
        log.warning("semantic similarity disabled (sentence-transformers not installed): %s", exc)
        return None
    log.info("loading semantic model %s …", model_name)
    model = SentenceTransformer(model_name)

    def score(pred: str, gold: str) -> float:
        if not pred.strip() or not gold.strip():
            return 0.0
        emb = model.encode([pred, gold], convert_to_tensor=True, normalize_embeddings=True)
        return float(util.cos_sim(emb[0], emb[1]).item())

    return score


# ──────────────────────────────── aggregation ───────────────────────────────
def _mean(xs: list[float]) -> float | None:
    xs = [x for x in xs if x == x]  # drop NaN
    return round(statistics.fmean(xs), 4) if xs else None


def _p95(xs: list[float]) -> float | None:
    return _pct(xs, 95)


def _pct(xs: list[float], p: float) -> float | None:
    xs = sorted(x for x in xs if x is not None and x == x)
    if not xs:
        return None
    idx = min(len(xs) - 1, int(round((p / 100.0) * (len(xs) - 1))))
    return round(xs[idx], 2)


def _load_questions_map(cfg: Config) -> dict[str, dict]:
    """question_id -> the FULL question row, for chunk-level gold.

    Deliberately not ``analysis.load_questions_map``: that one projects each row
    down to {document, dataset, relevant_doc_ids} and drops ``metadata``, which is
    exactly where the probe corpus carries its gold chunk ids. Reading the CSV
    directly keeps every column.

    Never fatal: a missing or unreadable questions file simply means no chunk
    metrics, leaving document-level scoring untouched.
    """
    try:
        path = cfg.path("paths.questions_csv")
        with path.open(encoding="utf-8") as fh:
            return {r["question_id"]: r for r in csv.DictReader(fh) if r.get("question_id")}
    except Exception:  # noqa: BLE001
        return {}


def compute(rows: list[dict[str, Any]], cfg: Config, log) -> dict[str, Any]:
    normalize = bool(cfg.get("evaluation.answer.normalize_exact_match", True))
    f1_threshold = float(cfg.get("evaluation.answer.accuracy_f1_threshold", 0.5))
    numeric_tolerant = bool(cfg.get("evaluation.answer.numeric_tolerant", True))
    span_containment = bool(cfg.get("evaluation.answer.span_containment", True))
    rel_tol = float(cfg.get("evaluation.answer.numeric_rel_tol", 0.01))
    abs_tol = float(cfg.get("evaluation.answer.numeric_abs_tol", 0.5))
    k_values = cfg.get("evaluation.retrieval_scoring.k_values", [5, 10])
    primary_k = int(cfg.get("evaluation.retrieval_scoring.primary_k", 5))
    percentiles = cfg.get("evaluation.latency.percentiles", [50, 95, 99])
    questions_map = _load_questions_map(cfg)
    semantic = build_semantic_scorer(str(cfg.get("evaluation.answer.semantic_model", "")), log)

    # accumulate per scope: "overall" + each dataset
    acc: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for r in rows:
        scopes = ["overall", r.get("dataset", "unknown")]
        gold = r.get("expected_answer", "") or ""
        pred = r.get("predicted_answer", "") or ""
        relevant = set(_split(r.get("relevant_file_ids", "")))
        ranked = ranked_docs(r.get("retrieved_document_ids", ""))
        cite_docs = set(_split(r.get("citation_document_ids", "")))
        # CHUNK-LEVEL gold, when the question carries it (make_retrieval_probe.py).
        # Document-level relevance saturates on a corpus where every question names
        # its source document — the W0.5 baseline measured Recall@5 = 1.0000, which
        # left W1.1/W1.3 unmeasurable. Chunk gold restores headroom AND lifts the
        # precision@5 ceiling above 1/k by allowing several gold chunks per question.
        # Absent -> nothing is emitted and document-level behaviour is unchanged.
        gold_chunks = _gold_chunk_ids(questions_map.get(r.get("question_id", "")))
        ranked_chunks = _split(r.get("retrieved_chunk_ids", ""))

        for s in scopes:
            counts[s]["n"] += 1
            # degraded-mode observability (M0): which retrieval lanes fired. The
            # raw flags are already in results.csv — we roll them into rates so a
            # silent FTS-only / no-rerank run is visible in the report, not buried.
            du = _as_bool(r.get("dense_used"))
            ru = _as_bool(r.get("rerank_used"))
            ab = _as_bool(r.get("abstained"))
            if du is not None:
                acc[s]["dense_used_rate"].append(1.0 if du else 0.0)
            if ru is not None:
                acc[s]["rerank_used_rate"].append(1.0 if ru else 0.0)
            if ab is not None:
                acc[s]["abstain_rate"].append(1.0 if ab else 0.0)
            if du is not None or ru is not None:
                degraded = (du is False) or (ru is False)  # a lane fell back
                acc[s]["degraded_rate"].append(1.0 if degraded else 0.0)
            # answer metrics only when a gold answer exists (BEIR has none)
            if gold.strip():
                counts[s]["n_answer"] += 1
                sc = score_answer(
                    pred, gold, f1_threshold,
                    numeric_tolerant=numeric_tolerant, rel_tol=rel_tol, abs_tol=abs_tol,
                    span_containment=span_containment,
                )
                acc[s]["exact_match"].append(
                    sc["em_norm"] if normalize else exact_match(sc["pred_clean"], gold, False)
                )
                acc[s]["token_f1"].append(sc["f1"])
                acc[s]["answer_accuracy"].append(1.0 if sc["accurate"] else 0.0)
                # numeric_accuracy is scoped to numeric-gold questions only, so a
                # low value localizes "wrong number" vs the string-F1 artifact.
                if sc["numeric"] is not None:
                    counts[s]["n_numeric"] += 1
                    acc[s]["numeric_accuracy"].append(1.0 if sc["numeric"] else 0.0)
                if semantic is not None:
                    acc[s]["semantic_similarity"].append(semantic(sc["pred_clean"], gold))
            # retrieval metrics only when we know the relevant file_ids
            if relevant:
                counts[s]["n_retrieval"] += 1
                for k in k_values:
                    acc[s][f"recall@{k}"].append(recall_at_k(ranked, relevant, k))
                acc[s][f"precision@{primary_k}"].append(precision_at_k(ranked, relevant, primary_k))
                acc[s]["mrr"].append(reciprocal_rank(ranked, relevant))
                acc[s]["hit_rate"].append(hit_rate(ranked, relevant, primary_k))
                if cite_docs:
                    counts[s]["n_citation"] += 1
                    acc[s]["citation_accuracy"].append(1.0 if (cite_docs & relevant) else 0.0)
            # chunk-level retrieval — reported ALONGSIDE the document-level figures,
            # never replacing them, so the two are directly comparable in one report.
            if gold_chunks and ranked_chunks:
                counts[s]["n_chunk_retrieval"] += 1
                for k in k_values:
                    acc[s][f"chunk_recall@{k}"].append(
                        recall_at_k(ranked_chunks, gold_chunks, k))
                acc[s][f"chunk_precision@{primary_k}"].append(
                    precision_at_k(ranked_chunks, gold_chunks, primary_k))
                acc[s]["chunk_mrr"].append(reciprocal_rank(ranked_chunks, gold_chunks))
                acc[s]["chunk_hit_rate"].append(hit_rate(ranked_chunks, gold_chunks, primary_k))
                acc[s]["n_gold_chunks"].append(float(len(gold_chunks)))
            # latency
            for key, col in (
                ("avg_retrieval_latency_ms", "retrieval_latency_ms"),
                ("avg_generation_latency_ms", "generation_latency_ms"),
                ("avg_total_latency_ms", "total_latency_ms"),
            ):
                v = _num(r.get(col))
                if v is not None:
                    acc[s][key].append(v)
    out: dict[str, Any] = {"scopes": {}, "config": {
        "f1_threshold": f1_threshold, "k_values": k_values, "primary_k": primary_k,
        "percentiles": percentiles, "semantic_enabled": semantic is not None,
        "numeric_tolerant": numeric_tolerant, "numeric_rel_tol": rel_tol,
        "numeric_abs_tol": abs_tol, "span_containment": span_containment,
    }}
    for s, metrics in acc.items():
        m: dict[str, Any] = {}
        for name, xs in metrics.items():
            m[name] = _mean(xs)
        # latency breakdown (improvement #5): P50/P95/P99 for each phase.
        for fam, col in (("retrieval", "avg_retrieval_latency_ms"),
                         ("generation", "avg_generation_latency_ms"),
                         ("total", "avg_total_latency_ms")):
            xs = metrics.get(col, [])
            for p in percentiles:
                m[f"{fam}_latency_p{p}_ms"] = _pct(xs, p)
        m["p95_total_latency_ms"] = _pct(metrics.get("avg_total_latency_ms", []), 95)  # back-compat
        m["counts"] = dict(counts[s])
        out["scopes"][s] = m
    return out


def _num(v: Any) -> float | None:
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


# ──────────────────────────────── output ────────────────────────────────────
_METRIC_ORDER = [
    "exact_match", "token_f1", "answer_accuracy", "numeric_accuracy", "semantic_similarity",
    "recall@5", "recall@10", "precision@5", "mrr", "hit_rate", "citation_accuracy",
    "dense_used_rate", "rerank_used_rate", "degraded_rate", "abstain_rate",
    "avg_retrieval_latency_ms", "avg_generation_latency_ms", "avg_total_latency_ms",
    "p95_total_latency_ms",
]


def write_outputs(cfg: Config, report: dict[str, Any], log) -> None:
    jpath = cfg.path("paths.metrics_json")
    jpath.parent.mkdir(parents=True, exist_ok=True)
    jpath.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    cpath = cfg.path("paths.metrics_csv")
    scopes = report["scopes"]
    cols = ["scope", "n", "n_answer", "n_retrieval"] + _METRIC_ORDER
    with cpath.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for scope in ["overall"] + sorted(k for k in scopes if k != "overall"):
            m = scopes[scope]
            counts = m.get("counts", {})
            row = [scope, counts.get("n", 0), counts.get("n_answer", 0), counts.get("n_retrieval", 0)]
            row += [m.get(k, "") if m.get(k) is not None else "" for k in _METRIC_ORDER]
            w.writerow(row)
    log.info("wrote metrics → %s and %s", cpath, jpath)


def write_analysis_outputs(cfg: Config, rows: list[dict[str, Any]], log) -> None:
    """Additive artifacts (improvement pass): per-document metrics, failure
    analysis, chunk statistics. `analysis` is imported lazily to avoid the
    import cycle (it imports this module's metric primitives)."""
    import analysis  # noqa: PLC0415 — lazy on purpose

    primary_k = int(cfg.get("evaluation.retrieval_scoring.primary_k", 5))
    f1_threshold = float(cfg.get("evaluation.answer.accuracy_f1_threshold", 0.5))
    hall = float(cfg.get("evaluation.failure_analysis.hallucination_max_f1", 0.2))
    normalize_dupes = bool(cfg.get("evaluation.chunk_analysis.normalize_duplicates", True))
    numeric_tolerant = bool(cfg.get("evaluation.answer.numeric_tolerant", True))
    span_containment = bool(cfg.get("evaluation.answer.span_containment", True))
    rel_tol = float(cfg.get("evaluation.answer.numeric_rel_tol", 0.01))
    abs_tol = float(cfg.get("evaluation.answer.numeric_abs_tol", 0.5))
    scorer = {
        "numeric_tolerant": numeric_tolerant,
        "rel_tol": rel_tol,
        "abs_tol": abs_tol,
        "span_containment": span_containment,
    }

    questions_map = analysis.load_questions_map(cfg.path("paths.questions_csv"))
    manifest_map = analysis.load_manifest_map(cfg.path("paths.ingest_manifest"))

    docs = analysis.per_document_metrics(rows, questions_map, manifest_map, primary_k, f1_threshold, **scorer)
    analysis.write_csv(
        cfg.path("paths.document_metrics_csv"), docs,
        ["document", "dataset", "file_id", "chunks_indexed", "n_questions",
         "answer_accuracy", f"recall@{primary_k}", "avg_total_latency_ms", "citation_accuracy"],
    )
    fails = analysis.classify_failures(rows, questions_map, manifest_map, primary_k, f1_threshold, hall, **scorer)
    analysis.write_csv(
        cfg.path("paths.failure_analysis_csv"), fails,
        ["question_id", "dataset", "document", "reason", "question", "expected",
         "predicted", "f1", f"hit@{primary_k}", "error"],
    )
    n_stats = 0
    if bool(cfg.get("evaluation.chunk_analysis.enabled", True)):
        debug_rows = analysis.load_debug_rows(cfg.path("paths.retrieval_debug_csv"))
        q_dataset = {r.get("question_id"): r.get("dataset", "") for r in rows}
        stats = analysis.chunk_statistics(debug_rows, manifest_map, q_dataset, normalize_dupes)
        analysis.write_csv(
            cfg.path("paths.chunk_statistics_csv"), stats,
            ["scope", "n_documents", "n_distinct_retrieved_chunks", "avg_chunk_size",
             "median_chunk_size", "avg_chunks_per_document", "median_chunks_per_document",
             "total_chunks", "duplicate_chunk_ratio", "avg_retrieved_chunk_length",
             "avg_chunk_overlap_chars"],
        )
        n_stats = len(stats)

    # Status taxonomy (M0): assign EVERY sample exactly one status + an append-only
    # JSONL log, so a run's failures are diagnosable — critically, INDEX_GAP vs
    # RETRIEVAL_MISS vs RETRIEVAL_AMBIGUOUS (three different fixes) instead of one
    # "no relevant chunk" bucket. Paths fall back to outputs_dir if unconfigured.
    import status_taxonomy as stx  # noqa: PLC0415 — lazy, mirrors `analysis`

    def _out(dotted: str, default_name: str):
        return cfg.path(dotted) if cfg.get(dotted) else (cfg.path("paths.outputs_dir") / default_name)

    debug_rows_st = analysis.load_debug_rows(cfg.path("paths.retrieval_debug_csv"))
    fidx = stx.fileid_indexed_map(manifest_map)
    dup = stx.dup_signals(debug_rows_st)
    status_rows: list[dict[str, Any]] = []
    status_counts: dict[str, int] = defaultdict(int)
    for r in rows:
        sig = analysis.question_signals(r, primary_k, f1_threshold, **scorer)
        st = stx.classify_status(r, sig, fidx, dup.get(r.get("question_id", ""), False))
        status_counts[st] += 1
        status_rows.append({
            "question_id": r.get("question_id", ""),
            "dataset": r.get("dataset", ""),
            "status": st,
            "f1": round(sig["f1"], 3) if sig["f1"] is not None else "",
            f"hit@{primary_k}": sig["hit_primary"] if sig["hit_primary"] is not None else "",
            "dense_used": r.get("dense_used", ""),
            "rerank_used": r.get("rerank_used", ""),
            "error": (sig["error"] or "")[:200],
        })
    analysis.write_csv(
        _out("paths.status_taxonomy_csv", "status_taxonomy.csv"), status_rows,
        ["question_id", "dataset", "status", "f1", f"hit@{primary_k}",
         "dense_used", "rerank_used", "error"],
    )
    jpath = _out("paths.status_log_jsonl", "status_log.jsonl")
    jpath.parent.mkdir(parents=True, exist_ok=True)
    with jpath.open("a", encoding="utf-8") as fh:  # append-only structured log
        for sr in status_rows:
            fh.write(json.dumps(sr, ensure_ascii=False) + "\n")

    log.info("wrote document_metrics (%d docs), failure_analysis (%d), chunk_statistics (%d scopes)",
             len(docs), len(fails), n_stats)
    log.info("status taxonomy (%d classified): %s", len(status_rows),
             " ".join(f"{k}={status_counts[k]}" for k in stx.ALL if status_counts.get(k)))


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute metrics from results.csv.")
    ap.add_argument("--config", default=None)
    args = ap.parse_args()
    cfg = load_config(args.config)
    log = setup_logging(cfg, "compute_metrics")

    results_path = cfg.path("paths.results_csv")
    if not results_path.exists():
        log.error("results.csv not found — run run_evaluation.py first")
        return 1
    with results_path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        log.error("results.csv is empty")
        return 1

    report = compute(rows, cfg, log)
    write_outputs(cfg, report, log)
    write_analysis_outputs(cfg, rows, log)

    overall = report["scopes"].get("overall", {})
    log.info(
        "overall: EM=%s F1=%s acc=%s | recall@5=%s mrr=%s hit=%s | cite=%s | p95=%sms",
        overall.get("exact_match"), overall.get("token_f1"), overall.get("answer_accuracy"),
        overall.get("recall@5"), overall.get("mrr"), overall.get("hit_rate"),
        overall.get("citation_accuracy"), overall.get("p95_total_latency_ms"),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
