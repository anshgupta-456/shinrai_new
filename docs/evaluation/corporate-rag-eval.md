---
title: Corporate RAG evaluation harness
description: Runbook for the isolated HTTP-client eval under evaluation/ — scanned OCR and no-OCR text_reports lanes.
tags:
  - corporate
  - evaluation
  - rag
  - ingest
  - gbrain
date: 2026-07-25
last_updated: 2026-07-25
---

# Corporate RAG evaluation harness

!!! abstract "What this is"
    An **isolated, additive** harness under `evaluation/` that measures the live Corporate
    document RAG stack (ingest → GBrain → genius answer + citations). It is a **pure HTTP
    client** — it imports no SHINRAI code and does not change production behavior.

!!! info "Last reviewed"
    **2026-07-25** — MkDocs runbook aligned with `evaluation/README.md`, PR #8 GBrain identity
    headers, and the `text_reports` no-OCR lane (`config.no-ocr.yaml`).

!!! info "Latest measured results"
    **2026-07-25** — [Corporate RAG results](corporate-rag-results-2026-07-25.md):
    `text_reports` n = 495 · Recall@5 **90.3 %** · answer accuracy **31.3 %** (post PR #8 fixes).

Producer: **SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社**

## What it measures

| Family | Metrics |
|---|---|
| Answer | Exact match · token-F1 · answer accuracy · semantic similarity *(optional)* |
| Retrieval | Recall@5/10 · Precision@5 · MRR · hit rate *(document-level)* |
| Citation | Citation accuracy *(cited doc ∈ relevant set)* |
| Latency | avg retrieval / generation / total · P95 total |

Metric definitions: [Evaluation → Metrics](metrics.md). Recent scoring fixes:
[RAG retrieval eval fixes — 2026-07-24](rag-retrieval-eval-fixes-2026-07-24.md).

## Datasets (Corporate lanes)

| Lane | Config | Ingest path | When to use |
|---|---|---|---|
| **scanned_docs** | `config.yaml` (default) | Image-only PDFs → **OCR required** | Big scanned corporate PDF eval |
| **text_reports** | `config.no-ocr.yaml` | Born-digital **`.txt`** (25 pp × 100 docs) | Plain-text lane; OCR never called |

Other datasets (`FinanceBench`, BEIR, JaQuAD) ship for retrieval benchmarks — see
`evaluation/README.md`.

Built corpora live under `evaluation/datasets/`; **generated outputs** (`outputs/`,
`logs/`, `questions.csv`, `reports/`) are local run artifacts and are **not** committed.

## Prerequisites (services)

| Service | Port | Notes |
|---|---|---|
| core-be | 3001 | `SHINRAI_ALLOW_DEV_LOGIN=1` or eval password |
| ingest sidecar | 8209 | `SHINRAI_OCR_URL` OK for product; `.txt` eval skips OCR |
| GBrain | 8210 | embed + rerank configured |
| embed | 8220 | bge-m3 |
| rerank | 8221 | bge-reranker-v2-m3 |
| LLM (Q gen + answers) | 11435 | Ollama tunnel → model in config |

Auth (dev tenant):

```bash
export SHINRAI_EVAL_DEV_TENANT='tenant-corp-0001'
# or: export SHINRAI_EVAL_PASSWORD='…'
```

Full pipeline reference: [Files, Ingest & RAG](../pipelines/files-rag.md).

## Lane A — scanned OCR corporate eval

```bash
cd evaluation
python scripts/make_scanned_pdfs.py
python scripts/check_ocr.py              # gate — proves OCR lane is live
python scripts/prepare_dataset.py
python scripts/ingest_documents.py
python scripts/check_ocr.py              # per-doc OCR verdicts → outputs/ocr_report.csv
python scripts/generate_questions.py
python scripts/run_evaluation.py
python scripts/compute_metrics.py
python scripts/generate_report.py
```

`check_ocr.py` exits non-zero if OCR is disconnected or a scanned doc produced no OCR signal.

## Lane B — no-OCR `text_reports` (100 × 25 pages)

**Config:** `evaluation/config.no-ocr.yaml` (`n_documents: 100`, `pages_per_doc: 25`).

Always pass **`--config config.no-ocr.yaml`** on every step:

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

**Skip for this lane:** `make_scanned_pdfs.py`, `check_ocr.py`, `download_datasets.py`.

### Smoke (3 docs, 15 questions)

```bash
python scripts/ingest_documents.py --config config.no-ocr.yaml --limit 3
python scripts/generate_questions.py --config config.no-ocr.yaml --only text_reports
python scripts/run_evaluation.py --config config.no-ocr.yaml --limit 15
python scripts/compute_metrics.py --config config.no-ocr.yaml
```

### Useful flags

| Flag | Purpose |
|---|---|
| `--force` | Rebuild corpus or re-ingest (ignore manifest `done`) |
| `--limit N` | Cap documents or questions |
| `--only text_reports` | Single dataset in Q gen / eval |
| `--resume` | Continue interrupted `run_evaluation.py` |
| `evaluation.mode: retrieval_only` | Skip LLM answers in config |

### Ingest idempotency & purge

Ingest skips rows with `status=done` in `outputs/ingest_manifest.csv`. After deleting
Corporate Files eval uploads, clear stale manifest rows before re-ingest:

```bash
python scripts/clear_eval_manifest.py
# or: python scripts/ingest_documents.py --config config.no-ocr.yaml --force
```

Purge eval files from the live tenant:

```bash
python scripts/purge_uploaded_files.py --eval-only --from-manifest
```

## A/B model comparison

```bash
cp outputs/metrics.json outputs/baseline_metrics.json
# switch model (ops/ws-llm-switch.sh …), re-run eval
python scripts/compare_runs.py    # → outputs/ab_comparison.{csv,md}
```

## Integration map (HTTP only)

| Step | Endpoint |
|---|---|
| Ingest | `POST /agent/ingest?filename=…` |
| Retrieval | `POST /agent/brain/search` or direct GBrain `/search` |
| Answer | `POST /agent/chats/:id/turns` (SSE) |

## Related

- [Corporate RAG results — 2026-07-25](corporate-rag-results-2026-07-25.md) — latest measured run
- [Evaluation pipeline](../pipelines/evaluation.md) — the full quality ladder
- [RAG pipeline](../pipelines/rag.md) · [Ingest pipeline](../pipelines/ingest.md)
- [GBRAIN architecture](../architecture/gbrain.md)
- [RAG retrieval eval fixes — 2026-07-24](rag-retrieval-eval-fixes-2026-07-24.md)
- Source runbook: `evaluation/README.md`
