---
title: GBrain — Retrieval Brain (Architecture)
tags:
  - gbrain
  - architecture
  - rag
---

# GBrain — Retrieval Brain

GBrain (`shinrai_gbrain`) is SHINRAI's namespace-gated retrieval brain: a graph-RAG
service whose graph layer is DDL-only and env-gated OFF in v1. What actually runs
is a hybrid lexical + dense retriever with reranking and bbox/page-anchored
citations. It makes **zero LLM calls at query time**; generation lives in the
backend (`groundInBrain`), never here. This page is the module reference — for
running the service see [../services/gbrain.md](../services/gbrain.md), for
endpoint detail see [../api/gbrain.md](../api/gbrain.md), and for the end-to-end
data flow see [../pipelines/rag.md](../pipelines/rag.md).

## Purpose & responsibilities

- **Ingest pre-chunked documents** from the upstream ingest sidecar into a
  per-namespace SQLite store (one file per `(tenant × product)`).
- **Hybrid retrieval**: Sudachi-tokenized FTS5 BM25 + bge-m3 dense brute-force
  cosine → RRF (`k=60`, `0.7` dense / `0.3` BM25) → bge-reranker `top_k`.
- **Citation substrate**: every result carries `chunk_id`, `document_id`, `title`,
  `chunk_index`, `content`, `char_start`, `char_end`, `page_start`, `page_end`,
  `evidence_type`, `table_index`, `bbox`, `score`. `bbox` + `page_*` are the
  citation-rectangle primitive the FE overlays on the rendered page.
- **Separation by construction**: tenant + product are engraved in a `meta` table
  and re-verified on every open (file-swap defense).
- **Honest degradation**: backend-down states surface as response flags
  (`dense_used`, `rerank_used`) or a fail-closed `503` — never silently.
- **Semantic-memory lane** (memory v2 / "M-A"): durable per-namespace facts under
  `/memory/*`, kept strictly separate from doc RAG.

!!! info "Doctrine — zero egress beyond two peers"
    GBrain's only network dependencies are the embed and rerank backends (both
    llama.cpp). The brain never egresses anywhere else and never generates text.

## Architecture

```mermaid
graph TD
  subgraph Upstream
    ING[ingest sidecar :8209]
    BE[core-be :3001 groundInBrain]
  end
  subgraph GBrain["shinrai_gbrain :8210"]
    SRV[server.py — FastAPI app]
    GUARD[guards.py — fail-closed validators]
    TOK[tokenize_ja.py — Sudachi wakati / FTS query]
    FUSE[fusion.py — rrf_fuse k=60 0.7/0.3]
    STORE[nsstore.py — NsStore per namespace]
    REG[embedding_registry.py]
  end
  subgraph Peers["llama.cpp backends"]
    EMB[embed :8220 bge-m3]
    RR[rerank :8221 bge-reranker-v2-m3]
  end
  DB[(ns-&lt;sha256&gt;.db<br/>SQLite WAL)]

  ING -->|POST /index| SRV
  BE -->|POST /search, /document/text| SRV
  BE -->|POST /memory/*| SRV
  SRV --> GUARD
  SRV --> TOK
  SRV --> FUSE
  SRV --> STORE
  SRV --> REG
  SRV -->|embed| EMB
  SRV -->|rerank| RR
  STORE --> DB
```

## Public API

Full request/response detail and `curl` examples live in
[../api/gbrain.md](../api/gbrain.md). Summary:

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness + capability report |
| GET | `/embedding/registry` | Operator embedding registry |
| POST | `/index` | Embed + transactional idempotent document replace |
| POST | `/document/text` | Concatenated extracted text for a document (office preview) |
| POST | `/search` | Hybrid RRF + rerank retrieval |
| POST | `/documents/delete` | Delete a document + its chunks |
| POST | `/memory/remember` | Upsert semantic facts |
| POST | `/memory/recall` | Hybrid retrieval over the facts lane |
| POST | `/memory/list` | List active facts (panel) |
| POST | `/memory/forget` | Tombstone a fact |

## Internal flow

**Ingestion** (`POST /index` → `_chunk_rows_from_payload` → `NsStore.replace_document`):

1. Map the ingest contract to `ChunkRow`s. `chunks[]` fail **closed** (`422` on
   malformed); `tables[]` fail **soft** (bad entries skipped). Chunk rows get
   `chunk_id = "{document_id}:chunk:{index}"`, `evidence_type="chunk"`; table rows
   `"{document_id}:table:{ti}"`, `evidence_type="table"`.
2. **Embed FIRST** (slow, networked). Only a fully-embedded set touches the store.
   Embed down → `503`, store untouched — no half-indexed documents.
