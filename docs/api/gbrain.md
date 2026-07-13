---
title: GBrain — API Reference
tags:
  - gbrain
  - api
  - rag
---

# GBrain — API Reference

Full endpoint reference for the GBrain retrieval brain (`shinrai_gbrain`, base URL
`http://<host>:8210`). All handlers live in
`projects/shinrai/brain/shinrai_gbrain/server.py`. For the retrieval algorithm see
[../architecture/gbrain.md](../architecture/gbrain.md); for how to run the service
see [../services/gbrain.md](../services/gbrain.md).

!!! note "Plan vs implementation drift"
    `docs/GBRAIN-PLAN.md` §2 only specs `/health`, `/index`, `/search`, and
    `/documents/delete`. The `/document/text`, `/embedding/registry`, and the whole
    `/memory/*` lane are **additive beyond the original plan** (memory v2, per
    `docs/MEMORY-ARCHITECTURE.md`). The `factory` product value is also newer than
    the plan. Code is authoritative.

## Conventions

- All bodies are JSON objects; a non-object or unparseable body → `422`.
- Namespace is always `(tenant_id, product)`; `product` must be exactly
  `corporate`, `education`, or `factory` (`guards.require_ns`).
- Errors: a `GuardRejection` returns its status with
  `{"error": {"en": "...", "ja": "..."}}`; an `NsIntegrityError` (engraving or
  embedding-profile mismatch) returns `500` fail-closed.

| Status | Meaning |
|---|---|
| `200` | Success |
| `422` | Guard rejection — missing/invalid ns, doc_id, query, chunks, facts, limits |
| `503` | Embed backend unavailable at an ingest endpoint (fail-closed, nothing stored) |
| `500` | `NsIntegrityError` — namespace file engraving or embedding profile mismatch |

---

## Operational endpoints

### GET `/health`

Liveness + capability report.

- **Request:** none.
- **Response:** `{ok, service, version, graph_enabled, embed_configured, rerank_configured, embedding_registry}`.

```bash
curl -s http://127.0.0.1:8210/health
```

### GET `/embedding/registry`

Operator-facing embedding registry (not a router — GBrain still talks to one
`SHINRAI_EMBED_URL`).

- **Request:** none.
- **Response:** `registry_payload()` → `{active_model, active_dim, env, candidates[]}`,
  where each candidate is `{model_id, dimension, status, notes}`. Default active
  model `BAAI/bge-m3`; overridable via `SHINRAI_EMBED_MODEL`.

```bash
curl -s http://127.0.0.1:8210/embedding/registry
```

---

## Document lane

### POST `/index`

Embed + transactional, idempotent document replace. Embeds **first**; only a
fully-embedded set touches the store.

Request JSON:

| Field | Type | Notes |
|---|---|---|
| `tenant_id` | string | required |
| `product` | string | `corporate` / `education` / `factory` |
| `document_id` | string | required, ≤256 chars |
| `title` | string | clamped to 1024 chars, control chars stripped |
| `source_kind` | string | ≤64 chars, else defaults to `"text"` |
| `chunks[]` | array | `{index, content, char_start?, char_end?, page_start?, page_end?, page_number?, bbox?}`; ≤5000 |
| `tables[]` | array? | `{table_index, markdown\|raw_text, page_number?, bbox?}`; ≤1000 |

- **Response:** `{ok, document_id, chunks_indexed}`.
- **Status:** `422` malformed chunks / empty ("nothing to index"); malformed
  tables silently skipped; `503` embed down (store untouched); `500` NsIntegrity.

```bash
curl -s -X POST http://127.0.0.1:8210/index \
  -H 'Content-Type: application/json' \
  -d '{
    "tenant_id": "acme",
    "product": "corporate",
    "document_id": "doc-42",
    "title": "Employee Handbook",
    "source_kind": "pdf",
    "chunks": [
      {"index": 0, "content": "Vacation policy ...", "char_start": 0, "char_end": 120, "page_number": 3, "bbox": [72.0, 90.0, 520.0, 140.0]}
    ],
    "tables": []
  }'
```

### POST `/document/text`

Concatenated extracted text GBrain already holds for one document — the preview
path for office formats (docx/xlsx) that render blank. ns-gated exactly like
`/index`.

- **Request:** `{tenant_id, product, document_id}`.
- **Response:** `{ok, document_id, text, char_count, truncated}`. `text` is chunk
  contents joined by blank lines, capped at `MAX_DOCUMENT_TEXT_CHARS=200000`
  (`truncated=true` when clipped). Unknown document → empty text, not an error.
- **Status:** `422` invalid ns/doc_id; `500` NsIntegrity.

```bash
curl -s -X POST http://127.0.0.1:8210/document/text \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme","product":"corporate","document_id":"doc-42"}'
```

### POST `/search`

