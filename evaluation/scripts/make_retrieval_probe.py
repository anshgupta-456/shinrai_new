"""make_retrieval_probe.py — a retrieval corpus that can actually discriminate.

WHY THIS EXISTS
---------------
The W0.5 baseline measured Recall@5 = 1.0000 and MRR = 0.9987. Those numbers are
real but they measure an easy task, so they cannot show improvement:

  * relevance is DOCUMENT-level (compute_metrics.py: "chunks aggregated to their
    document_id"), and there is exactly ONE relevant document per question;
  * 99% of questions name the company explicitly and 99% name the fiscal period;
  * after the W0.1 fix, (company, FY, quarter) uniquely identifies one document,
    and that identity is indexed into BOTH the dense and BM25 lanes.

So the task reduces to "find the document whose unique identifier is written in
the query". Near-perfect recall is the design, not a property of the retriever —
which leaves W1.1 (identity header -> reranker) and W1.3 (dedup / per-doc cap)
unmeasurable, because there is no headroom above 1.0 and precision@5 is pinned at
its 0.20 ceiling by having a single gold chunk.

WHAT THIS BUILDS
----------------
Questions that are hard for the *retriever* rather than for the reader:

  1. CONTENT-ONLY — the question never names the company, report kind, or fiscal
     period. It anchors on a distinctive VALUE in the text, so the identity
     header cannot short-circuit the search.
  2. CHUNK-LEVEL GOLD — gold is the exact set of chunk ids containing the answer,
     computed by re-running the production chunker over the source document and
     string-matching the rendered value. Verified to reproduce the indexed chunk
     count exactly (10/10 per document).
  3. MULTI-GOLD — a figure such as revenue legitimately appears in both the
     Executive Summary prose and the Financial Highlights table, so many
     questions have 2+ gold chunks and precision@5 is no longer capped at 0.20.

COLLISION SAFETY (the A1 lesson, applied)
-----------------------------------------
An anchor value that appears in more than one document makes a question
ambiguous — exactly the defect that capped the old corpus at ~20% accuracy. Every
anchor is checked for global uniqueness across the corpus and skipped if it
collides. Measured: capex 100/100 distinct, revenue 99/100, headcount 98/100,
net 97/100, margin only 80/100 — so margin is never used as an anchor.

Output: questions_probe.csv (same schema as questions.csv, plus gold chunk ids in
`metadata`), consumed by run_evaluation.py --config <probe config>.

Run:  python evaluation/scripts/make_retrieval_probe.py [--config ../config.w05-baseline.yaml]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils import load_config, setup_logging  # noqa: E402

from make_scanned_pdfs import (  # noqa: E402
    _corp_financials,
    _corp_identity,
    _corp_rng,
    _fmt_millions,
)

_QCOLS = ["question_id", "document", "question", "expected_answer",
          "dataset", "language", "page", "metadata"]

# Chunker settings must match the ingest sidecar's defaults, or the computed gold
# chunk indices will not line up with what GBrain stored. SHINRAI_INGEST_CHUNK_MAX_CHARS
# / OVERLAP default to these; verified by reproducing the indexed count exactly.
import os
CHUNK_MAX_CHARS = int(os.environ.get("SHINRAI_INGEST_CHUNK_MAX_CHARS", "1000"))
CHUNK_OVERLAP = int(os.environ.get("SHINRAI_INGEST_CHUNK_OVERLAP", "200"))


def _chunk_texts(path: Path) -> list[str]:
    """The document's chunks, as the ingest sidecar would produce them.

    Uses ``primary_content`` (the clean span) rather than ``content`` (which
    carries the previous chunk's overlap tail) so a value is attributed to the
    chunk that actually contains it, not to its neighbour.
    """
    from shinrai_ingest.chunker import chunk_sections, _looks_like_table  # noqa: PLC0415
    from shinrai_ingest.types import ParsedDocument, TextSegment  # noqa: PLC0415

    text = path.read_text(encoding="utf-8")
    # Same path the sidecar takes for a section-less document, so the computed
    # boundaries include the never-split-a-table protection it now applies.
    parsed = ParsedDocument(text=text,
        segments=[TextSegment(kind="text", index=0, char_start=0, char_end=len(text))])
    return [c.primary_content for c in chunk_sections(parsed, CHUNK_MAX_CHARS, CHUNK_OVERLAP)]


def _facts(doc_idx: int) -> dict[str, dict[str, Any]]:
    """The distinctive values this document renders, with how to ask about them.

    Derived from the SAME deterministic rng the generator used, so these are the
    exact strings on the page rather than a reconstruction.
    """
    fin = _corp_financials(_corp_rng(doc_idx))
    return {
        "revenue": {"value": _fmt_millions(fin["revenue"]), "unit": "million USD",
                    "noun": "consolidated revenue"},
        "net": {"value": _fmt_millions(fin["net"]), "unit": "million USD",
                "noun": "net income"},
        "capex": {"value": _fmt_millions(fin["capex"]), "unit": "million USD",
                  "noun": "capital expenditure for the period"},
        "headcount": {"value": f"{fin['headcount']:,}", "unit": "employees",
                      "noun": "headcount"},
    }


def _globally_unique(n_docs: int) -> dict[str, set[str]]:
    """Values that appear in exactly one document, per fact key.

    Anything else is refused as an anchor: a repeated value makes the question
    ambiguous, which is the A1 defect that made the previous corpus unscorable.
    """
    seen: dict[str, list[str]] = {}
    for d in range(n_docs):
        for key, f in _facts(d).items():
            seen.setdefault(key, []).append(f["value"])
    return {k: {v for v, c in Counter(vals).items() if c == 1} for k, vals in seen.items()}


def build(cfg, log) -> int:
    docs_dir = cfg.path("paths.datasets_dir") / "text_reports" / "documents"
    manifest_path = cfg.path("paths.ingest_manifest")
    out_path = cfg.path("paths.questions_csv").with_name("questions_probe.csv")

    # dataset_doc_id -> file_id, so gold chunk ids match what GBrain stored
    # (chunk_id is f"{document_id}:chunk:{index}" — see gbrain _chunk_rows_from_payload).
    file_ids: dict[str, str] = {}
    with manifest_path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("status") == "done" and row.get("file_id"):
                file_ids[row["dataset_doc_id"]] = row["file_id"]
    if not file_ids:
        log.error("ingest manifest has no completed documents — ingest first")
        return 1

    n_docs = len(file_ids)
    unique = _globally_unique(n_docs)
    log.info("collision-free anchors: %s",
             {k: f"{len(v)}/{n_docs}" for k, v in unique.items()})

    rows: list[dict[str, Any]] = []
    skipped_collision = 0
    multi_gold = 0
    duplicates_collapsed = 0

    for d in range(n_docs):
        doc_id = f"text_report_{d + 1:03d}"
        fid = file_ids.get(doc_id)
        src = docs_dir / f"{doc_id}.txt"
        if not fid or not src.exists():
            continue
        chunks = _chunk_texts(src)
        ident = _corp_identity(d)
        facts = _facts(d)

        for key, f in facts.items():
            val = f["value"]
            if val not in unique[key]:
                skipped_collision += 1
                continue
            # Gold = every chunk containing the value, DEDUPLICATED BY CONTENT.
            #
            # W0.1(c) memoisation renders a repeated section slot identically, so
            # a 25-page document contains byte-identical chunks (0/4/8 are the same
            # Executive Summary; 1/5/9 the same Financial Highlights table). Marking
            # all of them gold was wrong: GBrain's _dedup_candidates suppresses exact
            # normalised duplicates — correctly, since returning six copies of one
            # paragraph wastes top-k slots — so the suppressed copies can never be
            # retrieved and were scored as misses.
            #
            # Measured impact of that mistake: gold recall read 0.4750 with dedup on
            # vs 0.7833 with it off. The retriever was fine; the gold definition was
            # counting duplicates it had deliberately removed.
            #
            # Keep the FIRST chunk of each distinct content, matching what dedup
            # itself keeps (highest-ranked of an identical set, order-preserving).
            seen_content: set[str] = set()
            gold_idx: list[int] = []
            dup_dropped = 0
            for i, c in enumerate(chunks):
                if val not in c:
                    continue
                norm = " ".join(c.split())  # same normalisation as _dedup_candidates
                if norm in seen_content:
                    dup_dropped += 1
                    continue
                seen_content.add(norm)
                gold_idx.append(i)
            if not gold_idx:
                continue
            gold_ids = [f"{fid}:chunk:{i}" for i in gold_idx]
            duplicates_collapsed += dup_dropped
            if len(gold_idx) > 1:
                multi_gold += 1

            meta = json.dumps({
                "probe_type": "inverse_lookup",
                "anchor_fact": key,
                "anchor_value": val,
                "gold_chunk_ids": gold_ids,
                "gold_chunk_indices": gold_idx,
                "n_gold": len(gold_idx),
                "duplicate_copies_collapsed": dup_dropped,
                # Recorded so a leak can be detected, never used in the question.
                "_document_identity": ident.line,
            }, ensure_ascii=False)

            # CONTENT-ONLY: names no company, report kind, or fiscal period. The
            # retriever must find the document from the value, not from an
            # identifier handed to it in the query.
            rows.append({
                "question_id": f"probe_{doc_id}_{key}",
                "document": doc_id,
                "question": (f"Which company reported {f['noun']} of "
                             f"{val} {f['unit']}?"),
                "expected_answer": ident.company,
                "dataset": "text_reports",
                "language": "en",
                "page": "",
                "metadata": meta,
            })

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=_QCOLS)
        w.writeheader()
        w.writerows(rows)

    dist = Counter(json.loads(r["metadata"])["n_gold"] for r in rows)
    log.info("wrote %d probe question(s) -> %s", len(rows), out_path)
    log.info("  gold chunks per question: %s", dict(sorted(dist.items())))
    log.info("  multi-gold questions: %d (%.0f%%)", multi_gold,
             100 * multi_gold / max(1, len(rows)))
    log.info("  skipped for anchor collision: %d", skipped_collision)
    log.info("  duplicate gold copies collapsed: %d "
             "(identical chunks GBrain dedup suppresses)", duplicates_collapsed)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the discriminating retrieval probe corpus.")
    ap.add_argument("--config", default=None)
    args = ap.parse_args()
    cfg = load_config(args.config)
    log = setup_logging(cfg, "make_retrieval_probe")
    return build(cfg, log)


if __name__ == "__main__":
    sys.exit(main())