3. Compute Sudachi `wakati_text` per row for the FTS shadow.
4. `replace_document` runs as one transaction: engrave/verify embedding profile →
   FTS `'delete'` sync issued **before** row delete (external-content requirement)
   → insert document + chunks (`emb` float32 blob, `bbox` as JSON) → insert into
   `chunks_fts`.

**Retrieval** (`POST /search` → `NsStore` primitives + `fusion.rrf_fuse`):

```mermaid
sequenceDiagram
  participant C as Caller (BE)
  participant S as server.py /search
  participant E as embed :8220
  participant N as NsStore
  participant R as rerank :8221
  C->>S: query, top_k, document_id?, evidence_types?
  S->>E: embed([query])
  alt embed up
    E-->>S: qvec
    S->>N: dense_top(qvec, 40, doc_filter)
  else embed down
    S->>S: dense_used=false (skip dense lane)
  end
  S->>N: bm25_top(fts_match_query, 40, doc_filter)
  S->>S: rrf_fuse(dense_ids, bm25_ids, 50)
  S->>N: fetch_chunks(rowids)
  S->>R: rerank(query, contents, top_k)
  alt rerank up
    R-->>S: reordered top_k, rerank_used=true
  else rerank down/malformed
    S->>S: keep RRF order, rerank_used=false
  end
  S-->>C: {results[], dense_used, rerank_used}
```

Two filters shape the result set: `document_id` scopes grounding to one document;
`evidence_types` keeps only requested types, and when absent excludes
`evidence_type=="memory"` so facts never pollute doc RAG.

## Data structures

- **`ChunkRow`** (`nsstore.py:65`): `chunk_id`, `document_id`, `title`,
  `chunk_index`, `evidence_type`, `table_index`, `content`, `char_start`,
  `char_end`, `page_start`, `page_end`, `bbox (list[float] | None)`.
- **`MemFactRow`** (`nsstore.py:81`): `fact_id`, `content`, `source_ref`,
  `first_seen`, `last_seen`, `last_used`, `score?`.

**Storage layout** — one SQLite file per namespace at
`{data_dir}/ns-<sha256_hex[:32]>.db`. The `ns_key` (`nsstore.py:51`) hashes
length-prefixed material `"{len}:{tenant}|{len}:{product}"` — injective, which
defeats the `|`-ambiguity collision. WAL mode, `foreign_keys=ON`,
`busy_timeout=5000`, directory mode `0o700`.

Schemas (`_SCHEMA`, `_MEM_SCHEMA`, `_GRAPH_SCHEMA`):

| Table | Role |
|---|---|
| `meta(key,value)` | Engraves `tenant_id`, `product`, `embedding_model`, `embedding_dim` |
| `documents(document_id PK, title, source_kind, chunk_count, indexed_at)` | Document manifest |
| `chunks(id PK, chunk_id UNIQUE, document_id FK CASCADE, chunk_index, evidence_type CHECK IN('chunk','table'), table_index, content, wakati, char_start, char_end, page_start, page_end, bbox TEXT, emb BLOB)` | Chunk + table rows; `+ index chunks_by_doc` |
| `chunks_fts` | FTS5 external-content over `chunks.wakati` (`content_rowid=id`), synced manually |
| `mem_facts(... invalidated_at, emb BLOB)` + `mem_facts_fts` | Memory v2 facts lane (soft tombstone) |
| `brain_nodes`, `brain_edges` | Graph DDL — created only if `SHINRAI_GBRAIN_GRAPH=1` (see gaps below) |

Integrity: `_verify_engraving` (`nsstore.py:229`) inserts tenant/product on first
open and raises `NsIntegrityError` on later mismatch;
`_ensure_embedding_profile_locked` (`nsstore.py:246`) rejects a mixed embedding
model/dim and forces reindex.

## Configuration

| Env var | Meaning | Default |
|---|---|---|
| `SHINRAI_EMBED_URL` | Embed backend base URL | — (peer commonly `:8220`) |
| `SHINRAI_RERANK_URL` | Rerank backend base URL | — (peer commonly `:8221`) |
| `SHINRAI_EMBED_MODEL` | Operator-declared embedding model | `BAAI/bge-m3` |
| `SHINRAI_GBRAIN_GRAPH` | `=="1"` creates graph DDL | off |
| `SHINRAI_GBRAIN_DATA` | NsStore directory | `./.dev-data/gbrain` (Docker `/data/gbrain`) |

Service port: **8210**. In-code constants: `CANDIDATE_POOL=40`, `RERANK_POOL=50`,
`MAX_DOCUMENT_TEXT_CHARS=200000` (`server.py`). Guard limits (`guards.py`):
`VALID_PRODUCTS={corporate,education,factory}`, `MAX_TOP_K=50`, `DEFAULT_TOP_K=8`,
`MAX_CHUNK_CHARS=20000`, `MAX_CHUNKS_PER_DOC=5000`, `MAX_TABLES_PER_DOC=1000`,
`MAX_FACT_CHARS=2000`, `MAX_FACTS_PER_CALL=64`.

