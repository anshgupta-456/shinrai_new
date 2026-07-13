---
title: GBrain — Running the Service
tags:
  - gbrain
  - service
  - operations
---

# GBrain — Running the Service

Operational view of the GBrain retrieval brain (`shinrai_gbrain`): how to start it,
containerize it, check health, wire its backends, and where it degrades or hits a
ceiling. For what the service *is* and how retrieval works internally, read
[../architecture/gbrain.md](../architecture/gbrain.md); for endpoints see
[../api/gbrain.md](../api/gbrain.md).

## Purpose & responsibilities

GBrain serves hybrid RRF + rerank retrieval over a per-namespace SQLite store and
a separate semantic-memory lane. It runs on **port 8210**, holds no LLM, and talks
to exactly two peers: an embed backend and a rerank backend. Everything about the
retrieval algorithm and storage lives in the architecture page — this page is
strictly operational.

## Architecture (deployment shape)

```mermaid
graph LR
  BE[core-be :3001] -->|HTTP| GB[gbrain :8210]
  ING[ingest :8209] -->|POST /index| GB
  GB -->|/v1/embeddings| EMB[embed :8220<br/>bge-m3 llama.cpp]
  GB -->|/v1/rerank| RR[rerank :8221<br/>bge-reranker-v2-m3]
  GB --> VOL[(/data/gbrain<br/>ns-&lt;sha256&gt;.db)]
```

!!! note "Product variant"
    The corporate/education deployment is `gbrain` on `:8210`. The factory build
    (`gbrain-factory`) runs on `:8212`. Ports are canonical SHINRAI assignments.

## How to run

Local development (backends injected from env):

```bash
export SHINRAI_EMBED_URL=http://127.0.0.1:8220
export SHINRAI_RERANK_URL=http://127.0.0.1:8221
export SHINRAI_GBRAIN_DATA=./.dev-data/gbrain   # default if unset
python -m uvicorn shinrai_gbrain.server:app --host 0.0.0.0 --port 8210
```

The FastAPI app is `build_app()` in `shinrai_gbrain/server.py`, exposed as the
module-level `app` (`server.py:485`). Sync/blocking work (embed calls, SQLite,
Sudachi) runs via `run_in_threadpool`; the Sudachi tokenizer sits behind a
process-wide lock.

!!! tip "Package management"
    The repo uses `uv` (`uv.lock`). Dependencies are exact-pinned in
    `pyproject.toml` (fastapi 0.136.3, uvicorn 0.49.0, httpx 0.28.1, numpy 2.4.6,
    sudachipy 0.6.11, sudachidict-core 20260428). Python `>=3.11,<3.14`.

## Docker

```bash
docker build -t shinrai-gbrain projects/shinrai/brain
docker run --rm -p 8210:8210 \
  -e SHINRAI_EMBED_URL=http://embed:8220 \
  -e SHINRAI_RERANK_URL=http://rerank:8221 \
  -v gbrain-data:/data/gbrain \
  shinrai-gbrain
```

The image is `python:3.12-slim-bookworm`, running as non-root user `shinrai`
(uid `10001`). `Dockerfile` CMD is
`python -m uvicorn shinrai_gbrain.server:app --host 0.0.0.0 --port 8210` with
`EXPOSE 8210`. The Sudachi dictionary is baked at build time (wheel — zero runtime
egress), with a build-time warm/smoke `wakati` of a Japanese phrase.
`docker-entrypoint.sh` chowns `/data/gbrain` then drops to `shinrai` via `runuser`.
`SHINRAI_GBRAIN_DATA=/data/gbrain` is set in the image.

## Health & capability

`GET /health` is the liveness + capability probe:

```bash
curl -s http://127.0.0.1:8210/health | jq
```

```json
{
  "ok": true,
  "service": "shinrai-gbrain",
  "version": "0.1.0",
  "graph_enabled": false,
  "embed_configured": true,
  "rerank_configured": true,
  "embedding_registry": { "active_model": "BAAI/bge-m3", "active_dim": null, "env": "SHINRAI_EMBED_MODEL", "candidates": [] }
}
```

`embed_configured` / `rerank_configured` reflect whether the backend URLs are set;
`graph_enabled` reflects `SHINRAI_GBRAIN_GRAPH`. `GET /embedding/registry` returns
the operator registry alone. See [../api/gbrain.md](../api/gbrain.md) for both.

## Backend dependencies (embed / rerank)

| Peer | Env var | Default port | Model | Client |
|---|---|---|---|---|
| Embed | `SHINRAI_EMBED_URL` | `:8220` | bge-m3 (dim 1024) | `EmbedClient` — batch 32, timeout 60 s, clip 6000 chars, L2-normalize, `EmbedUnavailable` on any failure |
| Rerank | `SHINRAI_RERANK_URL` | `:8221` | bge-reranker-v2-m3 | `RerankClient` — timeout 30 s, clip 4000 chars, returns `None` on failure (honest-skip) |

Both are llama.cpp servers. Embed is called at `{SHINRAI_EMBED_URL}/v1/embeddings`
with `{"input":[...]}`; rerank at `{SHINRAI_RERANK_URL}/v1/rerank` with
`{"model":"shinrai-rerank","query","documents","top_n"}`.

## Degraded-mode behavior

GBrain degrades **honestly** — the caller always learns what happened:

| Peer state | Ingest (`/index`, `/memory/remember`) | Query (`/search`, `/memory/recall`) |
|---|---|---|
| Embed down | `503`, nothing stored (fail-closed — no half-indexed docs) | BM25-only, `dense_used=false` |
| Rerank down / malformed | not used at ingest | RRF order kept, `rerank_used=false` |

!!! warning "Fail-closed, not fail-open"
    Indexing without embeddings is refused, not faked. A `503` from `/index` means
    the store is untouched — retry once the embed backend is healthy. On the read
    path the response flags (`dense_used`, `rerank_used`) tell downstream (and the
    Brain console) exactly which lanes were live.

## Scaling ceilings

!!! info "Known SME-scale limits (by design, v1)"
    - **Dense retrieval is brute-force.** `dense_top` computes a numpy matrix-dot
      cosine over the whole namespace matrix — a linear scan with no ANN index.
      Documented ceiling ~**10⁵ chunks per namespace**.
    - **Single-writer SQLite.** WAL mode with `busy_timeout=5000`; concurrent
      writes serialize. Write contention is the throughput ceiling, not read QPS.
    - **Sudachi input limit** ~49 KB, sliced at `_SLICE_CHARS=8000`; the tokenizer
      is not thread-safe and runs under a process-wide lock.

    These are acceptable at SME scale. Beyond ~10⁵ chunks/namespace an ANN index
    and a write-sharding strategy would be needed — not implemented in v1.

## Related

- [../architecture/gbrain.md](../architecture/gbrain.md) — module internals, storage, retrieval algorithm
- [../api/gbrain.md](../api/gbrain.md) — full endpoint reference with `curl` examples
- [../pipelines/rag.md](../pipelines/rag.md) — end-to-end RAG data flow
- [../getting-started/architecture-overview.md](../getting-started/architecture-overview.md) — where GBrain sits in the platform
- [../glossary.md](../glossary.md) — namespace, degraded mode, RRF, bbox
