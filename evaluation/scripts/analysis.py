"""analysis.py — additive analysis over the eval outputs (improvement pass).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Pure, network-free functions that turn results.csv / retrieval_debug.csv /
ingest_manifest.csv / questions.csv into the richer artifacts:

  * per_document_metrics   → document_metrics.csv   (accuracy · recall · latency ·
                             citation accuracy, grouped by document)
  * classify_failures      → failure_analysis.csv   (every failed question tagged:
                             Timeout · Parser failure · No relevant chunk retrieved ·
                             Wrong retrieval · Wrong citation · Hallucination ·
                             Wrong answer · Unknown)
  * chunk_statistics        → chunk_statistics.csv   (chunk sizes, counts/doc,
                             duplicate ratio, retrieved length, overlap)
  * latency_percentiles     → p50/p95/p99 for any latency series

Imported by compute_metrics.py (lazily) and generate_report.py. It reuses the
metric primitives from compute_metrics so nothing is duplicated.
"""
from __future__ import annotations

import ast
import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

from compute_metrics import (
    _num,
    _split,
    hit_rate,
    ranked_docs,
    recall_at_k,
    reciprocal_rank,
    score_answer,
)

# Failure categories (the fixed taxonomy required by the spec).
FAILURE_TIMEOUT = "Timeout"
FAILURE_PARSER = "Parser failure"
FAILURE_NO_CHUNK = "No relevant chunk retrieved"
FAILURE_WRONG_RETRIEVAL = "Wrong retrieval"
FAILURE_WRONG_CITATION = "Wrong citation"
FAILURE_HALLUCINATION = "Hallucination"
FAILURE_WRONG_ANSWER = "Wrong answer"
FAILURE_UNKNOWN = "Unknown"


# ────────────────────────────── shared loaders ──────────────────────────────
def _parse_meta(raw: str) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        try:
            return ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            return {}


def load_questions_map(path: Path) -> dict[str, dict[str, Any]]:
    """question_id → {document, dataset, relevant_doc_ids}."""
    out: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return out
    with path.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            meta = _parse_meta(r.get("metadata", ""))
            out[r["question_id"]] = {
                "document": r.get("document", ""),
                "dataset": r.get("dataset", ""),
                "relevant_doc_ids": meta.get("relevant_doc_ids") or ([r["document"]] if r.get("document") else []),
            }
    return out


def load_manifest_map(path: Path) -> dict[str, dict[str, Any]]:
    """dataset_doc_id → {file_id, status, dataset, chunks_indexed}."""
    out: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return out
    with path.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            out[r["dataset_doc_id"]] = {
                "file_id": r.get("file_id") or "",
                "status": r.get("status", ""),
                "dataset": r.get("dataset", ""),
                "chunks_indexed": int(r.get("chunks_indexed") or 0),
            }
    return out


def load_debug_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# ─────────────────────────── per-question signals ───────────────────────────
def question_signals(
    row: dict[str, Any],
    primary_k: int,
    f1_threshold: float,
    *,
    numeric_tolerant: bool = True,
    rel_tol: float = 0.01,
    abs_tol: float = 0.5,
    span_containment: bool = True,
) -> dict[str, Any]:
    """Everything the per-document + failure passes need, computed once. Scoring
    goes through the SAME ``score_answer`` authority as compute_metrics, so the
    failure taxonomy (and its 'Wrong answer' bucket) agrees with the headline
    answer_accuracy — including numeric tolerance and the leaked-banner strip."""
    gold = row.get("expected_answer", "") or ""
    pred_raw = row.get("predicted_answer", "") or ""
    relevant = set(_split(row.get("relevant_file_ids", "")))
    retrieved = ranked_docs(row.get("retrieved_document_ids", ""))
    cites = set(_split(row.get("citation_document_ids", "")))
    if gold.strip():
        sc = score_answer(
            pred_raw, gold, f1_threshold,
            numeric_tolerant=numeric_tolerant, rel_tol=rel_tol, abs_tol=abs_tol,
            span_containment=span_containment,
        )
        f1 = sc["f1"]
        answer_ok = sc["accurate"]
        pred = sc["pred_clean"]
    else:
        f1 = None
        answer_ok = False
        pred = pred_raw.strip()
    return {
        "gold": gold,
        "pred": pred,
        "relevant": relevant,
        "retrieved": retrieved,
        "cites": cites,
        "f1": f1,
        "answer_ok": answer_ok,
        "has_gold": bool(gold.strip()),
        "has_relevant": bool(relevant),
        "recall_primary": recall_at_k(retrieved, relevant, primary_k) if relevant else None,
        "hit_primary": hit_rate(retrieved, relevant, primary_k) if relevant else None,
        "relevant_in_retrieved": bool(relevant & set(retrieved)),
        "mrr": reciprocal_rank(retrieved, relevant) if relevant else None,
        "cite_hit": (1.0 if (cites & relevant) else 0.0) if (cites and relevant) else None,
        "has_citation": bool(cites),
        "total_latency": _num(row.get("total_latency_ms")),
        "error": (row.get("error") or "").strip(),
    }


