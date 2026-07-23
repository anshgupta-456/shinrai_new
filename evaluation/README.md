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

- **scanned_docs** (EN, **OCR big-PDF corporate eval** — the default) — multi-page
  (20–30pp) **image-only / scanned** PDFs with embedded figures that FORCE the
  ingest OCR lane. Default style is **corporate_report** (sales/finance layouts:
  cover, TOC, income tables, regional sales, bar/line/pie charts, cash-flow tables,
  management commentary). Legacy **gutenberg** style = plain book text pages.
  Questions are **auto-generated** from the post-OCR text (`generate_questions.py`).
  Built locally (`make_scanned_pdfs.py`); no HF download.
- **text_reports** (EN, **no-OCR corporate eval**) — **20–30 page** born-digital
  finance/sales **`.txt`** reports (cover, TOC, income tables, regional sales,
  cash-flow tables, commentary — **no chart images**). Plain-text ingest lane;
  use `config.no-ocr.yaml` + `make_text_reports.py`. OCR can stay running for
  the product; this lane never calls it.
- **FinanceBench** (EN financial QA) — `PatronusAI/financebench`
- **BEIR SciFact** (EN scientific retrieval) — `BeIR/scifact` + qrels
- **BEIR FiQA** (EN financial retrieval) — `BeIR/fiqa` + qrels
- **JaQuAD** (JA extractive QA) — `SkelterLabsInc/JaQuAD`
- **custom** — drop your own `PDF/DOCX/PPTX/XLSX/Markdown/TXT` into
  `datasets/custom/`; add an optional `datasets/custom/questions.jsonl`
  (`{"question": "...", "expected_answer": "...", "document": "myfile.pdf", "page": "3"}`).

> **OCR is now IN scope** via the `scanned_docs` lane + `check_ocr.py` (which
> proves the ingest OCR path is connected and firing). The other datasets remain
> born-digital.

---

## OCR big-PDF workflow (the Corporate eval, on the WS)

This is the flow the founder asked for: a big scanned-PDF dataset → ingest (OCR →
chunk → embed) → auto-generated questions → measure → A/B against the previous
model.

```bash
cd evaluation
python scripts/make_scanned_pdfs.py          # build 20-30pp image-only PDFs (forces OCR)
python scripts/check_ocr.py                  # PROVE OCR is connected (preflight probe) — gate
python scripts/prepare_dataset.py            # (also builds the corpus if missing)
python scripts/ingest_documents.py           # upload → sidecar OCR → chunk → embed → GBrain
python scripts/check_ocr.py                  # per-document OCR verdicts → outputs/ocr_report.csv
python scripts/generate_questions.py         # grounded QA from the OCR'd text → questions.csv
python scripts/run_evaluation.py             # retrieval + answer + citations
python scripts/compute_metrics.py            # → metrics.{csv,json}
python scripts/generate_report.py            # → reports/evaluation_report_ja.md + report.{md,html}
```

`check_ocr.py` exits non-zero if the OCR lane is not connected (preflight) or a
scanned document produced no OCR signal / near-empty text — so it can gate the run.

---

## No-OCR corporate eval (`text_reports`) — 100 docs × 25 pages

Multi-page **finance/sales report `.txt` files** (tables + narrative, no chart
images). Same eval shape as the scanned corporate run, but ingest uses the
**plain-text lane** — **Paddle OCR is never called**, even when `SHINRAI_OCR_URL`
is set on the sidecar. (PDFs with OCR enabled still trigger LiteParse's internal
OCR hop on low-density pages — use `.txt` for this eval.) Keep OCR `:8829` running
for normal product uploads.

**Config:** `evaluation/config.no-ocr.yaml` (`n_documents: 100`, `pages_per_doc: 25`).

### Prerequisites — services that must be up

| Service | Port | Notes |
|---------|------|--------|
| core-be | 3001 | `SHINRAI_ALLOW_DEV_LOGIN=1` or eval password |
| ingest sidecar | 8209 | `SHINRAI_OCR_URL` OK — `.txt` eval docs skip OCR |
| GBrain | 8210 | embed + rerank configured |
| embed | 8220 | bge-m3 |
| rerank | 8221 | bge-reranker |
| LLM (question gen + answers) | 11435 | Ollama tunnel → `gemma3:12b` per config |

**Start ingest (OCR can stay wired for product uploads; text_reports uses `.txt`):**

```powershell
cd projects/shinrai/ingest
$env:SHINRAI_OCR_URL = "http://127.0.0.1:8829/ocr"   # product OCR — text_reports ignores it
$env:SHINRAI_LAYOUT_MODE = "odl"
uv run python -m uvicorn shinrai_ingest.server:app --host 0.0.0.0 --port 8209
```

### Setup (once)

```bash
cd evaluation
python -m venv .venv && . .venv/bin/activate    # Python 3.12+
pip install -r requirements.txt

export SHINRAI_EVAL_DEV_TENANT='tenant-corp-0001'   # when SHINRAI_ALLOW_DEV_LOGIN=1
# or: export SHINRAI_EVAL_PASSWORD='…'
```

**Windows (PowerShell):**

```powershell
cd evaluation
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:SHINRAI_EVAL_DEV_TENANT = "tenant-corp-0001"
```

Point `config.no-ocr.yaml → shinrai.api_base` at your running core-be (default
`http://127.0.0.1:3001`). Question generation uses `openai_base:
http://127.0.0.1:11435/v1` (Ollama tunnel).

### Run — full eval (100 documents, ~500 questions)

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

**PowerShell (same commands):**

