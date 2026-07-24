---
title: RAG Pipeline
tags:
  - rag
  - gbrain
  - retrieval
  - citations
---

# RAG Pipeline

!!! tip "Full reference"
    For the complete Files → Ingest → RAG → TRUST stack (upload, hybrid lanes, grounding,
    citation ladder), see **[Files, Ingest & RAG Pipeline](files-rag.md)** or
    `docs/FILES-RAG-PIPELINE.md`.

The end-to-end retrieval data flow: **document upload → bbox-anchored chunks → hybrid
retrieval → citation-complete results → grounded generation in the BE**. GBrain itself
never generates and makes **zero LLM calls at query time**.

## The flow

```mermaid
graph LR
    subgraph Indexing
        UP[file upload] --> BE1[BE POST /agent/ingest]
        BE1 --> ING[ingest :8209<br/>chunks + tables + bboxes]
        ING --> BE2[BE embeds via contract]
        BE2 --> IDX[GBrain POST /index<br/>embed FIRST, then transactional replace]
    end
    subgraph Retrieval
        Q[query] --> D[dense lane<br/>bge-m3 cosine · pool 40]
        Q --> B[BM25 lane<br/>Sudachi FTS5 · pool 40]
        D --> R["RRF k=60 · 0.7/0.3 · pool 50"]
        B --> R
        R --> RR[bge-reranker top_k]
        RR --> RES["results + bbox + page/char spans<br/>dense_used / rerank_used flags"]
    end
    IDX -.-> D
    RES --> G[BE groundInBrain<br/>UNTRUSTED fence + agent_sources]
    G --> GEN[generation in the agent turn<br/>NOT in GBrain]
```

## Indexing (write path)

1. The BE receives the raw upload (`POST /agent/ingest`, max 25 MB) and forwards it as
   multipart to the [ingest sidecar](../architecture/ingest.md), which returns
   page-spanned, char-offset chunks + tables, each carrying **canonical bboxes**
   (PDF points, top-left origin).
2. The BE posts the payload to GBrain `POST /index` with `(tenant_id, product)`.
3. GBrain **embeds first** (bge-m3, batch 32) — if embed is down, the request gets a
   **503 and the store is untouched**: no half-indexed documents.
4. `replace_document` runs as **one idempotent transaction**: engrave/verify the
   embedding profile → delete old rows (FTS delete-sync first) → insert doc + chunks
   (float32 L2-normalized emb BLOBs, bbox as JSON) → insert FTS shadow (Sudachi wakati).

Chunk identity: `"{document_id}:chunk:{index}"` (`evidence_type="chunk"`); tables become
`"{document_id}:table:{ti}"` (`evidence_type="table"`). Chunks fail **closed** (422 on
malformed); tables fail **soft** (bad entries skipped).

## Retrieval (read path)

`POST /search {tenant_id, product, query, top_k?, document_id?, evidence_types?}`:

| Step | Detail |
|---|---|
| 1. Dense | embed the query → brute-force cosine over the ns matrix (`dense_top`, pool 40) |
| 2. BM25 | `fts_match_query` (Sudachi tokens, injection-safe quoting, ≤50 tokens, OR-joined) → `bm25_top` (pool 40) |
| 3. Fuse | `rrf_fuse` — ranks only, k=60, weights 0.7 dense / 0.3 BM25, deterministic tie-break |
| 4. Rerank | bge-reranker over the fused pool (≤50) → `top_k` (default 8, max 50) |
| 5. Filter | `document_id` = doc-scoped grounding; `evidence_types` filter; memory rows excluded from doc RAG by default |

Every result carries the full citation primitive:
`chunk_id, document_id, title, chunk_index, content, char_start/end, page_start/end,
evidence_type, table_index, bbox, score`.

## Degrade paths (honest, never silent)

| Failure | Behavior | Signal |
|---|---|---|
| Embed down at **index** | 503, nothing stored | fail-closed |
| Embed down at **search** | BM25-only | `dense_used: false` |
| Rerank down / malformed | RRF order kept | `rerank_used: false` |
| ns engraving mismatch | 500 | `NsIntegrityError` (fail-closed) |

## From results to TRUST (outside GBrain)

The BE's `groundInBrain` (`lib/brainClient.ts`) fences results as **UNTRUSTED** context,
emits `agent_sources` events with `AnswerCitation` shapes, and the frontend renders each
citation as a highlighted rectangle: the bbox is scaled onto the true page via the
`x-page-width/height-pts` headers from `getFilePage`, and quotes are fuzzy-matched into
the pdfjs text layer (`highlightQuote.ts`).

!!! info "Division of labor"
    Ingest anchors (bbox spine) → GBrain stores + retrieves → **BE grounds + generates**
    → FE highlights. No component both retrieves and generates; that separation is what
    keeps a citation honest.

## Memory lane (semantic facts)

`/memory/remember|recall|list|forget` mirrors the same retrieval stack over a separate
`mem_facts` table (soft tombstones, `first_seen`/`last_seen`), excluded from default doc
search. The BE's memory jobs (genius summaries/consolidation) produce the facts; GBrain
only stores and retrieves them. See [Architecture → GBrain](../architecture/gbrain.md).

## Related

- [Architecture → GBrain](../architecture/gbrain.md) · [API → GBrain](../api/gbrain.md)
- [Ingest pipeline](ingest.md) — where the bboxes come from
- [Chat pipeline](chat.md) — where grounding is consumed
- [ADR-0001: SQLite per namespace](../adr/0001-sqlite-per-namespace.md)