# ─────────────────────────── per-document metrics ────────────────────────────
def per_document_metrics(
    rows: list[dict[str, Any]],
    questions_map: dict[str, dict[str, Any]],
    manifest_map: dict[str, dict[str, Any]],
    primary_k: int,
    f1_threshold: float,
    *,
    numeric_tolerant: bool = True,
    rel_tol: float = 0.01,
    abs_tol: float = 0.5,
    span_containment: bool = True,
) -> list[dict[str, Any]]:
    """Group questions by their primary document → accuracy / recall / latency /
    citation-accuracy per document."""
    by_doc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    doc_dataset: dict[str, str] = {}
    for r in rows:
        q = questions_map.get(r.get("question_id", ""), {})
        doc = q.get("document") or "(unknown)"
        by_doc[doc].append(question_signals(
            r, primary_k, f1_threshold,
            numeric_tolerant=numeric_tolerant, rel_tol=rel_tol, abs_tol=abs_tol,
            span_containment=span_containment,
        ))
        doc_dataset.setdefault(doc, q.get("dataset", "") or r.get("dataset", ""))

    out: list[dict[str, Any]] = []
    for doc, sigs in sorted(by_doc.items()):
        answered = [s["answer_ok"] for s in sigs if s["has_gold"]]
        recalls = [s["recall_primary"] for s in sigs if s["recall_primary"] is not None]
        cites = [s["cite_hit"] for s in sigs if s["cite_hit"] is not None]
        lats = [s["total_latency"] for s in sigs if s["total_latency"] is not None]
        man = manifest_map.get(doc, {})
        out.append({
            "document": doc,
            "dataset": doc_dataset.get(doc, "") or man.get("dataset", ""),
            "file_id": man.get("file_id", ""),
            "chunks_indexed": man.get("chunks_indexed", ""),
            "n_questions": len(sigs),
            "answer_accuracy": _rmean(answered),
            f"recall@{primary_k}": _rmean(recalls),
            "avg_total_latency_ms": _rmean(lats, 2),
            "citation_accuracy": _rmean(cites),
        })
    return out


