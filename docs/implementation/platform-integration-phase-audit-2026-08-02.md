---
title: Platform Integration Phase — audit (A/B)
description: >-
  Read-only dependency graph and integration matrix for wiring Spark into the
  live Shinrai product plane. No code changes in this document.
date: 2026-08-02
last_updated: 2026-08-02
---

# Platform Integration Phase — audit (Phases A & B)

| Field | Value |
|---|---|
| Scope | Read-only repository audit |
| Spark Phase 3 | **Frozen** — do not modify runtime/scheduler/ABI except integration bugfixes |
| SIL / Meetings / app features | **Out of scope** for this programme |
| Verdict | Product plane is largely wired **without** Spark. Spark is **complete and isolated**. Primary gap = **Spark ↔ Backend** adapter (+ optional GBrain embed/rerank via Spark gateway) |

---

## 0. One-line reality

```text
LIVE PRODUCT PATH (works today):
  FE → Core BE → hermes agent runtime → llm-genius (:8003) / qwopus (:8004)
                 ↘ GBrain (:8210) → embed (:8220) + rerank (:8221)
                 ↘ Ingest (:8209) → optional Unlimited-OCR / PaddleOCR
                 ↘ Factory (:8420)  [FACTORY SKU]
                 ↘ Moat HMAC approve

SPARK PATH (Phase 3 complete, NOT consumed by product):
  Spark Gateway → /v1/generate|embed|rerank|ocr → Model Manager → llama.cpp slots
```

**No `SparkClient`, no `SHINRAI_SPARK_*` env, no BE imports of Spark** were found under `projects/shinrai/BE` at audit start. **Phase C then added** `BE/src/lib/sparkClient.ts` (public gateway only) — see [progress](platform-integration-progress.md). Chat still uses hermes; GBrain still uses `:8220`/`:8221`.

---

## 0.1 Deep-audit deltas (2026-08-02)

Consolidated from parallel read-only audits (Spark↔BE, GBrain/Ingest, Factory/MCP/Memory/FE).

### Spark ↔ BE

| Finding | Implication |
|---|---|
| Spark default gateway port **8900** (compose); not Core JWT identity | Need token/mTLS mapping for tenants |
| Contract mismatch: OpenAI `/v1/embeddings` batch vs Spark `/v1/embed` single; rerank `documents` vs `passages`; chat completions vs `/v1/generate` | Cannot env-flip GBrain/hermes onto Spark |
| Product OCR ≠ Spark `/v1/ocr` (text architectural kind) | Keep Unlimited-OCR/Paddle |
| SIL `SparkClient` was design-only; Core now has a thin product `sparkClient.ts` | Optional activate via `SHINRAI_SPARK_URL`; not hermes replacement |

### GBrain / Ingest / TRUST

| Finding | Implication |
|---|---|
| GBrain stores bboxes; **`AnswerCitation` drops `bbox`**; FE uses quote-highlight not rectangle overlay | TRUST path partial vs docs |
| Search hit `title` often empty (document title not joined) | UX gap |
| Ingest **not** in `deploy/product` compose (separate ingest compose) | Ops coupling risk |
| No document version/recover API — WAL volume + restic only | Accept for v1 |
| `factory_rag.py` parallel embed store beside `gbrain-factory` | Duplicate substrate |
| CAD/ZIP not corporate ingest | By design / Factory SKU |

### Factory / MCP / Memory / FE

| Finding | Implication |
|---|---|
| Factory jobs = FastAPI `BackgroundTasks`; restart → orphan fail | Not HA-durable |
| Moat mint `_VALID_PRODUCTS` = corp/edu only — **Factory write mint blocked** | Integration gap if Factory Assistant needs moat tools |
| MCP = hermes config servers; **not Core-ns gated**; no Spark MCP | Partial |
| Memory four-tier live (SessionDB / episodic / semantic / workspace) | No entity KG |
| Spotlight omits Factory jobs/cases | Search gap |
| Open Design submodule absent in this checkout | Docs/history only |

---

## 1. Phase A — subsystem status

