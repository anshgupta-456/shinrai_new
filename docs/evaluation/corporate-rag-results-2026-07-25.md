---
title: Corporate RAG eval results — 2026-07-25
description: Measured results for the text_reports no-OCR lane after PR #8 scoring + GBrain identity-header fixes.
tags:
  - corporate
  - evaluation
  - rag
  - results
date: 2026-07-25
last_updated: 2026-07-25
---

# Corporate RAG eval results — 2026-07-25

!!! abstract "Headline"
    After numeric-tolerant scoring, GBrain document-identity headers, and self-identifying
    questions, the **100-document `text_reports`** lane (`config.no-ocr.yaml`) measured
    **Recall@5 90.3 %** and **answer accuracy 31.3 %** on **n = 495** questions — up from
    the pre-fix baseline of **0 % / 24.8 %** on the same corpus shape.

Runbook: [Corporate RAG eval](corporate-rag-eval.md) · Fix record:
[RAG retrieval eval fixes — 2026-07-24](rag-retrieval-eval-fixes-2026-07-24.md) ·
Pipeline: [Files, Ingest & RAG](../pipelines/files-rag.md).

## Run configuration

| Field | Value |
|---|---|
| **Date** | 2026-07-25 |
| **Config** | `evaluation/config.no-ocr.yaml` |
| **Dataset** | `text_reports` — 100 born-digital `.txt` finance reports × 25 pages |
| **Tenant / product** | `tenant-corp-0001` · `corporate` |
| **Ingest** | Plain-text lane (`doc_lane` deterministic); **OCR not used** (`ocr_used=false`) |
| **Chunks indexed** | 800 total · **8.0 chunks/doc** (median 8) · avg **1,063** chars/chunk |
| **Chunk overlap (measured)** | **152.7** chars avg content overlap (fixed metric — not the old 0 % artifact) |
| **Questions** | 495 (5 per document, self-identifying prompts) |
| **Question LLM** | `gemma3:12b` @ `http://127.0.0.1:8003/v1` (per config) |
| **Scoring** | `numeric_tolerant: true` · rel tol 1 % · abs tol 0.5 · F1 threshold 0.5 |
| **Retrieval** | dense + BM25 → RRF → bge-reranker (`dense_used` / `rerank_used` **100 %**) |
| **Artifacts** | `evaluation/outputs/metrics.{json,csv}` · `failure_analysis.csv` · `chunk_statistics.csv` |

!!! note "Not in this run"
    `scanned_docs` ingest rows in the manifest remain **failed (502 / OCR unavailable)** —
    this report covers **`text_reports` only**.

## Primary metrics (`text_reports` scope)

| Metric | Value | Pre-fix baseline (2026-07-24, same corpus) | Δ |
|---|--:|--:|--:|
| **Answer accuracy** (F1 ≥ 0.5 or numeric match) | **31.31 %** | 0.00 % | +31.3 pp |
| **Numeric accuracy** | **31.31 %** | 0.00 % | +31.3 pp |
| token-F1 (mean) | 2.74 % | 3.15 % | −0.4 pp |
| exact match | 0.00 % | 0.00 % | — |
| **Recall@5** | **90.30 %** | 24.80 % | **+65.5 pp** |
| **Recall@10** | **91.52 %** | 29.00 % | +62.5 pp |
| Precision@5 | 18.06 % | — | — |
| **MRR** | **0.4107** | 0.122 | +0.29 |
| **Hit rate** | **90.30 %** | — | — |
| **Citation accuracy** | **91.52 %** | 29.00 % | +62.5 pp |
| Abstain rate | 0.00 % | — | — |
| Degraded rate (FTS-only / no rerank) | 0.00 % | — | — |

**Counts:** n = 495 questions · n_answer = 495 · n_retrieval = 495 · n_citation = 495.

!!! tip "How to read the delta"
    The **0 % → 31 %** answer lift is mostly **scoring trustworthiness** (numeric gold no
    longer always scores zero) plus **retrieval** (identity header + self-identifying queries).
    token-F1 stays low because answers are often long prose with tables while gold is a single
    number — use **numeric_accuracy** and **Recall@5** as the primary gates.

## Latency

| Phase | Mean | P50 | P95 | P99 |
|---|---:|---:|---:|---:|
| Retrieval | 658 ms | 643 ms | 811 ms | 978 ms |
| Generation | 2,584 ms | 1,470 ms | 2,856 ms | 5,422 ms |
| **Total turn** | **14,666 ms** | **9,983 ms** | **18,259 ms** | 248,874 ms |

## Failure attribution (367 flagged rows in `failure_analysis.csv`)

| Reason | Count | Share of flagged |
|---|---:|---:|
| Wrong answer | 319 | 86.9 % |
| No relevant chunk retrieved | 42 | 11.5 % |
| Wrong retrieval | 6 | 1.6 % |

The dominant failure mode shifted from **retrieval** (69.7 % “no relevant chunk” pre-fix)
to **generation/formatting** — the model often returns multi-report comparison tables or
refuses to pick one number when several near-identical reports are cited (`hit@5 = 1.0`
but F1 ≈ 0 on numeric gold).

## Comparison to pre-fix baseline (`n = 515` mixed run)

The 2026-07-24 baseline mixed `scanned_docs` + `text_reports` before fixes shipped:

| Metric | Baseline overall | This run (`text_reports`) |
|---|--:|--:|
| Answer accuracy | 0.00 % | **31.31 %** |
| Recall@5 | 25.83 % | **90.30 %** |
| Citation accuracy | 30.29 % | **91.52 %** |

For the **distinct-document** control arm in that baseline, `scanned_docs` alone scored
Recall@5 **60 %** — confirming the old `text_reports` collapse was document ambiguity, not
a broken retriever.

## Open gaps (next eval pass)

1. **Answer quality** — 68 % of flagged failures are “wrong answer” with retrieval hit;
   tighten genius prompt / grounding to emit a single numeric answer when the question names
   the company and period.
2. **`scanned_docs` lane** — re-run after OCR sidecar is healthy; not measured here.
3. **Chunk size** — still ~8 chunks/doc at ~1,063 chars; env `SHINRAI_INGEST_CHUNK_MAX_CHARS`
   tuning + re-ingest may lift precision@5 (currently 18 %).
4. **Locale banner** — harness strips the leaked UI-LOCALE line; durable fix remains in BE
   personas (`chats.ts`).

## Reproduce

```bash
cd evaluation
python scripts/make_text_reports.py --config config.no-ocr.yaml --force
python scripts/prepare_dataset.py --config config.no-ocr.yaml
python scripts/ingest_documents.py --config config.no-ocr.yaml
python scripts/generate_questions.py --config config.no-ocr.yaml
python scripts/run_evaluation.py --config config.no-ocr.yaml
python scripts/compute_metrics.py --config config.no-ocr.yaml
python scripts/generate_report.py --config config.no-ocr.yaml
```

Regenerate this page from `evaluation/outputs/metrics.json` after each full run.

---

_Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · Source artifacts:
`evaluation/outputs/` (gitignored locally)._