# ─────────────────────────── failure classification ─────────────────────────
def classify_failures(
    rows: list[dict[str, Any]],
    questions_map: dict[str, dict[str, Any]],
    manifest_map: dict[str, dict[str, Any]],
    primary_k: int,
    f1_threshold: float,
    hallucination_max_f1: float,
    *,
    numeric_tolerant: bool = True,
    rel_tol: float = 0.01,
    abs_tol: float = 0.5,
    span_containment: bool = True,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for r in rows:
        sig = question_signals(
            r, primary_k, f1_threshold,
            numeric_tolerant=numeric_tolerant, rel_tol=rel_tol, abs_tol=abs_tol,
            span_containment=span_containment,
        )
        q = questions_map.get(r.get("question_id", ""), {})
        # a "failure" = errored, wrong answer, retrieval missed the relevant doc,
        # or the citation pointed at a non-relevant document
        is_failure = bool(
            sig["error"]
            or (sig["has_gold"] and not sig["answer_ok"])
            or (sig["has_relevant"] and sig["hit_primary"] == 0.0)
            or (sig["cite_hit"] == 0.0)
        )
        if not is_failure:
            continue
        parser_failed = any(
            manifest_map.get(d, {}).get("status") == "failed"
            for d in (q.get("relevant_doc_ids") or [])
        )
        reason = _classify(sig, parser_failed, hallucination_max_f1)
        out.append({
            "question_id": r.get("question_id", ""),
            "dataset": r.get("dataset", ""),
            "document": q.get("document", ""),
            "reason": reason,
            "question": (r.get("question", "") or "")[:300],
            "expected": (sig["gold"] or "")[:300],
            "predicted": (sig["pred"] or "")[:300],
            "f1": round(sig["f1"], 3) if sig["f1"] is not None else "",
            "hit@%d" % primary_k: sig["hit_primary"] if sig["hit_primary"] is not None else "",
            "error": sig["error"][:200],
        })
    return out


def _classify(sig: dict[str, Any], parser_failed: bool, hallucination_max_f1: float) -> str:
    err = sig["error"].lower()
    if err and any(t in err for t in ("timeout", "aborted", "deadline")):
        return FAILURE_TIMEOUT
    if parser_failed or (err and any(t in err for t in ("ingest", "parse", "unsupported", "502"))):
        return FAILURE_PARSER
    if err:
        return FAILURE_UNKNOWN
    # retrieval failures (only meaningful when we know the relevant docs)
    if sig["has_relevant"]:
        if not sig["relevant_in_retrieved"]:
            return FAILURE_NO_CHUNK
        if sig["hit_primary"] == 0.0:
            return FAILURE_WRONG_RETRIEVAL
    # retrieval OK (or unknown) → citation / answer failures
    if sig["cite_hit"] == 0.0:
        return FAILURE_WRONG_CITATION
    if sig["has_gold"] and not sig["answer_ok"]:
        if sig["pred"].strip() and not sig["has_citation"] and (sig["f1"] or 0.0) < hallucination_max_f1:
            return FAILURE_HALLUCINATION
        return FAILURE_WRONG_ANSWER
    return FAILURE_UNKNOWN


# ───────────────────────────── chunk statistics ─────────────────────────────
def chunk_statistics(
    debug_rows: list[dict[str, Any]],
    manifest_map: dict[str, dict[str, Any]],
    q_dataset: dict[str, str],
    normalize_duplicates: bool,
) -> list[dict[str, Any]]:
    """Per-scope (overall + per dataset) chunk stats. Sizes / duplicates /
    overlap are OBSERVED via retrieved chunks (retrieval_debug.csv); chunk COUNT
    per document is exact (ingest manifest)."""
    # distinct retrieved chunks per scope: chunk_id → (length, sha, doc, char_start, char_end, dataset)
    distinct: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for d in debug_rows:
        cid = d.get("chunk_id", "")
        if not cid:
            continue
        dataset = q_dataset.get(d.get("question_id", ""), "")
        rec = {
            "length": int(d.get("chunk_length") or 0),
            "sha": d.get("content_sha", ""),
            "doc": d.get("document_id", ""),
            "char_start": _num(d.get("char_start")),
            "char_end": _num(d.get("char_end")),
        }
        for scope in ("overall", dataset or "unknown"):
            distinct[scope].setdefault(cid, rec)

    # chunk counts per document from the manifest (grouped by dataset)
    counts: dict[str, list[int]] = defaultdict(list)
    for man in manifest_map.values():
        if man.get("chunks_indexed"):
            counts["overall"].append(man["chunks_indexed"])
            counts[man.get("dataset", "unknown")].append(man["chunks_indexed"])

    scopes = set(distinct) | set(counts)
    out: list[dict[str, Any]] = []
    for scope in ["overall"] + sorted(s for s in scopes if s != "overall"):
        chunks = distinct.get(scope, {})
        lengths = [c["length"] for c in chunks.values() if c["length"] > 0]
        # duplicate ratio: distinct chunk_ids that share IDENTICAL content
        # (content_sha, computed once at retrieval time). ``normalize_duplicates``
        # is reserved for a future normalized-hash variant; today it is exact.
        sha_groups: dict[str, int] = defaultdict(int)
        for c in chunks.values():
            if c["sha"]:
                sha_groups[c["sha"]] += 1
        dup = sum(n - 1 for n in sha_groups.values() if n > 1)
        dup_ratio = round(dup / len(chunks), 4) if chunks else ""
        # overlap: consecutive same-document chunks by char_start
        overlaps = _overlaps(chunks.values())
        cpd = counts.get(scope, [])
        out.append({
            "scope": scope,
            "n_documents": len(cpd),
            "n_distinct_retrieved_chunks": len(chunks),
            "avg_chunk_size": _rmean(lengths, 1),
            "median_chunk_size": round(statistics.median(lengths), 1) if lengths else "",
            "avg_chunks_per_document": _rmean(cpd, 2),
            "median_chunks_per_document": round(statistics.median(cpd), 1) if cpd else "",
            "total_chunks": sum(cpd) if cpd else "",
            "duplicate_chunk_ratio": dup_ratio,
            "avg_retrieved_chunk_length": _rmean(lengths, 1),
            "avg_chunk_overlap_chars": _rmean(overlaps, 1),
        })
    return out


def _overlaps(chunks) -> list[float]:
    """Neighbor context each chunk carries into retrieval: stored ``content``
    length minus the chunk's own primary char span. The ingest chunker prepends
    the previous chunk's tail to ``content`` (which is what gets embedded), while
    ``char_start``/``char_end`` track the clean ``primary_content`` span — so the
    old span-ADJACENCY measure always read ~0 (an artifact, NOT "no overlap").
    content_length − (char_end − char_start) recovers the real overlap (~the
    configured OVERLAP for interior chunks, 0 for the first/unoverlapped)."""
    out: list[float] = []
    for c in chunks:
        cs, ce, length = c["char_start"], c["char_end"], c["length"]
        if cs is not None and ce is not None and ce > cs and length > 0:
            out.append(max(0.0, float(length) - (ce - cs)))
    return out


# ───────────────────────────── latency helpers ──────────────────────────────
def latency_percentiles(values: list[float], percentiles: list[int]) -> dict[str, float | None]:
    xs = sorted(v for v in values if v is not None and v == v)
    out: dict[str, float | None] = {}
    for p in percentiles:
        if not xs:
            out[f"p{p}"] = None
            continue
        idx = min(len(xs) - 1, int(round((p / 100.0) * (len(xs) - 1))))
        out[f"p{p}"] = round(xs[idx], 2)
    return out


# ─────────────────────────────── small utils ────────────────────────────────
def _rmean(xs: list[float], ndigits: int = 4) -> Any:
    xs = [x for x in xs if x is not None and x == x]
    return round(statistics.fmean(xs), ndigits) if xs else ""


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