| Subsystem | Status | Integration | Notes / key paths |
|---|---|---|---|
| **Spark Runtime** | implemented | **unused by product** | `projects/spark/` — gateway routes generate/embed/rerank/ocr/health/metrics; H200 exit gate closed |
| **BE (Core)** | implemented | partial vs Spark | `projects/shinrai/BE/` — product APIs live; zero Spark calls |
| **Frontend** | implemented | wired → BE | Next FE via `apiFetch` / product-scoped routes |
| **Brain / GBrain** | implemented | wired → BE | `projects/shinrai/brain/` — `/index` `/search` `/documents/delete` `/memory/*`; ns SQLite |
| **Ingest** | implemented | wired → BE | `projects/shinrai/ingest/` — parse/chunk only; BE indexes GBrain |
| **Factory** | implemented | wired → BE | Sidecar `:8420`; Core proxies `routes/factory*.ts`; separate `gbrain-factory` |
| **MCP** | partial | hermes-side | Hermes MCP toolsets / optional servers; **no Spark MCP plane** in product BE |
| **MOAT** | implemented | wired | `moat/hmac` + BE `moat.ts` + mint tools + `/agent/approve` |
| **Memory** | implemented | wired | Episodic (chat) + semantic GBrain `/memory/*` + workspace memory in BE `memory.ts` |
| **Connectors** | implemented | wired | Gmail OAuth, IMAP, calendar routes |
| **Authentication** | implemented | wired | Password JWT + `auth_version`; product switch; Factory standalone |
| **Plugin System** | **duplicate planes** | partial | Spark model plugins (`shinrai.model/v1`) ≠ hermes tools ≠ moat mint tools |
| **Search** | implemented | wired | Omnisearch `GET /agent/search` → GBrain + other lanes |
| **Retrieval** | implemented | wired | BM25 + dense RRF + rerank inside GBrain |
| **Vector Store** | implemented | wired | Per-ns SQLite vectors in GBrain (not a separate Milvus/pgvector) |
| **Background Workers** | partial | wired | Durable-run journal in agentRuntime; Factory async jobs; no generic worker bus |
| **OCR (product)** | implemented | wired | PaddleOCR + Unlimited-OCR lanes; **≠ Spark `/v1/ocr`** |
| **Embedding** | implemented | wired to llm-stack | GBrain → `SHINRAI_EMBED_URL` (`/v1/embeddings`); Spark also exposes `/v1/embed` — **duplicate capability, unwired** |
| **Reranker** | implemented | wired to llm-stack | GBrain → `SHINRAI_RERANK_URL`; Spark `/v1/rerank` — **duplicate, unwired** |
| **LLM Gateway** | **duplicate** | product uses hermes | Product: hermes `/v1/runs` → genius. Spark: `/v1/generate`. Appliance doc foresaw gateway consolidation — **not done** |

### Dead / placeholder / unused

| Item | Classification |
|---|---|
| Spark gateway as product compute | **unused** (complete, no consumer) |
| SIL / `projects/shinrai/intelligence/` | **placeholder / absent** — Phase 4 design only; Critical issues open |
| Spark OCR as product OCR | **unused / must not replace** product Unlimited-OCR (doctrine) |
| GPU OS PagedAttention design | **superseded** (OAD-2); not code |

---

## 2. Phase B — integration matrix (summary)

| Subsystem | Inputs | Outputs | Depends on | Consumers | Status | Missing |
|---|---|---|---|---|---|---|
| Frontend | User actions | HTTP to BE | Auth session | — | wired | Spark-aware UI (not required yet) |
| Backend | FE, env | SSE events, REST | hermes, GBrain, Ingest, Factory, Moat | FE | wired except Spark | **SparkClient + config** |
| Spark Gateway | HTTP generate/embed/rerank/ocr | Chunks / vectors / text | Model plugins, GPU | **none in product** | isolated | BE (and later GBrain) callers |
| Hermes runtime | BE `/v1/runs` | SSE tool/answer frames | genius/qwopus | BE chats | wired | Optional Spark-backed tools (later) |
| GBrain | index/search/memory | Hits + bbox metadata | embed+rerank HTTP | BE brain/ingest/memory | wired | Point URLs at Spark gateway optionally |
| Ingest | Upload bytes | chunks/tables/bboxes | LiteParse/OCR | BE ingest | wired | CAD-specific lane honesty; Spark OCR not wanted |
| Factory | Drawings/jobs | IR/CAD artifacts | vision/OCR/Qwen | BE factory routes | wired | Not Spark-coupled |
| Moat | Minted tokens | Approve/reject landings | shared secret | FE approvals | wired | Keep mint-only; no Spark mint |
| Auth | login/switch | JWT | SQLite users | All `/agent/*` | wired | — |
| Memory | turns + remember | recall injection | GBrain memory | chats | wired | — |
| MCP | tool registry | tool results | hermes | agent turns | partial | Product MCP broker / Spark MCP |
| Embed :8220 | texts | vectors | llama.cpp | GBrain | wired | Alternate: Spark `/v1/embed` |
| Rerank :8221 | query+docs | scores | llama.cpp | GBrain | wired | Alternate: Spark `/v1/rerank` |
| OCR product | files | markdown/chunks | Unlimited-OCR/Paddle | Ingest/BE | wired | Do not swap to Spark OCR |
| Genius LLM | prompts/tools | tokens | llm-stack | hermes | wired | Alternate: Spark generate (SIL later) |