## Key files

| Path | Role |
|---|---|
| `projects/shinrai/brain/shinrai_gbrain/server.py` | FastAPI app, all endpoints, ingest payload mapping, honest-degrade orchestration |
| `projects/shinrai/brain/shinrai_gbrain/nsstore.py` | `NsStore`, schemas, ns keying/engraving, retrieval primitives, memory lane, graph DDL |
| `projects/shinrai/brain/shinrai_gbrain/backends.py` | `EmbedClient`, `RerankClient`, `EmbedUnavailable` |
| `projects/shinrai/brain/shinrai_gbrain/fusion.py` | `rrf_fuse` (RRF constants) |
| `projects/shinrai/brain/shinrai_gbrain/tokenize_ja.py` | Sudachi `wakati`, `wakati_text`, `fts_match_query` |
| `projects/shinrai/brain/shinrai_gbrain/guards.py` | Fail-closed validators, clamps |
| `projects/shinrai/brain/shinrai_gbrain/embedding_registry.py` | Operator model registry |

## Extension points

- **Dependency injection**: `build_app(embed, rerank, data_dir)` lets tests inject
  fakes (`tests/conftest.py` `FakeEmbed`/`FakeRerank`); production wires from env.
- **`evidence_types` filter** on `/search` — the hook that keeps memory facts and
  team facts out of (or scoped into) doc RAG.
- **Embedding registry candidates** — eval-gated model swaps without a router.
- **Graph tables** — behind `SHINRAI_GBRAIN_GRAPH`, awaiting an extraction queue.
- **Memory lane** — mirrors the retrieval stack over `mem_facts`.

## Failure modes & debugging

| Condition | Behavior |
|---|---|
| Embed down at `/index`, `/memory/remember` | `503`, nothing stored (fail-closed) |
| Embed down at `/search`, `/memory/recall` | BM25-only, `dense_used=false` |
| Rerank down / malformed | RRF order kept, `rerank_used=false` |
| ns engraving or embedding-profile mismatch | `NsIntegrityError` → `500` (reindex required) |
| Malformed chunks | `422`; malformed tables silently skipped; empty set → `422` "nothing to index" |

Debugging: logger `shinrai-gbrain`; `/health` reports
`embed_configured`/`rerank_configured`/`graph_enabled`; `stats()` / `mem_stats()`
for counts; `has_table()` used by the graph-gate test. Dense search is a
brute-force numpy dot with a documented ceiling of ~10⁵ chunks/namespace (linear
scan, no ANN index). Single-writer SQLite (WAL + `busy_timeout=5000`) — write
contention is the throughput ceiling. Sudachi has a ~49 KB input limit, sliced at
`_SLICE_CHARS=8000` (may split a word; acceptable for the recall shadow); the
tokenizer is not thread-safe and runs behind a process-wide lock.

## Future improvements / known gaps

!!! warning "TODO – requires architectural clarification"
    **Graph-RAG is DDL-only.** `brain_nodes` / `brain_edges` exist only in
    `_GRAPH_SCHEMA` (bi-temporal `valid_at`/`invalid_at`, Graphiti pattern). There
    is **no** node/edge extraction or ingestion anywhere, and **no** query-time
    graph traversal. The layer is gated OFF until the "golden extraction eval"
    passes (founder decision #3). The roadmap date is UNKNOWN.

!!! warning "TODO – requires architectural clarification"
    **Reranker `top_n` semantics.** `rerank.rerank` is handed the full ordered
    list (up to `RERANK_POOL=50`) plus `top_k`; index bounds are checked, but the
    exact `top_n` behavior on the llama.cpp side is UNKNOWN (external service).

!!! note "Docs vs code drift"
    `GBRAIN-PLAN.md` predates the `/memory/*`, `/document/text`, and
    `/embedding/registry` endpoints and the `factory` product value. Treat the
    code and this page as authoritative over the plan.

## Related

- [../services/gbrain.md](../services/gbrain.md) — how to run, scale, and operate GBrain
- [../api/gbrain.md](../api/gbrain.md) — full endpoint reference
- [../pipelines/rag.md](../pipelines/rag.md) — end-to-end RAG data flow
- [ingest.md](ingest.md) — the upstream sidecar that produces the chunk contract
- [backend.md](backend.md) — `groundInBrain`, the generation + citation ladder
- [../glossary.md](../glossary.md) — namespace, evidence type, RRF, bbox
- [../adr/0001-sqlite-per-namespace.md](../adr/0001-sqlite-per-namespace.md) — one-DB-per-namespace decision
