"""status_taxonomy.py — the canonical per-sample status taxonomy (M0).
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Every evaluated question resolves to EXACTLY ONE status (never a bare
0/error/silent fallback), so a run's failures are diagnosable. The key
capability over the older failure buckets is splitting the retrieval failure
into three DISTINCT causes:

  INDEX_GAP            the gold document was never indexed (coverage/ingest gap)
  RETRIEVAL_MISS       gold IS indexed but did not surface in top-k (ranking gap)
  RETRIEVAL_AMBIGUOUS  gold surfaced among near-duplicate docs (disambiguation gap)

— a 69.7% "no relevant chunk" bucket that is really three different problems
needing three different fixes.

Classification order (spec §0.5): pre-flight → infra unreachable → degraded mode
active → index gap → retrieval miss/ambiguous → citation mismatch → generation
wrong → pass. This module is PURE (no I/O); the driver (compute_metrics) supplies
the manifest-derived index map and the per-question duplicate signal.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from utils import _as_bool


class Status:
    PASS = "PASS"
    RETRIEVAL_MISS = "RETRIEVAL_MISS"
    INDEX_GAP = "INDEX_GAP"
    RETRIEVAL_AMBIGUOUS = "RETRIEVAL_AMBIGUOUS"
    GENERATION_WRONG = "GENERATION_WRONG"
    CITATION_MISMATCH = "CITATION_MISMATCH"
    GROUNDING_TIMEOUT = "GROUNDING_TIMEOUT"
    GBRAIN_DEGRADED = "GBRAIN_DEGRADED"
    JSON_SCHEMA_ERROR = "JSON_SCHEMA_ERROR"
    VLM_LANE_DEGRADED = "VLM_LANE_DEGRADED"
    OCR_ERROR = "OCR_ERROR"
    INFRA_ERROR = "INFRA_ERROR"
    SKIPPED = "SKIPPED"


# Canonical display order: pass first, then retrieval, generation, then infra/skip.
ALL: list[str] = [
    Status.PASS,
    Status.INDEX_GAP,
    Status.RETRIEVAL_MISS,
    Status.RETRIEVAL_AMBIGUOUS,
    Status.CITATION_MISMATCH,
    Status.GENERATION_WRONG,
    Status.GBRAIN_DEGRADED,
    Status.VLM_LANE_DEGRADED,
    Status.OCR_ERROR,
    Status.JSON_SCHEMA_ERROR,
    Status.GROUNDING_TIMEOUT,
    Status.INFRA_ERROR,
    Status.SKIPPED,
]


def fileid_indexed_map(manifest_map: dict[str, dict[str, Any]]) -> dict[str, bool]:
    """file_id → was it actually indexed (ingest 'done' AND chunks_indexed > 0).
    A gold file_id absent from this map (or mapping to False) means INDEX_GAP —
    the document never made it into the retriever's index."""
    out: dict[str, bool] = {}
    for v in manifest_map.values():
        fid = v.get("file_id")
        if fid:
            out[fid] = (v.get("status") == "done") and int(v.get("chunks_indexed") or 0) > 0
    return out


def dup_signals(debug_rows: list[dict[str, Any]]) -> dict[str, bool]:
    """question_id → True when the retrieved set contains near-duplicate chunks
    across DISTINCT documents (≥2 docs sharing an identical content hash) — the
    100-near-identical-reports signature that makes the gold indistinguishable."""
    by_q: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for d in debug_rows:
        by_q[d.get("question_id", "")].append((d.get("content_sha", ""), d.get("document_id", "")))
    out: dict[str, bool] = {}
    for qid, items in by_q.items():
        sha_docs: dict[str, set[str]] = defaultdict(set)
        for sha, doc in items:
            if sha:
                sha_docs[sha].add(doc)
        out[qid] = any(len(docs) >= 2 for docs in sha_docs.values())
    return out


def classify_status(
    row: dict[str, Any],
    sig: dict[str, Any],
    fileid_indexed: dict[str, bool],
    dup: bool,
) -> str:
    """Assign the single status for one evaluated question. ``sig`` is
    ``analysis.question_signals(row, ...)``; ``row`` carries the raw lane flags."""
    err = (sig.get("error") or "").strip().lower()
    if err:
        if "crash:" in err:
            return Status.SKIPPED
        if any(t in err for t in ("timeout", "timed out", "deadline", "aborted")):
            return Status.GROUNDING_TIMEOUT
        if "ocr" in err:
            return Status.OCR_ERROR
        if any(t in err for t in ("json", "schema")):
            return Status.JSON_SCHEMA_ERROR
        # any other error is a local service/transport failure, not a model fault
        return Status.INFRA_ERROR

    # Degraded mode preempts retrieval/answer judgement: a run where a lane fell
    # back is not a clean measurement, so the sample is flagged regardless of
    # whether the answer happened to be right (spec §0.5 ordering).
    if _as_bool(row.get("dense_used")) is False or _as_bool(row.get("rerank_used")) is False:
        return Status.GBRAIN_DEGRADED

    # No ground truth to judge against → not a scored unit of work.
    if not sig.get("has_relevant") and not sig.get("has_gold"):
        return Status.SKIPPED

    if sig.get("has_relevant"):
        if not sig.get("relevant_in_retrieved"):
            gold_indexed = any(fileid_indexed.get(fid, False) for fid in sig.get("relevant", set()))
            if not gold_indexed:
                return Status.INDEX_GAP
            return Status.RETRIEVAL_AMBIGUOUS if dup else Status.RETRIEVAL_MISS
        # gold IS retrieved; if it never reached the primary-k window and the set
        # is crowded with near-duplicates, the failure is disambiguation.
        if sig.get("hit_primary") == 0.0 and dup:
            return Status.RETRIEVAL_AMBIGUOUS

    # Retrieval was adequate → downstream answer/citation.
    if sig.get("has_gold") and sig.get("answer_ok") and sig.get("has_citation") and sig.get("cite_hit") == 0.0:
        return Status.CITATION_MISMATCH
    if sig.get("has_gold") and not sig.get("answer_ok"):
        return Status.GENERATION_WRONG
    return Status.PASS
