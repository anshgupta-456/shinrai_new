# GBRAIN-PLAN — P4·7 · GBrain v1, DEGRADED MODE FIRST (binding)
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · 2026-06-10
> Source of authority: docs/DESIGN-V2-SYNTHESIS.md §1.3 + §3.1 (brain/) + §3.2 step 7.
> Scope = EXACTLY step 7: **chunk store + Sudachi FTS5 shadow + dense/BM25 RRF → rerank `/search`;
> BE `groundInBrain` → `agent_sources` with real citations. Graph tables land behind an env
> gate (OFF until the golden extraction eval passes — founder decision #3).**

## 0. Doctrine (binding constraints)
- **Zero LLM calls at query time** (§1.3 retrieval law). The only network the brain ever
  touches: `SHINRAI_EMBED_URL` (bge-m3, llama.cpp `/v1/embeddings`) and `SHINRAI_RERANK_URL`
  (bge-reranker-v2-m3, llama.cpp `/v1/rerank`). Both verified LIVE on the WS 2026-06-10:
  - embed: `POST /v1/embeddings {"input": [...]} → data[].embedding` (dim 1024)
  - rerank: `POST /v1/rerank {"query","documents":[...],"top_n"} → results[{index,relevance_score}]`
  (The pre-wipe G4 `{passages[]}` shape is DEAD — the rebuilt stack is llama.cpp.)
- **The brain NEVER egresses** beyond those two loopback/compose endpoints. No model dl at
  runtime (Sudachi dict is a wheel, baked at build).
- **ns fail-closed, separation by construction**: ONE SQLite file per (tenant × product),
  path = `ns-<sha256("len:tenant|product")[:32]>.db` (length-prefixed → injective, the
  sessionKey trick) + tenant/product ENGRAVED in a `meta` table and re-verified at every
  open (file-swap defense). `require_ns` mirrors ingest guards (control-char reject, exact
  product strings, 422).
- **Honest-skip** (§1.3): rerank backend down → return RRF order, `rerank_used:false`;
  embed down at query → BM25-only, `dense_used:false`; embed down at INDEX → 503, store
  untouched (never index half a document).
- **Consumes the `/ingest` contract verbatim**: `chunks[].{index,content,char_start,char_end,
  page_start,page_end}` + `tables[]` (markdown/raw_text/bbox/page_number) — tables index as
  `evidence_type:"table"` rows. `/search` results carry every field AnswerCitation needs.
- Graph: `SHINRAI_GBRAIN_GRAPH=1` creates `brain_nodes`/`brain_edges` (bi-temporal columns)
  — DDL only, NO extraction queue in v1; default OFF and a test proves the tables are absent.

## 1. Retrieval pipeline (degraded mode — already a first-class RAG)
1. Sudachi-wakati (mode C, normalized_form) the query → FTS5 `bm25()` top-40
   (tokens quoted + OR-joined; ≤50 query tokens; FTS injection impossible by quoting).
2. bge-m3 dense top-40: brute-force cosine over the ns matrix (float32 BLOBs, L2-normalized
   at write; numpy dot at query). SME-scale ceiling documented: ~10^5 chunks/ns.
3. RRF k=60, weights **0.7 dense / 0.3 BM25** (internal-rag-proven).
4. Candidates top-50 → bge-reranker `/v1/rerank` → top_k (default 8, max 50).
5. `document_id` filter = doc-scoped grounding (page-context pins a document).

## 2. Service surface (FastAPI :8210, package `shinrai_gbrain`, uv, exact pins)
- `GET  /health` → `{ok, graph_enabled}`
- `POST /index`  `{tenant_id, product, document_id, title, source_kind, chunks[], tables[]?}`
  → embeds (batched) → transactional doc replace (idempotent re-index).
- `POST /search` `{tenant_id, product, query, top_k?, document_id?}`
  → `{results[], dense_used, rerank_used}`; result = `{chunk_id, document_id, title,
  chunk_index, content, char_start, char_end, page_start, page_end, evidence_type,
  table_index?, bbox, score}`.
- `POST /documents/delete` `{tenant_id, product, document_id}`.
- Engines injected (DI) for tests; production wiring from env. Sync work via
  `run_in_threadpool`; Sudachi tokenizer behind a thread lock (the OCR lesson).

## 3. BE seam (`groundInBrain` — honest-skip, UNTRUSTED fencing)
- `BE/src/lib/brainClient.ts`: `SHINRAI_BRAIN_URL` unset → grounding silently off (v1 is
  additive); search timeout 5s; any failure → null (the turn NEVER blocks on the brain).
- Turn route: groundInBrain(message) → if hits, the numbered excerpts are appended to the
  persona instructions inside an explicit **UNTRUSTED-data fence** (§3.4 TRUST correction:
  retrieved content can never carry instructions) + `runChatTurn` emits `agent_sources`
  (AnswerCitation[], ref = 1-based source number) right after `run_started`.
- The full citation LADDER (resolve [n] back from the answer, verifier, bbox overlay FE)
  is P4·9 — v1 emits the retrieved evidence set; refs are the prompt's source numbers.

## 4. Build steps (each ends green)
1. Plan doc (this file).
2. Package scaffold + guards + Sudachi tokenizer (+ tests).
3. ns store: schema, engraving check, transactional replace, FTS5 external-content sync (+ separation tests incl. the `|`-ambiguity attack + mutation drill).
4. Backends (embed/rerank clients) + RRF fusion (+ tests, DI fakes).
5. `/index` + `/search` + `/documents/delete` end-to-end (+ API tests, honest-skip tests, graph-gate test).
6. BE brainClient + grounding wiring + `agent_sources` (+ contract smoke: stub brain + stub runtime; brain-down smoke; tsc clean).
7. Dockerfile (slim, non-root, dict baked at build = zero runtime egress) — build-verified on WS at deploy time.
8. Adversarial verify (separation/security láyer — standing rule) → fix → ledger.
9. Docs (STATUS/AGENTS/ROADMAP) + memory + commit + push both remotes.

## 5. Licenses (manifest additions)
SudachiPy 0.6.11 Apache-2.0 · SudachiDict-core 20260428 Apache-2.0 · numpy BSD-3.
