# SHINRAI RAG — Evaluation Framework

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> An **isolated, additive** evaluation harness for the existing SHINRAI document
> RAG pipeline. It is a **pure HTTP client** of the running SHINRAI stack — it
> changes nothing in the pipeline and imports no SHINRAI code. The production RAG
> behaves **identically** before and after this framework exists.

Everything lives under `evaluation/`. Nothing in `projects/shinrai/**` is touched.

---

## What it measures

Against the **current** pipeline (native parsers → section-aware chunking → GBrain
dense+BM25→RRF→bge-reranker → hermes/genius answer + citations):

| Family | Metrics |
|---|---|
| Answer | Exact Match · token-F1 · Answer Accuracy (F1 ≥ threshold) · Semantic Similarity *(optional, embedding)* |
| Retrieval | Recall@5 · Recall@10 · Precision@5 · MRR · Hit Rate *(document-level)* |
| Citation | Citation Accuracy *(a cited document is a relevant document)* |
| Latency | avg retrieval / generation / total · P95 total |

## Datasets

- **FinanceBench** (EN financial QA) — `PatronusAI/financebench`
- **BEIR SciFact** (EN scientific retrieval) — `BeIR/scifact` + qrels
- **BEIR FiQA** (EN financial retrieval) — `BeIR/fiqa` + qrels
- **JaQuAD** (JA extractive QA) — `SkelterLabsInc/JaQuAD`
- **custom** — drop your own `PDF/DOCX/PPTX/XLSX/Markdown/TXT` into
  `datasets/custom/`; add an optional `datasets/custom/questions.jsonl`
  (`{"question": "...", "expected_answer": "...", "document": "myfile.pdf", "page": "3"}`).

> Images / OCR / scanned PDFs / vision are **out of scope** by design.

## How it integrates (pure client — zero pipeline changes)

| Step | Existing endpoint it calls |
|---|---|
| Ingest | `POST /agent/ingest?filename=…` (raw bytes) → `{file:{file_id}, chunks_indexed}` |
| Retrieval | `POST /agent/brain/search` *(be_proxy)* or `POST <gbrain>/search` *(gbrain_direct)* |
| Answer + citations | `POST /agent/chats/:id/turns` → SSE (`text_delta`, `agent_sources`, `run_finished`) |

The retrieval endpoint is configurable because the BE proxy is fixed at `top_k=8`
(so Recall@10 caps at 8 there); set `shinrai.retrieval.via: gbrain_direct` for full
Recall@10. Both are the **same** existing retrieval engine — never a reimplementation.

---

## Setup

```bash
cd evaluation
python -m venv .venv && . .venv/bin/activate      # Python 3.12+
pip install -r requirements.txt

# secrets via env — never in the repo
export SHINRAI_EVAL_PASSWORD='…'                  # demo account password
# (or, if the server allows dev login) export SHINRAI_EVAL_DEV_TENANT='tenant-corp-0001'
```

Point `config.yaml → shinrai.api_base` at a **running** SHINRAI backend (loopback
on the WS, or `https://shinrai-api.shristyverse.com`). Everything else — URLs,
paths, model names, timeouts, top-k, temperature, datasets, output dirs — is in
`config.yaml`; nothing is hardcoded.

## Run (the full workflow)

```bash
python scripts/download_datasets.py     # HF download (idempotent, verified)
python scripts/prepare_dataset.py       # → questions.csv + datasets/*/documents/
python scripts/ingest_documents.py      # → outputs/ingest_manifest.csv (doc_id→file_id)
python scripts/run_evaluation.py        # → outputs/results.csv
python scripts/compute_metrics.py       # → outputs/metrics.{csv,json}
python scripts/generate_report.py       # → reports/report.{md,html} + charts/
```

Useful flags: `--only jaquad,scifact` (subset), `--limit 20` (smoke),
`--resume` (continue run_evaluation), `--force` (re-download / re-ingest).
Set `evaluation.mode: retrieval_only` in the config for a fast retrieval-only pass
(no answer generation, so no LLM needed).

## Outputs

```
evaluation/questions.csv                  common-format questions
evaluation/outputs/ingest_manifest.csv    doc_id → SHINRAI file_id
evaluation/outputs/results.csv            per-question raw results
evaluation/outputs/retrieval_debug.csv    per (question × retrieved chunk): rank, id, doc, page, score, span, length
evaluation/outputs/metrics.{csv,json}     aggregated metrics (overall + per dataset), latency P50/P95/P99
evaluation/outputs/document_metrics.csv   accuracy / recall / latency / citation accuracy per document
evaluation/outputs/failure_analysis.csv   every failed question tagged with a reason
evaluation/outputs/chunk_statistics.csv   chunk sizes, counts/doc, duplicate ratio, overlap
evaluation/reports/report.{md,html}       report (PDF-ready MD via `pandoc`)
evaluation/logs/*.log                     per-script logs
```

The `run_evaluation` step writes `retrieval_debug.csv` (improvement: retrieval
debugging); `compute_metrics` writes `document_metrics.csv`, `failure_analysis.csv`,
and `chunk_statistics.csv` (per-document metrics, failure classification, chunk
analysis) in addition to `metrics.{csv,json}`. `generate_report` folds all of them
into an 11-section report (Executive Summary → Recommendations). The six commands
and their primary outputs are unchanged — everything above is additive.

**Failure categories:** `Timeout`, `Parser failure`, `No relevant chunk retrieved`,
`Wrong retrieval`, `Wrong citation`, `Hallucination`, `Wrong answer`, `Unknown`.

## Notes

- **Runs against a live stack.** Like the repo's other evals, the end-to-end run
  needs the SHINRAI services up (BE + ingest sidecar + GBrain + embed/rerank, and
  the genius LLM for `mode: full`). That is the WS, not a laptop.
- **FinanceBench PDFs** aren't on HuggingFace; by default the framework ingests the
  dataset's evidence text as the document. Drop real PDFs into
  `datasets/financebench/pdfs/<doc>.pdf` to evaluate against the true filings.
- **A/B ready.** Only one pipeline exists today, so it evaluates that one. The
  client seam + config make a second endpoint a config change later — no
  re-architecture.
- **Isolation.** Every file is under `evaluation/`. The framework only speaks HTTP
  to the running services and never modifies ingestion, chunking, retrieval,
  reranking, embeddings, citations, routes, or the frontend.
```
