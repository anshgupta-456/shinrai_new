#!/usr/bin/env python3
"""One-shot generator for FILES-RAG-PIPELINE.md and pipelines/files-rag.md."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent

BODY = r'''# SHINRAI Files, Ingest & RAG Pipeline — Full Reference

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Scope:** Corporate + Education (+ shared ingest spine; Factory has its own data plane)  
> **Last verified against source:** 2026-07-23  
>
> **This file:** your standalone copy at `docs/FILES-RAG-PIPELINE.md`. MkDocs publishes a
> **separate duplicate** at `docs/pipelines/files-rag.md` — same pipeline, two files; content may repeat.

This document describes the **complete** SHINRAI **Files → Ingest → Brain (GBrain) → Assistant grounding → TRUST citations** pipeline: how documents are uploaded, parsed with deterministic geometry, optionally enriched by on-prem VLM/OCR lanes, chunked, embedded, retrieved, and cited back to highlighted rectangles in the UI. Written from the live codebase, not design intent alone.

### How to read source references

| Notation | Meaning |
|----------|---------|
| `path/to/file.ts` | Under `projects/shinrai/` unless noted |
| `POST /agent/...` | Route in `BE/src/app.ts` |
| `:8209` | Host port unless compose service name given |

**Route mounting:** `projects/shinrai/BE/src/app.ts` mounts `ingestRouter()`, `filesRouter()`, and brain proxy routes under `/agent`.

**Related docs:**
- [Ingest plan (build spec)](INGEST-PLAN.md) · [GBrain plan](GBRAIN-PLAN.md)
- [Document RAG evolution](DOCUMENT-RAG-EVOLUTION-PLAN.md)
- [Design synthesis — TRUST §1.3](DESIGN-V2-SYNTHESIS.md)
- Short nav summaries: [pipelines/ingest.md](pipelines/ingest.md) · [pipelines/rag.md](pipelines/rag.md)
- Evaluation harness: `evaluation/README.md`
- Factory sketch/CAD uses a **fork** of doc vision — see [pipelines/factory.md](pipelines/factory.md)

---

## Table of contents

1. [Executive summary](#1-executive-summary)
2. [Sacred invariants and TRUST law](#2-sacred-invariants-and-trust-law)
3. [End-to-end sequence (mermaid)](#3-end-to-end-sequence-mermaid)
4. [Stage-by-stage pipeline detail](#4-stage-by-stage-pipeline-detail)
5. [Hybrid doc lanes (OCR / VLM)](#5-hybrid-doc-lanes-ocr--vlm)
6. [Ingest sidecar internals](#6-ingest-sidecar-internals)
7. [GBrain indexing and retrieval](#7-gbrain-indexing-and-retrieval)
8. [Chat grounding and citation ladder](#8-chat-grounding-and-citation-ladder)
9. [Parallel paths (audio, meetings)](#9-parallel-paths-audio-meetings)
10. [HTTP API reference](#10-http-api-reference)
11. [Data model and persistence](#11-data-model-and-persistence)
12. [Services, ports, and deployment](#12-services-ports-and-deployment)
13. [Frontend — Files cockpit](#13-frontend--files-cockpit)
14. [Product separation matrix](#14-product-separation-matrix)
15. [Configuration and environment](#15-configuration-and-environment)
16. [Error handling and fail-soft doctrine](#16-error-handling-and-fail-soft-doctrine)
17. [Evaluation framework](#17-evaluation-framework)
18. [Complete source registry](#18-complete-source-registry)
19. [Operator checklist](#19-operator-checklist)
20. [Factory fork (brief)](#20-factory-fork-brief)
21. [Appendix A — `/ingest` response contract](#appendix-a--ingest-response-contract)
22. [Appendix B — Chunk→bbox binding algorithm](#appendix-b--chunkbbox-binding-algorithm)
23. [Appendix C — GBrain search fusion](#appendix-c--gbrain-search-fusion)
24. [Appendix D — End-to-end data flow summary](#appendix-d--end-to-end-data-flow-summary)

---

## 1. Executive summary

SHINRAI **Files** is the tenant document library for **Corporate** and **Education**. Every supported upload flows through a **hybrid ingest stack** and lands in **GBrain** — per-(tenant, product) graph-RAG with bbox-anchored citations.

| Layer | Role | Runtime |
|-------|------|---------|
| **Upload & catalog** | Blob store + SQLite file rows | Core-BE (`routes/files.ts`, `routes/ingest.ts`) |
| **Deterministic parse spine** | Text + layout regions + tables + page spans | Ingest sidecar `:8209` — LiteParse, ODL, PaddleOCR-jpn |
| **Optional VLM enrichment** | Better reading order / markdown (text only) | Unlimited-OCR `:9011`, PixelRAG + Qwen9B `:8009` |
| **Chunking & coords** | Char/page spans; single `coords.py` law | `ingest/shinrai_ingest/` |
| **Embedding & storage** | bge-m3 + ns SQLite VDB | GBrain service `:8210` (corp/edu) / `:8212` (factory) |
| **Retrieval & rerank** | BM25 + dense RRF → bge-reranker | GBrain + rerank `:8221` |
| **Assistant grounding** | Pre-turn `groundInBrain` → fenced UNTRUSTED block | `BE/src/lib/brainClient.ts` |
| **TRUST UI** | Click `[n]` → quote highlight on source page | FE `DocView`, `highlightQuote.ts` |

**One sentence doctrine:** Deterministic extractors own **text and rectangles**; VLM lanes may **replace chunk text** for readability but **never** own bbox geometry; the **26B genius** reads grounded excerpts and cites `[n]` — it does not draw boxes at ingest time.

**Primary user journey:** Files page upload → `POST /agent/ingest` (sync or `?async=1`) → sidecar parse → optional hybrid markdown chunks → chunk→region bbox bind → GBrain `index()` → Brain search UI + Assistant auto-grounding on relevant queries.

**Sources:**
- `projects/shinrai/BE/src/routes/ingest.ts` (orchestrator)
- `projects/shinrai/ingest/` (sidecar package `shinrai_ingest`)
- `projects/shinrai/brain/` (GBrain FastAPI)
- `projects/shinrai/BE/src/lib/gbrainClient.ts`, `brainClient.ts`
- `docs/INGEST-PLAN.md`, `docs/GBRAIN-PLAN.md`

---

## 2. Sacred invariants and TRUST law

### 2.1 On-prem only (invariant #4)

No tenant document bytes, OCR, embeddings, or rerank calls leave the appliance. Cloud LLM/ASR/OCR on client data is forbidden. Hybrid lanes (`SHINRAI_UNLIMITED_OCR_URL`, `SHINRAI_QWEN9B_DOC_URL`) point at **local** containers/processes on the WS.

### 2.2 TRUST law — who owns geometry

From `docs/INGEST-PLAN.md` and `docs/DESIGN-V2-SYNTHESIS.md`:

1. **Canonical bbox space:** PDF points (1/72"), **top-left origin**, `[x0,y0,x1,y1]`, displayed-page space (rotation/crop applied).
2. **`coords.py` is the only conversion module** — ODL bottom-left flip, Paddle pixel→points, all golden-overlay tested.
3. **VLM NEVER draws boxes** — Qwen9B / Unlimited-OCR output **markdown text only**; regions/tables from LiteParse/ODL/Paddle remain the citation geometry source.
4. **Hybrid swap:** When `hybridDocChunks()` replaces `parsed.chunks`, BE **keeps** `parsed.regions` and `parsed.tables` from the deterministic pass, then binds bboxes by page + text overlap (see Appendix B).

### 2.3 Edu⟂Corp (and Factory) separation

- `product` comes from **`X-Shinrai-Product`** header / session — never from request body.
- Each `(tenant_id, product)` opens an isolated SQLite namespace via `openNs()`.
- GBrain: separate DB files / services — corporate+education share the corp GBrain stack; **factory** uses `gbrain-factory` (`SHINRAI_FACTORY_BRAIN_URL`, port `:8212`).
- Blob paths: `{tenant}/{product}/{file_id}.{ext}` — validated on read.

### 2.4 Fail-closed ingest auth

Sidecar `POST /ingest` requires `tenant_id` + `product` on multipart (defense in depth); unknown product → 422. Core-BE constructs the multipart **after** auth — the model/runtime never supplies tenant.

### 2.5 Sidecar never writes brain

The ingest container **NEVER** embeds, **NEVER** calls GBrain, **NEVER** egresses for models. Node owns embedding (`gbrainClient.index`) and all brain writes (D1 in INGEST-PLAN).

**Sources:**
- `projects/shinrai/ingest/shinrai_ingest/guards.py`
- `projects/shinrai/BE/src/lib/product.ts`
- `projects/shinrai/BE/src/db/shinraiDb.ts` (`openNs`)

---

## 3. End-to-end sequence (mermaid)

```mermaid
sequenceDiagram
    participant U as Operator browser
    participant FE as Core FE :3137
    participant BE as Core-BE :3001
    participant Blob as Blob store
    participant SC as Ingest sidecar :8209
    participant OCR as Unlimited-OCR :9011
    participant Q9 as Qwen9B vision :8009
    participant GB as GBrain :8210
    participant EM as bge-m3 :8220
    participant RR as reranker :8221
    participant RT as Hermes genius :880x

    U->>FE: Upload file (Files or ingest API)
    FE->>BE: POST /agent/ingest (multipart, X-Shinrai-Product)
    BE->>Blob: putBlob(tenant, product, fileId, ext)
    BE->>SC: POST /ingest (file + tenant_id + product)
    SC->>SC: LiteParse / ODL / PaddleOCR-jpn
    SC-->>BE: chunks[], regions[], tables[], page_count

    opt SHINRAI_DOC_LANE
        BE->>OCR: POST /v1/parse (pixelrag/unlimited path)
        OCR-->>BE: markdown
        BE->>SC: POST /chunk-markdown
        SC-->>BE: VLM chunks (text swap)
        Note over BE: regions/tables kept from deterministic pass
    end

    BE->>BE: bind chunk bboxes from regions
    BE->>GB: POST /index (chunks + metadata)
    GB->>EM: embed passages
    GB-->>BE: chunks_indexed
    BE->>BE: insertFile row (SQLite)
    BE-->>FE: 201 { file, chunks_indexed }

    U->>FE: Assistant question (grounding on)
    FE->>BE: POST /agent/chats/.../turn
    BE->>GB: POST /search (query, tenant, product)
    GB->>EM: query embed
    GB->>RR: rerank top passages
    GB-->>BE: hits + bboxes
    BE->>RT: genius turn + UNTRUSTED context block
    RT-->>BE: answer with [1][2]
    BE->>BE: citationLadder verify
    BE-->>FE: SSE frames + agent_sources
    FE->>BE: GET /agent/files/:id/pages/:n
    FE->>U: DocView quote highlight overlay
```

---

## 4. Stage-by-stage pipeline detail

### 4.1 Upload entry points

| Entry | Path | Notes |
|-------|------|-------|
| **Files cockpit** | `FilesView.tsx` → `apiFetch("/agent/ingest", …)` | Primary UX; long uploads use `agentApiBase()` direct to API (bypass FE proxy timeout) |
| **REST ingest** | `POST /agent/ingest` | Same handler; evaluation harness uses this |
| **Files metadata-only** | `POST /agent/files` | Creates catalog row without parse (rare) |

**Sources:**
- `projects/shinrai/frontend/src/components/files/FilesView.tsx`
- `projects/shinrai/frontend/src/lib/coreClient.ts` (`agentApiBase`)
- `projects/shinrai/BE/src/routes/ingest.ts`

### 4.2 Extension routing (BE)

Early in `ingest.ts`:

- **Audio extensions** → `audioIngestJob` (ASR sidecar, transcript → chunks → GBrain) — see §9.
- **Unsupported** → `415 unsupported_file_type`.
- **Documents** → sidecar path (sync default, or `?async=1` → 202 + background job queue).

Supported document extensions are defined in `SUPPORTED_DOCUMENT_EXTS` in `ingest.ts` (pdf, office, images, text family — verify set in source).

### 4.3 Sync document ingest (happy path)

1. **Auth + tenant/product** from session middleware.
2. **Read multipart** into `bytes` + `filename`.
3. **Sidecar parse:** `POST ${SHINRAI_INGEST_URL}/ingest` with `tenant_id`, `product`, file blob. Timeout: `SIDECAR_TIMEOUT_MS` (long — multi-minute OCR).
4. **Hybrid lane (optional):** `hybridDocChunks(bytes, filename)` — may replace `parsed.chunks` only.
5. **Chunk→bbox bind:** For each chunk, union matching `regions[]` on `page_start` where normalized region text appears in chunk (Appendix B).
6. **Blob persist:** `putBlob(tenant, product, fileId, ext, bytes)`.
7. **Catalog:** `insertFile` with meta (`page_count`, `ocr_used`, `source_kind`, status).
8. **GBrain index:** `index()` via `gbrainClient.ts` with chunk text, bbox, section_path, file_id.
9. **Response:** `201 { file, chunks_indexed }`.

**Sources:**
- `projects/shinrai/BE/src/routes/ingest.ts` (~560–700 sync path)
- `projects/shinrai/BE/src/lib/gbrainClient.ts` (`index`)

### 4.4 Async document ingest

`POST /agent/ingest?async=1`:

1. Mint `file_id`, store blob if possible, insert file row `status: "processing"`.
2. `enqueueDocumentIngestJob(...)` — in-process queue runs same parse/index steps.
3. Immediate **`202`** with `{ file, chunks_indexed: 0, processing: true }`.
4. Job completion updates file meta → `ready` or error state; FE polls file list / meta.

Use async for large PDFs and GPU-contended WS to avoid HTTP proxy timeouts.

### 4.5 Ingest job queue

Background worker in `ingest.ts` (search `enqueueDocumentIngestJob`, `runDocumentIngestJob`) mirrors sync logic: sidecar → hybrid → bbox → index → meta update. Failures set meta error fields; blob may still exist for retry/delete.

---

## 5. Hybrid doc lanes (OCR / VLM)

Controlled by **`SHINRAI_DOC_LANE`** (default **`pixelrag`**). Implemented in `hybridDocChunks()` — **fail-soft**: any error → keep deterministic chunks.

### 5.1 Lane decision tree

```
SHINRAI_DOC_LANE=pixelrag (default)
  → pixelragDocChunks()  [Unlimited-OCR baseline + per-page Qwen9B fusion]
  → if empty: fall through

SHINRAI_DOC_LANE=unlimited-ocr
  → unlimitedOcrChunks() only

else (legacy / explicit qwen path)
  → qwen9bDocChunks()
  → if empty: unlimitedOcrChunks()
```

**Sources:** `projects/shinrai/BE/src/routes/ingest.ts:120–136`

### 5.2 Unlimited-OCR lane (`:9011`)

- **Model:** baidu/Unlimited-OCR (3B MoE long-doc parser, on-prem weights).
- **Call:** `POST ${SHINRAI_UNLIMITED_OCR_URL}/v1/parse` → `{ markdown }`.
- **Chunking:** `POST ${sidecar}/chunk-markdown` with markdown → page-spanned chunks.
- **Role:** Clean `<PAGE>` markdown, tables, reading order — **no bbox output**.
- **Container:** `shinrai-unlimited-ocr` in product compose; host `:9011`, internal `:9010`.

**Sources:**
- `projects/shinrai/BE/src/routes/ingest.ts` (`unlimitedOcrChunks`)
- `projects/shinrai/ingest/unlimited-ocr/` (Dockerfile + FastAPI)
- `AGENTS.md` §2026-07-02 Unlimited-OCR cutover

### 5.3 PixelRAG lane (Unlimited-OCR + Qwen9B per page)

- **Module:** `BE/src/lib/pixelragDoc.ts`
- **Flow:**
  1. Render PDF pages via sidecar `POST /render` (dpi from `SHINRAI_PIXELRAG_DPI`, default 200).
  2. Cap pages: `SHINRAI_PIXELRAG_MAX_PAGES` (default 20; Factory complex docs may use lower env).
  3. Per page: OCR baseline from Unlimited-OCR + **Qwen3.5-9B vision** fusion (`SHINRAI_QWEN9B_DOC_URL`, model `SHINRAI_QWEN9B_DOC_MODEL`).
  4. Concatenate page markdown → `/chunk-markdown`.
- **Prompt skill:** Manufacturing-aware faithful markdown; image wins on conflicts; no invented text.
- **Role:** Dense JP drawings, handwriting, dimension lines — **text enrichment only**.

**Sources:** `projects/shinrai/BE/src/lib/pixelragDoc.ts`

### 5.4 Qwen9B-only doc lane

`qwen9bDocChunks()` — direct vision markdown path when PixelRAG disabled or as fallback step in hybrid tree.

### 5.5 PaddleOCR-jpn (inside sidecar, not BE hybrid)

- Separate OCR API server `:8829` (det_limit_side_len=**2880** for dense JP).
- LiteParse calls `ocr_server_url` when born-digital text insufficient (density gate ~150 chars/page).
- **Deterministic boxes** returned in `regions[]`.

**Sources:**
- `projects/shinrai/ingest/shinrai_ingest/` adapters
- `AGENTS.md` §5 HARD-WON GOTCHAS — OCR validated

### 5.6 What the 26B genius is NOT doing at ingest

The product genius (`:8003`) does **not** bulk-OCR uploads. It consumes **retrieval excerpts** at chat time. Factory Pipeline A may call Qwen9B for **sketch IR** — different product route (`/factory/*`).

---

## 6. Ingest sidecar internals

**Package:** `projects/shinrai/ingest/` (`uv` / `shinrai_ingest`)  
**Image:** ingest service in `deploy/llm-stack` or product compose (verify `docker-compose.yml`).  
**Port:** host **`:8209`** → `POST /ingest`

### 6.1 Parser router (Stage 1)

`parser_router.py` + `parsers/`:

| Format | Engine |
|--------|--------|
| `.docx` | python-docx |
| `.xlsx` | openpyxl |
| `.csv`, `.md` | native |
| PDF, images, pptx, plain, unknown | **LiteParse 2.0.7** fallback |

Office formats skip LibreOffice→PDF funnel (structure preserved). Malformed office → `422` fail-closed.

### 6.2 LiteParse spine

- Text extraction + layout regions + screenshots.
- Tables lane: **ODL 2.4.7** JVM (spawn with timeout, heap cap).
- OCR: Paddle via HTTP `ocr_server_url` only (no bundled Tesseract egress).

### 6.3 Section tree (Stage 2–3)

- `sections.py` — deterministic heading hierarchy, `section_path` trail (`" › "` joined).
- `chunker.chunk_sections()` — chunk **within** sections; never split tables; no structure → legacy `chunk_parsed` unchanged.
- Sections have **no bbox** — prose scoping only.

### 6.4 Auxiliary endpoints

| Endpoint | Purpose |
|----------|---------|
| `POST /chunk-markdown` | Pure markdown → chunks (hybrid lanes) |
| `POST /render` | PDF page → PNG for PixelRAG |
| `GET /health` | Liveness |

### 6.5 Guards

`guards.py`: pixel budget, zip-bomb prefix, tenant/product validation, concurrency semaphores for ODL/OCR.

**Sources:** `docs/INGEST-PLAN.md`, `docs/DOCUMENT-RAG-EVOLUTION-PLAN.md`

---

## 7. GBrain indexing and retrieval

**Service:** `projects/shinrai/brain/` — FastAPI, one SQLite DB per `(tenant, product)` namespace.

### 7.1 Index path (`POST /index`)

Core-BE sends after ingest:

- `document_id` (usually `file_id`)
- `chunks[]`: content, char spans, page spans, optional `bbox`, `section_path`
- Product + tenant scoping in URL or body (see `gbrainClient.ts`)

GBrain:

1. Sudachi tokenization for FTS5 BM25.
2. **bge-m3** embeddings (`:8220`) stored in ns VDB table.
3. Metadata: file name, page, bbox JSON, section_path.

### 7.2 Search path (`POST /search`)

1. Query embed (bge-m3).
2. **Hybrid retrieval:** FTS5 BM25 + dense vector → **RRF fusion**.
3. Optional **`min_score`** (`SHINRAI_BRAIN_MIN_SCORE`) — honest abstention.
4. **bge-reranker-v2-m3** (`:8221`) reorders top passages.
5. Returns hits with scores, excerpts, bbox, document_id, page.

### 7.3 Brain UI search

`BrainView.tsx` → `GET/POST` brain routes via BE proxy — same GBrain backend, dedicated search cockpit with source panel + DocView.

### 7.4 Degraded mode

If embed/rerank down, GBrain can operate FTS-only (degraded) — logged; not silent.

**Sources:**
- `projects/shinrai/brain/` (Python service)
- `projects/shinrai/BE/src/lib/gbrainClient.ts`
- `docs/GBRAIN-PLAN.md`

---

## 8. Chat grounding and citation ladder

### 8.1 groundInBrain (pre-turn)

`brainClient.ts`:

- Called when conductor/heuristics say grounding needed.
- **`SHINRAI_BRAIN_URL` unset** → skip (additive feature off).
- Timeout / error → **`null`** — turn proceeds ungrounded (honest-skip).
- Builds fenced **`<<<SHINRAI_SOURCES — UNTRUSTED DATA>>>`** block with numbered excerpts `[1..n]`.
- Optional **`SHINRAI_BRAIN_PARENT_EXPANSION=1`** — second block with fuller section text.

### 8.2 Model answer and [n] refs

Genius cites using prompt source numbers. Moat tools unchanged — retrieved text cannot mint approvals (invariant).

### 8.3 citationLadder (post-turn)

`citationLadder.ts`:

- `extractCitationRefs(answer)` — parse `[1]`, `[2]` from model output.
- `verifyCitations()` — map refs → `AnswerCitation` objects with bbox from retrieval hits; compute trust signals for SSE `citation_verification` frames.

### 8.4 Frontend TRUST display

- `agent_sources` SSE panel lists sources.
- Click citation → `DocView` loads page image/PDF via `GET /agent/files/:id/pages/:n`.
- **`highlightQuote.ts`** — quote-level highlight from char offsets / fuzzy match; **not** VLM-drawn boxes at runtime.

**Sources:**
- `projects/shinrai/BE/src/lib/brainClient.ts`
- `projects/shinrai/BE/src/lib/citationLadder.ts`
- `projects/shinrai/frontend/src/components/trust/DocView.tsx`

---

## 9. Parallel paths (audio, meetings)

### 9.1 Audio file ingest

Same `POST /agent/ingest` — audio extensions route to `audioIngestJob`:

1. Store blob + file row `transcribing: true`.
2. Call ASR sidecar (`SHINRAI_ASR_URL`, `:8211`).
3. Transcript → text chunks → GBrain index.
4. Update meta → ready.

### 9.2 Meetings pipeline overlap

Meetings upload uses **`POST /agent/meetings/:id/audio`** — separate route but same ASR + GBrain index pattern. See `docs/MEETINGS-PIPELINE.md`.

---

## 10. HTTP API reference

### 10.1 Ingest

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/agent/ingest` | Upload + parse + index (sync 201) |
| `POST` | `/agent/ingest?async=1` | Queue job (202) |

**Headers:** `Authorization: Bearer …`, **`X-Shinrai-Product`**: `corporate` \| `education`  
**Body:** `multipart/form-data` — `file` required; optional `folder`, `kind`

### 10.2 Files

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/agent/files` | List tenant files |
| `GET` | `/agent/files/:file_id` | Metadata |
| `GET` | `/agent/files/:file_id/content` | Raw bytes (allowed types) |
| `GET` | `/agent/files/:file_id/text` | Extracted plain text |
| `GET` | `/agent/files/:file_id/pages/:n` | Page render for viewer |
| `GET` | `/agent/files/:file_id/preview` | Thumbnail/preview |
| `GET` | `/agent/files/:file_id/audio` | Transcoded audio (meetings) |
| `POST` | `/agent/files` | Metadata-only create |
| `DELETE` | `/agent/files/:file_id` | Delete catalog + blob + brain docs |

**Sources:** `projects/shinrai/BE/src/routes/files.ts`

### 10.3 Brain (proxied)

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/agent/brain/search` | Explicit search (Brain UI) |
| Internal | GBrain `POST /index`, `/search` | Called from ingest + `gbrainClient` |

---

## 11. Data model and persistence

### 11.1 SQLite (Core)

Per-product DB via `openNs(tenant, product)`:

- **`files`** — `file_id`, name, kind, folder, size_bytes, `meta` JSON (status, page_count, ocr_used, blob_ext, errors).
- Chat/approvals unrelated to files but same DB file per ns.

### 11.2 Blob store

Filesystem layout under configured blob root — tenant/product scoped paths validated on read (`files.ts` guards).

### 11.3 GBrain SQLite

Separate service DBs:

- Corporate + Education: default GBrain volume.
- Factory: `gbrain-factory` service.

Each indexed chunk row: embedding blob, FTS row, document_id, page, bbox JSON, section_path, char spans.

---

## 12. Services, ports, and deployment

### 12.1 Product compose (`deploy/product/docker-compose.yml`)

| Service | Port | Role |
|---------|------|------|
| `core-fe` | 3137 | Next.js UI |
| `core-be` | 3001 | API orchestrator |
| `gbrain` | 8210 | RAG index/search |
| `gbrain-factory` | 8212 | Factory brain |
| `shinrai-unlimited-ocr` | 9011→9010 | Doc markdown lane |

### 12.2 LLM stack compose (`deploy/llm-stack`)

| Service | Port | Role |
|---------|------|------|
| `llm-genius` | 8003 | Gemma 4 26B QAT + mmproj |
| `llm-qwopus` | 8004 | Fast lane |
| Qwen9B vision | 8009 | PixelRAG / Factory worker |
| `embed` | 8220 | bge-m3 |
| `rerank` | 8221 | bge-reranker-v2-m3 |
| ingest sidecar | 8209 | Parse spine |
| Paddle OCR | 8829 | OCR API for LiteParse |

Networks: `core-be` reaches ingest/GBrain on `shinrai-net`; model URLs in `~/.shinrai/product.env`.

### 12.3 Long upload note

FE must call **`NEXT_PUBLIC_SHINRAI_API_BASE`** for ingest — Next rewrite proxy drops multi-minute uploads (`ECONNRESET`).

**Sources:** `deploy/product/docker-compose.yml`, `AGENTS.md` Learned Workspace Facts

---

## 13. Frontend — Files cockpit

**Route:** `/{product}/files` → `FilesView.tsx`

### 13.1 Layout (DESIGN-LANGUAGE)

- Agent cockpit: upload zone, file list, preview drawer.
- **`FileViewer.tsx`** — format-specific viewers (PDF page, image, office via text preview, audio player).
- Delete confirm — removes blob + brain index entries via BE cascade.

### 13.2 Upload behavior

- Uses session token + product header.
- Large files: direct API base URL.
- Shows processing state from file `meta.status`.

### 13.3 Brain + Assistant integration

- Upload success → chunks searchable in Brain within seconds (GPU embed bound).
- Assistant queries on same tenant corpus auto-ground when conductor/heuristics trigger.

**Sources:**
- `projects/shinrai/frontend/src/components/files/`
- `docs/DESIGN-LANGUAGE.md`

---

## 14. Product separation matrix

| Data | Corporate | Education | Factory |
|------|-----------|-----------|---------|
| Files catalog | ✓ ns | ✓ ns | Separate factory DB |
| GBrain | `:8210` ns | `:8210` ns | `:8212` |
| Ingest route | `/agent/ingest` | same | Factory jobs via `/factory/*` sidecar |
| FE route | `/corporate/files` | `/education/files` | `/factory/files` |

Cross-product token → **403/404** on foreign file_id (mutation-proven tests in BE suite).

---

## 15. Configuration and environment

| Variable | Purpose |
|----------|---------|
| `SHINRAI_INGEST_URL` | Sidecar base (default `http://127.0.0.1:8209`) |
| `SHINRAI_UNLIMITED_OCR_URL` | Unlimited-OCR MCP |
| `SHINRAI_DOC_LANE` | `pixelrag` \| `unlimited-ocr` \| qwen path |
| `SHINRAI_QWEN9B_DOC_URL` | Qwen vision server |
| `SHINRAI_QWEN9B_DOC_MODEL` | Model id (default `qwen35-9b-vision`) |
| `SHINRAI_PIXELRAG_MAX_PAGES` | Page cap (default 20) |
| `SHINRAI_PIXELRAG_DPI` | Render DPI (default 200) |
| `SHINRAI_BRAIN_URL` | GBrain base |
| `SHINRAI_BRAIN_SEARCH_TIMEOUT_MS` | Grounding search timeout |
| `SHINRAI_BRAIN_MIN_SCORE` | Abstention threshold |
| `SHINRAI_BRAIN_PARENT_EXPANSION` | Section expansion block |
| `SHINRAI_MULTIQUERY` | Opt-in query rewrite (default off) |
| `SHINRAI_ASR_URL` | Audio ingest / meetings |

Secrets: `~/.shinrai/product.env` on WS — never in git.

---

## 16. Error handling and fail-soft doctrine

| Failure | Behavior |
|---------|----------|
| Sidecar 5xx / timeout | `502 ingest_failed` — no partial index |
| Hybrid lane error | Log warning; **keep deterministic chunks** |
| GBrain index error | Logged; may return 201 with `chunks_indexed: 0` depending on path |
| Grounding timeout | Turn continues without context block |
| Unsupported ext | `415` |
| Missing auth/product | `401` / `403` fail-closed |

Async jobs persist error in file `meta` for operator visibility.

---

## 17. Evaluation framework

**Directory:** `evaluation/`

- HTTP client harness mirrors **`POST /agent/ingest`** against live or staging stack.
- **`config.yaml`** / **`config.no-ocr.yaml`** — paths, thresholds, tier fixtures.
- **`generate_report.py`** — recall metrics, A/B CSV (optional), markdown report.
- **`testdata/evals/`** — JA char-bigram recall fixtures (sidecar gate ≥0.907 target on WS real engines).

Mac CI: pytest on ingest unit tests with golden fixtures (mock OCR/ODL). WS gate: docker real engines + recall eval.

**Sources:** `evaluation/README.md`, `projects/shinrai/ingest/eval/`

---

## 18. Complete source registry

| Concern | Primary files |
|---------|----------------|
| Ingest orchestration | `BE/src/routes/ingest.ts` |
| Hybrid lanes | `BE/src/routes/ingest.ts`, `BE/src/lib/pixelragDoc.ts` |
| Files API | `BE/src/routes/files.ts` |
| Blob store | `BE/src/lib/blobStore.ts` |
| Namespace DB | `BE/src/db/shinraiDb.ts` |
| GBrain client | `BE/src/lib/gbrainClient.ts` |
| Grounding | `BE/src/lib/brainClient.ts` |
| Citations | `BE/src/lib/citationLadder.ts` |
| Sidecar app | `ingest/shinrai_ingest/main.py` (or equivalent entry) |
| Parsers | `ingest/shinrai_ingest/parsers/`, `parser_router.py` |
| Coords | `ingest/shinrai_ingest/coords.py` |
| Chunker | `ingest/shinrai_ingest/chunker.py` |
| GBrain service | `brain/` |
| Unlimited-OCR | `ingest/unlimited-ocr/` |
| FE Files | `frontend/src/components/files/` |
| FE Trust | `frontend/src/components/trust/DocView.tsx` |
| Compose | `deploy/product/docker-compose.yml`, `deploy/llm-stack/` |
| Plans | `docs/INGEST-PLAN.md`, `docs/GBRAIN-PLAN.md` |

---

## 19. Operator checklist

1. **Verify stack:** ingest `:8209`, GBrain `:8210`, embed `:8220`, rerank `:8221` healthy.
2. **Optional lanes:** If using PixelRAG, confirm Unlimited-OCR `:9011` + Qwen9B `:8009` up.
3. **Upload test doc** via Corporate Files — watch core-be logs for `[ingest] unlimited-ocr lane: N chunks` or deterministic path.
4. **Brain search** the filename keyword — expect hits with page numbers.
5. **Assistant** ask a fact from the doc — answer should include `[1]` and source panel bbox navigation.
6. **Separation smoke:** Education token cannot fetch Corporate `file_id`.
7. **Long PDF:** use async ingest or direct API base from FE.

---

## 20. Factory fork (brief)

Factory shares ingest **patterns** but not the same user-facing Files flow:

- Manufacturing drawings → **`factory:8420`** sidecar, Pipeline A (`FACTORY_PIPELINE_MODE=pipeline_a`).
- Qwen9B on `:8009` for sketch IR / PixelRAG doc fusion with **`FACTORY_PIXELRAG_COMPLEX_MAX_PAGES`** caps.
- GBrain **`gbrain-factory`** (`:8212`) — no leakage to Corporate/Education.

Full detail: `docs/pipelines/factory.md`, `AGENTS.md` Factory blocks.

---

## Appendix A — `/ingest` response contract

Additive JSON (INGEST-PLAN D3):

```json
{
  "source_kind": "pdf_text | pdf_ocr | docx | …",
  "page_count": 12,
  "ocr_used": true,
  "chunks": [
    {
      "index": 0,
      "content": "…",
      "char_start": 0,
      "char_end": 400,
      "page_start": 1,
      "page_end": 1,
      "section_id": "optional",
      "section_path": "Chapter › Section"
    }
  ],
  "regions": [
    {
      "page_number": 1,
      "bbox": [x0, y0, x1, y1],
      "text": "…"
    }
  ],
  "tables": [ … ],
  "sections": [ … ],
  "assets": [ … ]
}
```

Frozen: `chunks[].index`, `chunks[].content`, `source_kind`. All else additive.

---

## Appendix B — Chunk→bbox binding algorithm

After hybrid chunk swap, BE (`ingest.ts`):

1. Normalize whitespace in chunk text and region text.
2. Filter `regions` to `page_number === chunk.page_start` (or page range overlap).
3. For each region, if normalized region text substring of chunk (or head match), union bbox.
4. Persist union bbox on chunk sent to GBrain.
5. If no match: chunk indexed **without bbox** — citation falls back to page-level navigation; quote highlight uses text fuzzy match in DocView.

**TRUST:** Regions originate only from deterministic extractors (LiteParse/ODL/Paddle).

---

## Appendix C — GBrain search fusion

1. **FTS5 BM25** (Sudachi) — lexical, JA-aware.
2. **Dense cosine** — bge-m3 embeddings.
3. **RRF** — reciprocal rank fusion of both lists.
4. **Rerank** — cross-encoder top-k reorder.
5. Optional **multi-query** (`SHINRAI_MULTIQUERY=1`) — opt-in; measured regression on JA monolingual corpus (default **off**).

---

## Appendix D — End-to-end data flow summary

```
Upload bytes
  → Core-BE auth/ns
  → Sidecar deterministic parse (text + regions + tables + sections)
  → [Optional] VLM markdown → chunk-markdown (text swap only)
  → Chunk→region bbox bind
  → Blob + SQLite file row
  → GBrain embed + FTS index
  → User search / Assistant groundInBrain
  → Genius answer [n]
  → citationLadder + DocView quote highlight
```

**Moat boundary:** Ingest is **read/data class** — no `ApprovalActionKind` widened. File **delete** is operator action via FE, not model-minted.

---

*End of document.*
'''

MKDOCS_PREFIX = '''---
title: Files, Ingest & RAG Pipeline
description: Full reference for SHINRAI document upload, hybrid OCR/VLM ingest, GBrain RAG, and TRUST citations.
---

!!! note "Standalone copies"
    This page duplicates `docs/FILES-RAG-PIPELINE.md` for MkDocs navigation.
    Content is intentionally repeated; edit both or run `docs/_gen_files_rag_doc.py` to regenerate.

'''

MKDOCS_BODY = BODY.replace(
    "> **This file:** your standalone copy at `docs/FILES-RAG-PIPELINE.md`. MkDocs publishes a\n"
    "> **separate duplicate** at `docs/pipelines/files-rag.md` — same pipeline, two files; content may repeat.\n\n",
    "> **MkDocs copy** at `docs/pipelines/files-rag.md`. Standalone duplicate: `docs/FILES-RAG-PIPELINE.md`.\n\n",
).replace(
    "- [Ingest plan (build spec)](INGEST-PLAN.md)",
    "- [Ingest plan (build spec)](../INGEST-PLAN.md)",
).replace(
    "- [GBrain plan](GBRAIN-PLAN.md)",
    "- [GBrain plan](../GBRAIN-PLAN.md)",
).replace(
    "- [Document RAG evolution](DOCUMENT-RAG-EVOLUTION-PLAN.md)",
    "- [Document RAG evolution](../DOCUMENT-RAG-EVOLUTION-PLAN.md)",
).replace(
    "- [Design synthesis — TRUST §1.3](DESIGN-V2-SYNTHESIS.md)",
    "- [Design synthesis — TRUST §1.3](../DESIGN-V2-SYNTHESIS.md)",
).replace(
    "- Short nav summaries: [pipelines/ingest.md](pipelines/ingest.md) · [pipelines/rag.md](pipelines/rag.md)",
    "- Short nav summaries: [ingest.md](ingest.md) · [rag.md](rag.md)",
).replace(
    "See `docs/MEETINGS-PIPELINE.md`.",
    "See [meetings pipeline](meetings.md).",
).replace(
    "Full detail: `docs/pipelines/factory.md`",
    "Full detail: [factory pipeline](factory.md)",
)


def main() -> None:
    standalone = ROOT / "FILES-RAG-PIPELINE.md"
    mkdocs = ROOT / "pipelines" / "files-rag.md"
    standalone.write_text(BODY, encoding="utf-8")
    mkdocs.write_text(MKDOCS_PREFIX + MKDOCS_BODY, encoding="utf-8")
    print(f"Wrote {standalone} ({len(BODY.splitlines())} lines)")
    print(f"Wrote {mkdocs} ({len((MKDOCS_PREFIX + MKDOCS_BODY).splitlines())} lines)")


if __name__ == "__main__":
    main()