### Expected target runtime flow (Platform Integration)

```text
FE
 └─► Core BE (auth + moat + routes)
       ├─► hermes ──► genius / qwopus          [chat / tools — keep]
       ├─► Ingest ──► GBrain /index
       ├─► GBrain /search ──► embed+rerank
       │         └─► (optional) Spark /v1/embed|/v1/rerank   ← Phase C
       ├─► Factory :8420
       └─► SparkClient ──► Spark /v1/*         ← Phase C primary missing wire
                 (health + embed/rerank first; generate behind flag)
```

### Current live chat flow

```text
FE Composer
 → BE POST /agent/chats/:id/send
 → groundInBrain + memory recall
 → hermes POST /v1/runs (session_id, user_id=tenant)
 → genius tools/mint/answer SSE
 → citationLadder
 → FE SSE
```

### Current ingest → cite flow

```text
FE upload
 → BE /agent/ingest
 → Ingest POST /ingest (parse+chunk+bbox)
 → optional Unlimited-OCR enrich
 → GBrain POST /index (embed via :8220)
 → later chat: GBrain /search → rerank :8221 → groundInBrain
 → citationLadder + FE bbox overlay
```

---

## 3. Format coverage (Ingest) — Phase E preview

| Format | Path | Notes |
|---|---|---|
| PDF | LiteParse (+ OCR if scan) | implemented |
| DOCX | native DocxParser | implemented |
| XLSX/CSV | native | implemented |
| Markdown | native | implemented |
| PPTX | LiteParse fallback | partial (via LO/LiteParse) |
| Images | LiteParse + OCR | implemented |
| Text | LiteParse | implemented |
| ZIP | guarded (zip-bomb refuse) | not a content pipeline |
| CAD | **Factory lane**, not corporate ingest | separate SKU |
| Audio | BE ASR route → transcript → GBrain | ingest-of-audio exists; **meetings pipeline out of scope** |

---

## 4. Phase C priority (implementation queue — not started in this audit)

1. **Spark ↔ Backend** — thin HTTP `SparkClient` (public gateway only); env `SHINRAI_SPARK_URL`; health + embed/rerank (+ optional generate)
2. Backend ↔ Brain/GBrain — already wired; optionally retarget embed/rerank base URLs to Spark
3. Backend ↔ Ingest / Factory / Moat / FE — already wired; verify only
4. MCP / Memory — verify; implement gaps only if blocking E2E

**Do not:** redesign Spark, replace hermes, implement SIL DAGs, start Meetings.

---

## 5. Production readiness (pre-integration)

| Plane | Ready? |
|---|---|
| Product CPU plane (BE/FE/GBrain/Ingest/Moat) | Yes on H200/WS path historically |
| Spark compute plane alone | Yes (Phase 3 exit 4/4) |
| **Unified product+Spark appliance** | **No** — missing BE SparkClient and deploy wiring |
| DGX / M0-b | HARDWARE-BLOCKED |

## Related

- [Spark Phase 3 progress](spark-phase3-progress.md)
- [OAD closure](spark-phase3-oad-closure-2026-08-02.md)
- [Client on-prem appliance](../CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md)
- [Phase 4 SIL](spark-phase4-implementation-spec.md) — deferred; not this programme