```powershell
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

**Troubleshoot:** if ingest says `OCR could not process this document's pages` on
`text_reports`, you are still ingesting old **`.pdf`** files (or mixed PDF+txt).
Rebuild as `.txt` and remove stale PDFs:

```powershell
python scripts/make_text_reports.py --config config.no-ocr.yaml --force
python scripts/ingest_documents.py --config config.no-ocr.yaml --force
```

The builder deletes `{doc_id}.pdf` when writing `{doc_id}.txt`.

### Run — smoke test (3 docs, 15 questions)

Use the same config; cap docs/questions with `--limit`:

```bash
cd evaluation
python scripts/make_text_reports.py --config config.no-ocr.yaml --force
python scripts/prepare_dataset.py --config config.no-ocr.yaml
python scripts/ingest_documents.py --config config.no-ocr.yaml --limit 3
python scripts/generate_questions.py --config config.no-ocr.yaml --only text_reports
python scripts/run_evaluation.py --config config.no-ocr.yaml --limit 15
python scripts/compute_metrics.py --config config.no-ocr.yaml
```

To build only 3 small reports, temporarily set `datasets.text_reports.n_documents: 3`
and `pages_per_doc: 8` in `config.no-ocr.yaml` before `make_text_reports.py`.

### Useful flags

| Flag | Example | Purpose |
|------|---------|---------|
| `--config config.no-ocr.yaml` | every step | Use the no-OCR profile |
| `--force` | `make_text_reports.py`, `ingest_documents.py` | Rebuild / re-ingest |
| `--limit N` | `ingest_documents.py`, `run_evaluation.py` | Cap docs or questions |
| `--only text_reports` | `generate_questions.py`, `run_evaluation.py` | Single dataset |
| `--resume` | `run_evaluation.py` | Continue interrupted eval |

Set `evaluation.mode: retrieval_only` in the config to skip LLM answers (retrieval
metrics only).

### A/B — this model vs the previous model

```bash
# 1) run the eval on the PREVIOUS model, then snapshot its metrics:
cp outputs/metrics.json outputs/baseline_metrics.json
# 2) switch the model (ops/ws-llm-switch.sh …), re-run the eval to regenerate metrics.json
python scripts/compare_runs.py               # diff current vs baseline → outputs/ab_comparison.{csv,md}
```

`compare_runs.py` flags each metric per scope as 🟢 improved / 🔴 regressed / ⚪
neutral (quality higher-is-better; latency lower-is-better; thresholds in
`config.yaml → evaluation.ab`).

### OCR observability (server side)

The ingest route now persists `doc_lane` (`deterministic` | `pixelrag` |
`unlimited-ocr` | `qwen9b`) alongside `ocr_used`, `page_count`, `source_kind` in
each file's meta. `check_ocr.py` reads these back to decide whether OCR truly
fired. Server env that controls OCR: `SHINRAI_OCR_URL` (sidecar PaddleOCR),
`SHINRAI_DOC_LANE` (default `pixelrag`), `SHINRAI_UNLIMITED_OCR_URL`.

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
python scripts/generate_report.py       # → reports/evaluation_report_ja.md + report.{md,html} + charts/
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
evaluation/outputs/ocr_report.csv         OCR preflight + per-document OCR verdicts
evaluation/outputs/ab_comparison.{csv,md}   A/B diff vs baseline_metrics.json
evaluation/reports/evaluation_report_ja.md  日本語正式報告書（要旨・実施内容・OCR・A/B・判定・付録）
evaluation/reports/report.{md,html}       English report + charts (PDF-ready MD via `pandoc`)
evaluation/logs/*.log                     per-script logs
```

The `run_evaluation` step writes `retrieval_debug.csv` (improvement: retrieval
debugging); `compute_metrics` writes `document_metrics.csv`, `failure_analysis.csv`,
and `chunk_statistics.csv` (per-document metrics, failure classification, chunk
analysis) in addition to `metrics.{csv,json}`. `generate_report` folds all of them
into a **Japanese enterprise report** (`evaluation_report_ja.md`: 要旨・実施内容・OCR検証・
A/B比較・合否判定・改善提案・付録) plus the English 11-section report. The six commands
and their primary outputs are unchanged — everything above is additive.

**Failure categories:** `Timeout`, `Parser failure`, `No relevant chunk retrieved`,
`Wrong retrieval`, `Wrong citation`, `Hallucination`, `Wrong answer`, `Unknown`.

## Notes

- **Windows / laptop memory (OCR OOM):** Do NOT run ingest + OCR together in
  Docker on a RAM-limited machine — PaddleOCR (~1.5 GB/model) + 300-dpi page
  renders (~25 MB/page) exhausts the Docker VM. Use the split stack:
  ```powershell
  # Terminal 1 — OCR only (light compose)
  cd projects/shinrai/ingest
  docker compose -f docker-compose.ocr-only.yml up -d --build

  # Terminal 2 — ingest on the HOST (not Docker)
  cd projects/shinrai/ingest
  $env:SHINRAI_OCR_URL = "http://127.0.0.1:8829/ocr"
  $env:SHINRAI_INGEST_DPI = "150"       # corporate PDFs are built at 150 dpi
  $env:SHINRAI_LAYOUT_MODE = ""         # skip ODL JVM unless you need tables
  uv run python -m uvicorn shinrai_ingest.server:app --host 0.0.0.0 --port 8209
  ```
  Also set Docker Desktop → Settings → Resources → Memory to **≥ 6 GB** if you
  keep OCR in Docker. `evaluation/config.yaml` already uses `ingest.concurrency: 1`.
  For 100×25pp docs, expect **many hours** — run overnight.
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