Hybrid retrieval: dense (bge-m3 brute-force cosine) + BM25 (Sudachi FTS5) → RRF
(`k=60`, `0.7`/`0.3`) → bge-reranker `top_k`.

Request JSON:

| Field | Type | Notes |
|---|---|---|
| `tenant_id` | string | required |
| `product` | string | required |
| `query` | string | required, ≤4000 chars |
| `top_k` | int? | `1..50`, default `8` |
| `document_id` | string? | scopes grounding to one document |
| `evidence_types[]` | array? | keep only these; if absent, `"memory"` is excluded |

- **Response:** `{results[], dense_used, rerank_used}`. Each result carries the
  full citation substrate: `chunk_id, document_id, title, chunk_index, content,
  char_start, char_end, page_start, page_end, evidence_type, table_index, bbox,
  score`.
- **Status:** `422` invalid ns/query/top_k; embed down → `200` with
  `dense_used=false` (BM25-only); rerank down → `200` with `rerank_used=false`
  (RRF order); `500` NsIntegrity.

```bash
curl -s -X POST http://127.0.0.1:8210/search \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme","product":"corporate","query":"有給休暇 何日","top_k":5}'
```

### POST `/documents/delete`

Delete a document and its chunks (FK CASCADE).

- **Request:** `{tenant_id, product, document_id}`.
- **Response:** `{ok, removed}` (`removed` = rows/document deleted).
- **Status:** `422` invalid ns/doc_id; `500` NsIntegrity.

```bash
curl -s -X POST http://127.0.0.1:8210/documents/delete \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme","product":"corporate","document_id":"doc-42"}'
```

---

## Memory lane (memory v2 / "M-A")

Durable per-namespace semantic facts, separate from doc RAG. Facts are short
statements (≤2000 chars), not documents. Retrieval mirrors the doc stack over
`mem_facts` / `mem_facts_fts`.

### POST `/memory/remember`

Upsert semantic facts (embed-first, like `/index`).

Request JSON:

| Field | Type | Notes |
|---|---|---|
| `tenant_id`, `product` | string | required |
| `facts[]` | array | `{content, fact_id?, source_ref?}`; 1..64 per call |

`fact_id` is caller-supplied for stable collapse; when absent a deterministic
`fact:<sha256[:32]>` of trimmed content is derived so identical facts dedup.

- **Response:** `{ok, stored, outcomes, facts}` — `outcomes` counts per store
  result (e.g. inserted vs updated); `facts` is the namespace fact total.
- **Status:** `422` invalid facts; `503` embed down (nothing stored); `500` NsIntegrity.

```bash
curl -s -X POST http://127.0.0.1:8210/memory/remember \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme","product":"corporate","facts":[{"content":"The CFO is Yamada.","source_ref":"thread:918"}]}'
```

### POST `/memory/recall`

Hybrid retrieval over the facts lane (active-only; tombstoned facts excluded).

- **Request:** `{tenant_id, product, query, top_k?}` (`top_k` `1..50`, default `8`).
- **Response:** `{results[]{fact_id, content, source_ref, first_seen, last_seen, score}, dense_used, rerank_used}`. Recall bumps `last_used` on returned facts.
- **Status:** `422` invalid ns/query; embed down → `dense_used=false`; rerank down → `rerank_used=false`.

```bash
curl -s -X POST http://127.0.0.1:8210/memory/recall \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme","product":"corporate","query":"who is the CFO","top_k":5}'
```

### POST `/memory/list`

List active facts for the panel — a listing, not a `top_k` retrieval.

- **Request:** `{tenant_id, product, limit?}` — `limit` is an integer `1..200`,
  default `50`. (Deliberately **not** `clamp_top_k`, which caps at 50 and would
  `422` a larger panel request.)
- **Response:** `{facts[]{fact_id, content, source_ref, first_seen, last_seen, last_used}}`.
- **Status:** `422` invalid ns or `limit` outside `1..200`.

```bash
curl -s -X POST http://127.0.0.1:8210/memory/list \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme","product":"corporate","limit":100}'
```

### POST `/memory/forget`

Soft-tombstone a fact (sets `invalidated_at`).

- **Request:** `{tenant_id, product, fact_id}` (`fact_id` non-empty, ≤256 chars).
- **Response:** `{ok, forgotten}` (`forgotten` = whether a matching active fact was tombstoned).
- **Status:** `422` invalid ns or `fact_id`.

```bash
curl -s -X POST http://127.0.0.1:8210/memory/forget \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme","product":"corporate","fact_id":"fact:ab12..."}'
```

## Related

- [../architecture/gbrain.md](../architecture/gbrain.md) — module internals, storage, degrade table
- [../services/gbrain.md](../services/gbrain.md) — running the service, health, backends
- [../pipelines/rag.md](../pipelines/rag.md) — how these endpoints compose into the RAG flow
