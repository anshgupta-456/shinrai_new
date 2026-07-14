# GBrain (`shinrai_gbrain`) — :8210

SHINRAI's **namespace-gated retrieval brain**: hybrid RAG with bbox-anchored citations.
Sudachi FTS5 BM25 + bge-m3 dense cosine → RRF (k=60, 0.7/0.3) → bge-reranker. **Zero
LLM calls at query time**; generation happens in the BE. The "graph" layer is DDL-only,
env-gated OFF in v1 (`SHINRAI_GBRAIN_GRAPH=1`).

- **Storage:** one SQLite file per `(tenant × product)` — `ns-<sha256[:32]>.db` — with
  tenant/product/embedding-profile **engraved** and re-verified on every open
  (fail-closed `NsIntegrityError`).
- **Honest degradation:** embed down at index → 503, store untouched; at search →
  BM25-only (`dense_used=false`); rerank down → RRF order (`rerank_used=false`).
- **Endpoints:** `/health`, `/index`, `/search`, `/document/text`, `/documents/delete`,
  `/embedding/registry`, `/memory/{remember,recall,list,forget}`.
- **Run:** `uv sync && uv run uvicorn shinrai_gbrain.server:app --port 8210` with
  `SHINRAI_EMBED_URL` (:8220) + `SHINRAI_RERANK_URL` (:8221) + `SHINRAI_GBRAIN_DATA`.
- **Tests:** `uv run pytest` (DI fakes — no live models needed).

Key files: `server.py` (app + endpoints) · `nsstore.py` (schemas, ns keying, retrieval
primitives) · `backends.py` (embed/rerank clients) · `fusion.py` (RRF) ·
`tokenize_ja.py` (Sudachi + FTS-safe quoting) · `guards.py`.

Docs: [architecture/gbrain](../../../docs/architecture/gbrain.md) ·
[api/gbrain](../../../docs/api/gbrain.md) ·
[pipelines/rag](../../../docs/pipelines/rag.md)
