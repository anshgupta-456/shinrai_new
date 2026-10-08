---
title: Spark stateless compute architecture
description: Full-codebase classification of every SHINRAI component into LOCAL ONLY / SERVER STATELESS / SPLIT for a desktop-owns-state, Spark-is-a-GPU-engine architecture.
tags:
  - architecture
  - privacy
  - local-first
  - spark
  - stateless
date: 2026-07-25
last_updated: 2026-07-25
---

# Spark stateless compute architecture

> 🔴 **2026-10-03:** this page's port/status tables (notably §13.2) are a snapshot from the date
> above (2026-07-25) — they are **not current**. Nothing in this page's "Live · Spark" column is
> actually live today: Spark is not running, `:8003` (26B genius) is not served anywhere, and the
> model plane is `saveenas@192.168.30.206` (2 small GPUs) via `ops/shinrai-laptop-plane-up.sh`, not
> the Spark/H200 topology this page classifies. The LOCAL/SERVER/SPLIT classification reasoning
> itself is still a reasonable reference; the concrete port statuses are not.

!!! abstract "The goal, stated as an invariant"
    **The desktop owns every byte of permanent user state. The NVIDIA Spark server is a
    collection of stateless AI compute services that accept a request, process it in memory,
    return a result, and forget.** Nothing user-derived is ever written to persistent storage
    on the server — not documents, not chats, not embeddings, not metadata, not caches.

!!! danger "This is an inversion, not a refactor"
    **Today SHINRAI is the exact opposite of the target.** The workstation currently holds
    *all* permanent state — Core SQLite (`be-data`), the blob store, GBrain vector namespaces
    (`gbrain-data`), Hermes `SessionDB`, and Factory job directories (`factory-jobs`) — and the
    "client" is a browser with `localStorage` preferences. Six stores and one secret must
    physically move to the desktop before the server can be called stateless. Section
    [§3](#3-the-six-blockers) enumerates them; [§9](#9-migration-sequence) sequences the move.

---

## 1. Executive answer

| Plane | Verdict | Rationale |
|---|---|---|
| **Model inference** (genius, fast lane, vision, embed, rerank) | **SERVER STATELESS** — already is | Pure function of the request; KV cache is per-request memory |
| **Document parse / OCR / VLM lanes** | **SERVER STATELESS** | Bytes in → chunks/markdown out; no persistence needed |
| **Speech (ASR, diarization, dictation)** | **SERVER STATELESS** | Audio in → transcript out; already persists nothing |
| **Factory extraction + CAD emit + render/compile** | **SPLIT** | Kernel and vision are pure functions; job *records* belong to the desktop |
| **GBrain (RAG)** | **SPLIT** | The **index is state** (desktop); embed/rerank are **inference** (server) |
| **Agent runtime (Hermes)** | **SPLIT** | Turn execution is stateless *if the desktop supplies history*; `SessionDB` must go local |
| **Core BE persistence, auth, moat, connector vaults** | **LOCAL ONLY** | These *are* the permanent state and the trust root |
| **Frontend** | **LOCAL ONLY** | Becomes the desktop app that owns the stores |

**Net effect on the server:** roughly **28 stateless services** (11 existing, 17 new) and **zero
persistent volumes** other than read-only model weights.

---

## 2. Target topology

```mermaid
flowchart LR
    subgraph desktop [DESKTOP — owns all permanent state]
        UI[Desktop app<br/>Tauri/Electron shell]
        LBE[Local core service<br/>Node/Rust]
        DB[(SQLite<br/>chats · files · approvals<br/>email · calendar · cases)]
        BLOB[(Blob store<br/>original document bytes)]
        VEC[(Local vector + FTS index<br/>ns-per-product)]
        SESS[(Conversation store<br/>history · summaries)]
        KEY[[Keychain<br/>moat secret · OAuth · IMAP]]
        SIGN{{HMAC signer<br/>approve-then-send}}
        UI --> LBE --> DB & BLOB & VEC & SESS
        LBE --> KEY --> SIGN
    end

    subgraph spark [NVIDIA SPARK — stateless GPU compute, zero volumes]
        GW[Compute gateway<br/>mTLS · admission · streaming]
        INF[Inference: genius · fast · vision]
        RET[embed · rerank · verify]
        DOC[layout · OCR · tables · chunking]
        SPX[ASR · TTS · diarize]
        AGT[Agent turn executor]
        FAC[Factory extract · emit · render · compile]
        QUA[hallucination · dedup · postprocess]
        GW --> INF & RET & DOC & SPX & AGT & FAC & QUA
    end

    LBE -->|"request carries the full working set"| GW
    GW -->|"result only — server forgets"| LBE
    MODELS[(model weights<br/>read-only mount)] -.-> spark
```

**The contract in one line:** every server request is **self-contained** — it carries the
history, the chunks, the IR, the bytes it needs. The server never looks anything up, because it
has nothing to look up.

---

## 3. The six blockers

Each is a store or secret that currently lives server-side and must move.

| # | What | Where it is today | Why it blocks statelessness | Move to |
|---|---|---|---|---|
| **B1** | Core SQLite (chats, turns, files, approvals, inbox/calendar mirror, runs journal, factory cases) | `be-data:/data/shinrai.db` (+ `factory/shinrai.db`) | The system of record | Desktop SQLite |
| **B2** | Blob store (original PDFs, recordings) | `dirname(db)/blobs/{tenant}/{product}/` | Citations resolve to these bytes | Desktop filesystem |
| **B3** | GBrain namespaces (chunks, **float32 vectors**, FTS5, memory facts) | `gbrain-data:/data/gbrain/ns-*.db` | Embeddings are user data | Desktop index |
| **B4** | Hermes `SessionDB` (conversation history, FTS, usage) | `$HOME/.shinrai/runtime/<product>/state.db` | Chat history is user data | Desktop conversation store |
| **B5** | Factory job store (`job.json`, IR, SCAD/STL/STEP/DXF) | `factory-jobs:/data/jobs/<uuid>/` | Drawings + derived CAD are user data | Desktop job store |
| **B6** | **`SHINRAI_MOAT_SECRET`** — also used for OAuth-state HMAC and AES credential encryption | `~/.shinrai/product.env`, injected into Core BE **and every Hermes home** | A server holding the signing key can forge approvals | **Desktop keychain, never on Spark** |

!!! danger "B6 is the moat-defining one"
    Approval tokens are **minted inside the agent runtime** today
    (`agents/shinrai/tools/_mint.py` → `moat/hmac/approvals.py`), which means the runtime holds
    `MOAT_SECRET`. If that runtime becomes a shared remote service, the signing key sits on the
    compute box — and *the box that drafts could also authorize*. The fix is architecturally
    better than the status quo: **the remote runtime emits an unsigned `ActionIntent`; the
    desktop validates it against the frozen 10-member `ApprovalActionKind` union and signs it
    locally.** The signer then lives next to the human who approves, which is what
    approve-then-send always meant.

### 3.1 A simplification that falls out

If the server is stateless, it **does not need tenant identity at all**. `guards.require_ns`,
`meta` engraving, and `ns-{sha256}.db` derivation exist to keep tenants apart *in storage the
server owns*. With no storage, Edu ⊥ Corp separation is enforced by the desktop holding
**separate local stores** — a stronger primitive than a server-side check.

Keep `tenant`/`product` on server requests only as a **non-authoritative label** for quotas and
log correlation, and prefer an opaque per-desktop id over a real tenant name.

---

## 4. Hardware reality: what Spark is good at

DGX Spark (GB10 Grace-Blackwell) is **not** a scaled-down DGX H100. Its shape dictates the split.

| Property | Value | Architectural consequence |
|---|---|---|
| Unified memory | **128 GB** CPU+GPU coherent | Model **co-residency is easy** — genius + fast lane + vision + embed + rerank + OCR all fit. No `ws-llm-switch.sh` mutual exclusion needed. |
| Memory bandwidth | **~273 GB/s** | **Decode is bandwidth-bound.** Per-token speed is modest; aggregate throughput comes from **continuous batching**, not from a faster single stream. |
| FP4 compute | **~1 PFLOP** | **Prefill is cheap.** Long-context grounding (many retrieved chunks) is the *right* thing to push to Spark. |
| CPU | 20 ARM cores (10× X925 + 10× A725) | **Weak relative to a modern desktop**, and it shares bandwidth with the GPU. CPU-bound deterministic work is often *better left local*. |
| Architecture | **arm64** | Every container must be rebuilt. See [§8](#8-arm64-blackwell-port-list). |
| Nodes | Single box (2 linkable via ConnectX-7 200 GbE) | "Scale independently" means **concurrency limits per service**, not replica counts. Admission control matters more than autoscaling. |

**Two rules follow:**

1. **Send bandwidth-light, compute-heavy work to Spark** — prefill-dominated grounding, vision,
   batch embedding, reranking, OCR. These exploit FP4 and unified memory.
2. **Keep small, latency-sensitive, CPU-bound deterministic work on the desktop** — HMAC verify,
   BM25, RRF fusion, dense dot products over a few thousand vectors, bbox math, citation span
   resolution, prompt assembly. Shipping these to an ARM box over a network *adds* latency and
   *costs* privacy for no throughput gain.

!!! tip "The counter-intuitive result"
    Several components you might expect to move — **OpenSCAD render, CadQuery/STEP compile,
    ODL table extraction, PaddleOCR, Sudachi tokenization** — are pure CPU. On Spark they
    compete with GPU inference for the same 20 cores and 273 GB/s. Move them **only** if the
    desktop is a thin laptop; on a workstation-class desktop, keeping them local is faster and
    strictly more private.

---

## 5. Full component classification (existing code)

Legend: **L** = LOCAL ONLY · **S** = SERVER STATELESS · **⧫** = SPLIT

### 5.1 Core backend — routes (`BE/src/routes/`)

| Component | Class | Reasoning |
|---|---|---|
| `auth.ts` (login, signup, switch-product) | **L** | Owns `users`, `user_tenants`, bcrypt hashes, JWT secret. Identity is permanent state. |
| `approvals.ts` (list, approve, reject) | **L** | CAS on `approvals`, HMAC verify, executor dispatch with real credentials. The moat landing zone. |
| `chats.ts` — CRUD, turns list, runs, run_events | **L** | Transcript + durable run journal = permanent state. |
| `chats.ts` — `POST /:id/turns` (the turn itself) | **⧫** | Persist + ground locally; **execute the turn on Spark** with history supplied inline. |
| `chats.ts` — `POST /:id/suggest` | **S** | Pure fast-lane inference over supplied turns. |
| `files.ts` — catalog, content, delete | **L** | File metadata + blob bytes. |
| `files.ts` — `/pages/:n`, `/preview` | **⧫** | Bytes stay local; rasterization *may* go remote. Prefer local (bytes never leave). |
| `files.ts` — `/audio` (ffmpeg transcode) | **⧫** | Transcode is stateless compute; the cached `.mp3` is state → local cache, remote transcode optional. |
| `ingest.ts` — `POST /agent/ingest` | **⧫** | Blob write + `files` row + GBrain index = local. Parse/OCR/enrich = remote. |
| `brain.ts` — search, memory list | **⧫** | Query planning + index = local; embed/rerank = remote. |
| `inbox.ts` — threads, labels, actions | **⧫** | Mirror tables + Gmail creds local; `summarize` is remote inference. |
| `inbox.ts` — `triage` | **⧫** | Bucketing is deterministic (local); LLM classification is remote. |
| `imap.ts` — connect, sync, delete | **L** | Encrypted mailbox password + sync cursor. Credentials never leave the desktop. |
| `oauth.ts` — Google start/callback/status | **L** | Refresh tokens, state HMAC. Redirect URI is a desktop loopback. |
| `calendar.ts` — events (+ on-demand sync) | **L** | `calendar_events` mirror + cooldown map. |
| `meetings.ts` — audio upload | **⧫** | Recording + transcript records local; ASR + minutes synthesis remote. |
| `meetings.ts` — minutes generate | **S** | Transcript in → minutes out. Pure inference. |
| `transcribe.ts` — dictation | **S** | Already explicitly persists nothing. |
| `omnisearch.ts` — `/agent/search` | **⧫** | SQLite FTS local; semantic leg needs remote embed. |
| `pageAgent.ts` — `/agent/ui/plan` | **⧫** | DOM snapshot local; plan inference remote. Send a *structural digest*, not raw text. |
| `connectors.ts` — status, briefing, GitHub PAT | **L** | Encrypted PAT + 60 s briefing cache derived from local rows. |
| `factory.ts` — job proxy (30 endpoints) | **⧫** | Becomes desktop-side orchestration over stateless Spark calls. |
| `factoryCases.ts` — RFQ cases | **L** | `factory_rfq_cases`, case files, audit events. |
| `factoryCases.ts` — quote draft | **S** | Given case + retrieved comparables → draft. Pure inference. |
| `quotes.ts` — match, draft | **S** | GBrain results in → quote out. |
| `drawings.ts` — threads by label | **L** | Reads `inbox_threads`. |
| `internalRead.ts` — `/internal/read/*` | **L** | Exists so the *remote* runtime can read tenant data. **Under the target architecture this endpoint is deleted** — the desktop pushes context instead of the server pulling it. |
| `clarify.ts` — `POST /agent/clarify` | **⧫** | The in-memory `clarifyRuns` binding is **local** (it pairs a user answer to a waiting run); the forward to the runtime's `/v1/runs/{id}/clarify` is remote. Clarify is the human-in-the-loop seam, so the desktop must own the pairing. |
| `app.ts` — router mounts, CORS, `Cache-Control: no-store` | **L** | Becomes the desktop's local HTTP surface (or in-process calls). `no-store` stops mattering once nothing is cacheable off-box. |
| `server.ts` — boot, sync-loop start, moat self-test | **L** | Desktop process lifecycle. |
| `middleware/auth.ts` — JWT verify/mint, product cross-check | **L** | Holds `SUPABASE_JWT_SECRET`. On a single-user desktop this collapses to an OS-session check; keep JWTs only if you retain a local multi-user mode. |
| `/health` | **⧫** | Desktop reports local store health; Spark reports service/model health separately. |

### 5.2 Core backend — libraries (`BE/src/lib/`)

| Component | Class | Reasoning |
|---|---|---|
| `moat.ts` + `moat/hmac/*` | **L** | Sign **and** verify on the desktop. Never ship the secret. |
| `blobStore.ts`, `dbPaths.ts`, `nsDb.ts`, `db/shinraiDb.ts` | **L** | Storage layer. |
| `google/tokenStore.ts`, `google/oauth.ts` | **L** | AES key + OAuth state signing derive from the moat secret. |
| `google/client.ts`, `gmail.ts`, `calendar.ts`, `imap/*`, `smtpSend.ts` | **L** | Hold credentials and perform authorized network I/O as the user. |
| `google/sync.ts` (background poller) | **L** | Writes the mirror. Runs on the desktop, on desktop wake/network. |
| `google/triage.ts`, `extraction.ts` | **⧫** | Cache row local; classification remote. |
| `llm.ts`, `conductor.ts` | **⧫** | Client stays local; **all inference remote**. |
| `brainClient.ts` (RRF merge, UNTRUSTED fencing) | **L** | Cheap deterministic fusion + the prompt-safety fence. Keep authority local. |
| `gbrainClient.ts` | **⧫** | Split into local index calls + remote embed/rerank. |
| `citationLadder.ts` | **⧫** | Span/bbox resolution is local; *semantic entailment* is a new remote service ([§6](#63-quality-trust-services)). |
| `prompts.ts`, `calendarEventApi.ts`, `product.ts`, `tenancy.ts`, `audioFormats.ts` | **L** | Pure, tiny, and prompt authority should stay with the user. |
| `consistency.ts` | **L** | Validates mint payloads before signing — belongs with the signer. |
| `memory.ts` (rolling summaries) | **⧫** | `chat_summaries` local; the summarization call remote. |
| `meetingMinutes.ts`, `quoteDraft.ts`, `pageAgentPlan.ts` | **S** | Prompt + inference only. |
| `pixelragDoc.ts`, `qwen9bDoc.ts` | **S** | Doc-lane orchestration over remote models. |
| `actionExecutors.ts`, `emailExecutors.ts`, `googleExecutors.ts`, `recordExecutors.ts` | **L** | Post-approval side effects using real credentials. |
| `factoryCases.ts`, `factoryCaseSchema.ts` | **L** | Schema + CRUD. |
| `connectors/*` | **⧫** | Registry/cache local; any LLM summarization remote. |
| `events/emitter.ts`, `events/protocol.ts` | **⧫** | Wire format shared; the **desktop** is the SSE origin for the UI, the server streams to the desktop. |
| `agentRuntime.ts` — `/v1/runs` SSE client, draft persistence, `clarifyRuns` map, persona cache | **⧫** | **The single most important seam.** Split into a local *orchestrator* (assembles history + context, persists drafts and run events, owns the clarify map) and a remote *executor* call. The frame validation that fails closed on a malformed mint must stay local. |
| `audioPlayback.ts` — ffmpeg transcode + `.mp3` sibling cache | **⧫** | Cache is derived user audio → local. The transcode itself is stateless and may run remote, but ffmpeg on the desktop is cheap enough that shipping audio twice is a poor trade. |
| `drawingAttachments.ts`, `drawingEmailHook.ts` | **L** | Scan local `inbox_threads`/labels and link attachments to cases — reads and writes the local mirror. |
| `wireGoogleExecutors.ts`, `wireRecordExecutors.ts` | **L** | Boot-time registration of the sole side-effect dispatchers. Must be local because the executors are. |
| `google/config.ts` (scopes, redirect derivation) | **L** | The OAuth redirect becomes a **desktop loopback URI**, not `shinrai-api.shristyverse.com` — a required change, not a cosmetic one. |
| `imap/imapConfig.ts` (validation + SSRF guards) | **L** | Validates before a credentialed connection; belongs with the credential. |
| `connectors/types.ts`, `types/shinraiDb.d.ts` | **L** | Type declarations, no runtime. |

### 5.3 Persistence, workers, caches

| Component | Class | Reasoning |
|---|---|---|
| Core + factory SQLite, blob store | **L** | B1/B2. |
| Email/calendar/IMAP sync loop | **L** | Writes state; needs credentials. |
| Document ingest queue (`documentQueue`) | **⧫** | Queue + progress local; each stage a remote call. Gains durability by moving local. |
| Unlimited-OCR enrichment chain | **S** | Stateless enrichment pass. |
| Meeting transcription job | **⧫** | Job record local; ASR remote. |
| `maybeSummarize()` (every 6 turns) | **⧫** | Trigger + storage local; inference remote. |
| Run zombie reaper | **L** | Operates on the local `runs` table. |
| `email_ai_cache` | **L** | A cache **of user content** → local by the never-store rule. |
| Briefing cache, persona cache, clarify map, rate limiter, calendar cooldown | **L** | Small in-memory state next to the data. |
| ffmpeg `.mp3` transcode cache | **L** | Derived user audio. |

#### 5.3.1 Every persisted table, classified

All 20 core tables plus 3 factory tables. **Every one is LOCAL ONLY** — that is the point of the
exercise, but it is worth being explicit so nothing is quietly left server-side.

| Table | Holds | Never-store category it maps to |
|---|---|---|
| `users`, `user_tenants` | Principals, memberships, bcrypt hashes | User settings / identity |
| `chats`, `chat_turns` | Titles, transcript, `thinking` traces | Chats, conversation history |
| `chat_summaries` | Rolling episodic summaries | Conversation history |
| `files` | Catalog + `meta` JSON (incl. transcripts) | File metadata |
| `approvals` | Moat drafts with byte-intact tokens | Session history / pending actions |
| `runs`, `run_events` | Durable run registry + SSE journal | Session history |
| `agent_artifacts` | Persona handover bus | Session history |
| `google_accounts`, `github_accounts`, `imap_accounts`, `email_accounts` | **Encrypted OAuth refresh tokens, PATs, mailbox passwords, sync cursors** | User settings — the highest-value secret set |
| `inbox_threads`, `inbox_messages` | Synced mail incl. full HTML bodies | User documents |
| `calendar_cals`, `calendar_events` | Synced calendar | User documents |
| `email_ai_cache` | LLM triage/overview per message | **User caches** |
| `factory_rfq_cases`, `factory_case_files`, `factory_case_events` | RFQ workflow + audit | Projects / workspaces |
| GBrain `documents`, `chunks`, `chunks_fts`, `sections`, `mem_facts`, `mem_facts_fts` | Chunks, **vectors**, JA index, memory | Embeddings, vector DB, local indexes |
| Hermes `state.db` sessions/messages/FTS | Working memory | Conversation history |
| Factory `job.json`, `engineering_ir.json`, `element_events.jsonl` | Job state + human decisions | Projects / workspaces |

### 5.4 GBrain (`brain/shinrai_gbrain/`) — the important split

| Component | Class | Reasoning |
|---|---|---|
| `ns-*.db` — `documents`, `chunks` (+ **emb BLOB**), `chunks_fts`, `sections`, `mem_facts` | **L** | B3. Embeddings are a lossy copy of user documents. |
| `nsstore.dense_top` (numpy dot over stored vectors) | **L** | Thousands of vectors × 1024 dims is **microseconds of CPU**. Zero reason to leave the box. |
| FTS5 BM25 ranking | **L** | Requires the index. |
| `tokenize_ja.py` (Sudachi) | **L** | CPU-only, dictionary baked in, must match the stored `wakati` shadow. |
| `fusion.py` (RRF k=60, 0.7/0.3) | **L** | Arithmetic. |
| `guards.require_ns`, `meta` engraving | **L → simplify** | Loses its purpose once the server stores nothing ([§3.1](#31-a-simplification-that-falls-out)). |
| **embed call** (`backends.EmbedClient` → bge-m3) | **S** | The one genuinely GPU-hungry step — batch of 32 × 6000 chars. |
| **rerank call** (bge-reranker-v2-m3) | **S** | Cross-encoder over ~50 candidates. GPU. |
| `SHINRAI_GBRAIN_IDENTITY_HEADER` (`title ▸ section_path`) | **L** | String prefixing before the embed call. |
| `/index` transaction | **L** | Writes the index. |
| `/document/text`, `/documents/delete`, `/memory/*` | **L** | Read/write local store. |

!!! success "GBrain becomes two things"
    A **local library** (`shinrai-index`: store, BM25, dense dot, RRF, dedup, section expansion)
    and **two remote model endpoints** (embed, rerank). This *removes* a network hop from every
    query's retrieval stage and keeps vectors on the user's disk.

### 5.5 Ingest / OCR / ASR

| Component | Class | GPU/CPU | Reasoning |
|---|---|---|---|
| `guards.py` (size, zip-bomb, pixel budget, ext allowlist) | **⧫** | CPU | Validate **locally first** (never upload a bomb), re-validate server-side as defence in depth. |
| `parser_router.py`, native docx/xlsx/csv/md parsers | **S** | CPU | Deterministic, stateless. Small enough to also run local when offline. |
| LiteParse spine (`adapters/liteparse_text.py`) + pypdfium2 raster | **S** | CPU | Stateless; temp dir per request. |
| ODL tables lane (JVM subprocess) | **S** *(prefer local)* | CPU + 1 GB heap | Stateless but CPU-heavy; competes with inference on Spark's 20 cores. |
| PaddleOCR server `:8829` | **S** *(prefer local or retire)* | CPU | arm64 `paddlepaddle` is the weakest link in the port ([§8](#8-arm64-blackwell-port-list)). Unlimited-OCR supersedes it. |
| **Unlimited-OCR `:9010`** | **S** | **GPU** | 3B MoE doc parser. Ideal Spark tenant. ⚠ **Fix the `/tmp/uocr_*` mkdtemp leak** — required for the never-store guarantee. |
| `coords.py` (bbox canonicalization) | **⧫** | CPU | Runs wherever the parse runs, but the **desktop must own the final rectangles** (TRUST law). |
| `chunker.py` (fixed 1000/200) | **S → replace** | CPU | Superseded by the semantic chunking service ([§6.2](#62-document-understanding-services)). |
| ASR `:8211` (kotoba-whisper, large-v3-turbo, sherpa diarization) | **S** | CPU today → **GPU on Spark** | Persists nothing already. Blackwell makes whisper near-realtime; frees the desktop CPU. |

### 5.6 Model serving

| Component | Class | Reasoning |
|---|---|---|
| `llm-genius` `:8003` (Gemma 4 26B-A4B + mmproj) | **S** | MoE ~4B active — the right fit for 273 GB/s. |
| `llm-qwopus` `:8004` (fast lane) | **S** | Routing, triage, summaries. |
| `llm-qwen9b` `:8009` (vision) | **S** | Doc markdown + Factory worker. |
| `llm-embed` `:8220`, `llm-rerank` `:8221` | **S** | Already stateless HTTP. |
| `ops/ws-llm-switch.sh` mutual exclusion | **retire** | 128 GB unified memory makes co-residency the default; replace with the GPU resource manager ([§6.6](#66-platform-services)). |
| llama.cpp KV cache | **S (ephemeral)** | In-memory only; see the KV cache manager for TTL rules. |

### 5.7 Agent runtime (`agents/`)

| Component | Class | Reasoning |
|---|---|---|
| **`$HERMES_HOME/state.db` (SessionDB)** | **L** | B4. Conversation history is the single most sensitive store. |
| Hermes turn loop (`run_conversation`, tool dispatch) | **S** | Already accepts explicit `conversation_history`, which **wins over SessionDB hydration**. That is the entire lever: the desktop sends history, the server never persists it. |
| `HERMES_HOME` config, `SOUL.md`, personas, skills | **L** | User/operator-editable → desktop-authored, pushed per request or content-addressed. |
| Hermes logs (`agent.log`, `gateway.log`) | **⧫** | Server keeps **content-free** structured logs (hashes, counts, latencies); the desktop keeps the readable trace. |
| Mint tools (`_mint.py` + 10 action kinds) | **⧫** | Server proposes an **unsigned intent**; desktop signs. See [§3](#3-the-six-blockers). |
| Read tools (`shinrai_read`: email/calendar list/search) | **L** | Delete `/internal/read/*`. The desktop injects what the model may see. |
| `web_research` + SearXNG `:8230` | **S** | Egress is already untrusted-fenced. Keep on the server so tenant network stays clean, and never log queries. |
| Hermes `delegate_task`, `todo`, `clarify`, `session_search` | **⧫** | Execution remote; `session_search` needs the local history → becomes a desktop-served tool. |
| Hermes cron / kanban / curator | **L** *(or disable)* | Durable schedules are state. Not exposed to tenants today. |
| `forge`, `kaizen`, `scout` | **⧫** | Repo + git branches local; the model calls remote. No tenant data either way. |
| Memory tiers: working (SessionDB) / episodic (`chat_summaries`) / semantic (GBrain) / handovers | **L** | All four are permanent user memory. |
| `agents/shinrai/moat_signer.py`, `runtime_hooks.py` | **⧫** | The hooks (toolset merge, discovery, mutating union) stay remote; **`moat_signer.py` moves to the desktop** with the secret. |
| `agents/shinrai_read/toolsets.py` + `tools/email_tools.py` etc. | **L** | Retired with `/internal/read/*`. |
| `agents/runtime/mk-home.sh`, `run-api-server.sh`, `home-template/` | **⧫** | Homes stop being per-tenant state; become a **read-only image layer** on Spark, since config is pushed per request. |

#### 5.7.1 The vendored Hermes surface — a strip list, not a classification

`agents/hermes/` is a large upstream tree (~900 test files, dozens of subsystems) of which SHINRAI
uses only the `api_server` gateway platform and a subset of toolsets. Classifying each module is
the wrong exercise; **auditing what must be disabled is the right one.** Several vendored paths
would silently break the never-store guarantee or open egress if enabled on Spark:

| Vendored subsystem | Risk on a stateless server | Action |
|---|---|---|
| `agent/credential_persistence.py` | Writes credentials to `HERMES_HOME` | **Disable** |
| `tools/tool_result_storage.py` | Persists tool outputs (user content) to disk | **Disable** |
| `agent/trajectory.py` (`save_trajectories`) | Writes full conversation trajectories | **Assert off** |
| `cron/jobs.py`, `cron/scheduler.py` | Durable schedules = permanent state | **Disable** |
| `hermes_cli/kanban_swarm.py` + kanban SQLite board | Durable multi-agent task state | **Disable** |
| `agent/curator.py` + `.usage.json` + skill archives | Writes skill telemetry and archives | **Disable** |
| `tools/skills_hub.py` | Installs skills from the network into the home | **Disable** |
| `tools/environments/{docker,ssh,modal,daytona,singularity}` | Remote code execution + arbitrary egress | **Strip** — invariant #4 |
| `tools/{discord,feishu_drive,microsoft_graph,tts}_tool.py`, other platform tools | Third-party network egress with tenant content | **Strip** |
| `agent/lsp/`, `acp_adapter/`, `ui-tui/`, `hermes_cli/pty_bridge.py`, dashboard `web_server.py` | Dev/IDE surfaces; PTY bridge is a shell into the box | **Strip from the server image** |
| `plugins/memory/*` (honcho, mem0, supermemory, …) | External memory backends — cloud egress + persistence | **Strip** |
| `plugins/model-providers/*` (openrouter, anthropic, …) | Cloud inference on tenant data | **Strip** — keep only the `custom` on-prem provider |
| `agent/context_compressor.py`, `conversation_compression.py`, `auxiliary_client.py` | **Keep** — pure in-memory compute, and useful | Keep |
| `agent/message_sanitization.py`, `tools/website_policy.py`, `skills_guard.py`, `skills_ast_audit.py` | **Keep** — these are the safety rails | Keep |
| `locales/` | Static strings | Keep |

!!! warning "This is a build-time gate, not a config preference"
    A stateless server image must not merely *default* these off — it should not contain them.
    Add the assertion to the Zero-Persistence Auditor ([§6.6](#66-platform-services)): fail health
    if a writable `HERMES_HOME` subdirectory, a cron store, or a non-`custom` model provider is
    present.

#### 5.7.2 What SHINRAI actually enables in Hermes

The stateless contract depends on a small, precisely-known surface. This is it.

**The `api_server` gateway contract** (`gateway/platforms/api_server.py`) — the only platform
SHINRAI runs:

| Endpoint | Role | Stateless under the target? |
|---|---|---|
| `POST /v1/runs` → `202 {run_id}` | Start a turn | **Yes** — if the desktop supplies `conversation_history` |
| `GET /v1/runs/{id}/events` (SSE) | Stream frames | Yes — in-memory queue for the run's lifetime |
| `POST /v1/runs/{id}/stop` | Cancel | Yes |
| `POST /v1/runs/{id}/clarify` | Answer a clarify prompt | Yes — the *pairing* stays local ([§5.1](#51-core-backend-routes-besrcroutes)) |
| `POST /v1/runs/{id}/approval` | Approval prompt reply | Yes |
| `POST /v1/chat/completions` | OpenAI-compatible fallback | Yes |
| `GET /v1/models` | Health/identity probe used by ops scripts | Yes |
| Auth | Bearer `API_SERVER_KEY` — the gateway refuses to start without it | Keep; add per-desktop mTLS on top |

**Enabled toolsets** (from `agents/runtime/home-template/config.yaml`) — upstream ships ~30; SHINRAI
runs this subset:

| Toolset | Source | Class | Note |
|---|---|---|---|
| `clarify` | Hermes | **S** | Human-in-the-loop prompt |
| `delegation` | Hermes | **S** | Subagents; bound by `max_spawn_depth` |
| `memory` | Hermes | **⧫** | Provider must be the local store, never a `plugins/memory/*` backend |
| `session_search` | Hermes | **L** | Searches conversation history → must be served by the desktop |
| `skills`, `todo` | Hermes | **⧫** | Skills are operator content; todo is per-run |
| `web` | Hermes | **S** | Gated on `SEARXNG_URL`; untrusted-fenced |
| `shinrai_inbox` · `shinrai_calendar` · `shinrai_meetings` · `shinrai_files` · `shinrai_grading` · `shinrai_exams` · `shinrai_mesh` | SHINRAI overlay | **⧫** | Mint-only; **proposal remote, signature local** |
| `shinrai_brain` | SHINRAI overlay | — | **Deliberately empty** — grounding is a Core pre-step, not an agent tool. Keep it that way |

**Additional vendored modules on the live path** (missed in my first pass):

| Module | Class | Note |
|---|---|---|
| `agent/auxiliary_client.py` | **S** | Side-LLM lanes (title generation, vision, embedding, `session_search`) can each pin their own provider/model/base_url. **Hardening item:** assert every lane resolves to an on-prem endpoint — this is a plausible path for tenant text to reach a cloud provider by config accident. |
| `agent/context_compressor.py`, `conversation_compression.py`, `manual_compression_feedback.py` | **S** | Pure in-memory compression. Keep — and note compression is the *one* sanctioned time context is altered mid-conversation. |
| `gateway/session_context.py` (`HERMES_SESSION_USER_ID`) | **⧫ → simplify** | Today it binds tenant identity into mint/read tools. With a stateless server and a desktop-side signer, **`user_id` stops being security-relevant** and becomes an optional log label. |
| `gateway/authz_mixin.py`, `gateway/stream_events.py` | **S** | Bearer auth + SSE framing. |
| `agent/message_sanitization.py`, `tools/website_policy.py` | **S** | Safety rails — keep. |
| `batch_runner.py` | **S** | Parallel batch execution — the natural home for the Eval Runner ([§6.6](#66-platform-services)). |
| `tools/registry.py` + auto-discovery | **S** | Discovery imports every `tools/*.py`, so a stripped tool must be **removed from the image**, not merely absent from a toolset list. |

### 5.8 Factory

| Component | Class | GPU/CPU | Reasoning |
|---|---|---|---|
| `FACTORY_DATA_DIR` job dirs (`job.json`, IR, artifacts) | **L** | — | B5. Also fixes the current "restart marks in-flight jobs failed" fragility. |
| FastAPI `BackgroundTasks` orchestration | **L** | — | The **desktop** becomes the orchestrator with a durable local queue. |
| `vision/dispatch.py` (input classifier) | **S** | CPU | Pure. |
| `vision/pipeline_a.py` + `engineering_parser/*` (lines, circles, dims, title block, `geometry_cv`) | **S** | CPU (OpenCV) | Deterministic and stateless. |
| `vision/extract_sketch*.py` (VLM adapters) | **S** | **GPU** | Inference. |
| `vision/pixelrag_doc.py`, `doc_vision_markdown.py` | **S** | **GPU** | Per-page fusion — the main time sink; benefits most from batching. |
| `vision/factory_designer.py`, `qa_review.py`, `factory_conductor.py` | **S** | **GPU** | Brief / QA reverify / routing. |
| `factory_kernel/*` — IR, resolve, constraint graph, merge, verify, `qa_drawing`, clarify policy, emit OpenSCAD/CadQuery/DXF | **S** | CPU | **Entirely pure functions.** Textbook stateless service. |
| `render` `:8421` (OpenSCAD + xvfb) | **S** *(prefer local)* | CPU | Stateless; CPU-bound. |
| `compile` `:8422` (CadQuery → STEP/DXF) | **S** *(prefer local)* | CPU | Stateless; CPU-bound, OCCT-heavy. |
| `mesh` (TRELLIS.2, ~22 GB VRAM) | **S** | **GPU** | Eval-only preview; hardest arm64 port — defer. |
| `vision/factory_rag.py` (`FACTORY_RAG=1`) | **L** | — | Its own SQLite of past jobs → user state. |
| HITL envelope + `element_events.jsonl` | **L** | — | Human decisions are the audit record. |
| `vision/factory_ocr.py` (ingest OCR + lane routing + part catalog attach) | **S** | CPU + remote GPU | Orchestrates remote calls; holds nothing. |
| `vision/extract_hybrid.py`, `factory_model_policy.py` | **S** | CPU | Backend selection and fusion policy — pure. |
| `vision/eud.py`, `extract_eud.py`, `extract_eud_multipass.py`, `eud_to_sketchir.py` | **S** | **GPU** | The "understand-first" path (`FACTORY_EUD=1`, default off). Stateless inference + pure conversion. |
| `vision/drawing_task_plan.py`, `task_reverify.py`, `cad_j_planner.py` | **S** | CPU + optional GPU | Multi-page planning and numeric reverify. |
| `vision/eng_annotations.py` | **S** | CPU | Annotation extraction — pure. |
| `vision/skill.py` (prompt skills from `FACTORY_SKILLS_DIR`) | **⧫** | CPU | Prompts are **operator-authored content** → author on the desktop, ship to Spark as a read-only layer or per-request payload. |
| `kernel/document_context.py` (tier, doc kind, material, thickness, qty, customer) | **S** | CPU | Pure text parsing. |
| `kernel/part_catalog.py`, `hole_normalize.py`, `hole_pattern.py`, `spec_text.py`, `tolerance.py`, `cad_workspace.py`, `cad_j_repair.py`, `instruct.py` | **S** | CPU | All pure transforms over IR/OCR text. `instruct.py` calls an LLM through the caller. |
| `kernel/engineering_ir.py` (envelope build + transitions) | **⧫** | CPU | Transition logic is pure and remote-safe; the **persisted envelope and its audit log are local** (human decisions). |
| `adapters/compile_verify.py` (CadQuery AST parse + optional local OpenSCAD) | **S** | CPU | Temp dir only. |
| `adapters/mesh_preview.py` | **S** | — | Thin client to the mesh sidecar. |
| `api/samples.py`, `api/corpus.py` | **S** | CPU | Serve **repo-shipped** fixture corpora, not user data — safe to keep server-side as a read-only mount. |
| `api/validation.py` (HITL persistence) | **L** | — | Writes the human-decision record. |
| `eval/`, `benchmark/` harnesses | **S** | mixed | Dev tooling; batch jobs with no tenant data. |

### 5.9 Frontend / desktop

| Component | Class | Reasoning |
|---|---|---|
| Next.js shell, product routes, all cockpits | **L** | Becomes the desktop app. |
| `coreClient.ts` | **L** | Retargets to the local core service; only *compute* calls traverse the network. |
| Next `/agent/*` rewrite proxy | **retire** | An artifact of browser-same-origin. Native app calls locally. |
| `pdfjs-dist` render + bbox highlight (`DocView.tsx`) | **L** | **Original bytes must never leave** — this is the TRUST moat rendered. |
| `MediaRecorder` capture | **L** | Capture local, upload audio to remote ASR. |
| Sandboxed email HTML iframe | **L** | Untrusted content isolation belongs at the render surface. |
| `localStorage`/`sessionStorage` prefs, recent searches, `factory.last_job` | **L** | User settings — explicitly on the never-store list. |
| `/api/dev-login`, `/api/factory/session` | **L** | Auth helpers. |
| Factory 3D viewer (WebGL) | **L** | Renders artifacts the desktop already holds. |

### 5.10 Platform / ops

| Component | Class | Reasoning |
|---|---|---|
| `deploy/product/docker-compose.yml` volumes (`be-data`, `gbrain-data`, `factory-*`) | **L** | These volumes disappear from the server. |
| `deploy/llm-stack` | **S** | Becomes the Spark stack. |
| `cloudflared` tunnel | **⧫** | Not needed for LAN desktop↔Spark; keep only if remote access is a product requirement. Prefer **mTLS on the LAN**. |
| `ops/ws-sqlite-consistent-backup.sh`, restic | **L** | Backups follow the data → desktop-side backup. |
| `ops/campus-doctor.sh`, `ws-llm-switch.sh`, `ws-runtime-resync.sh` | **⧫** | Split into desktop doctor + Spark fleet health. |
| Forgejo, `~/.shinrai/product.env` | **L** (ops, not tenant) | Source of truth + secrets stay off Spark. |
| `deploy/searxng/` (`:8230`) | **S** | Stateless metasearch; keep on Spark so tenant networks stay clean. Disable its query log. |
| `deploy/appliance/` | **design target** | The CPU/GPU plane split this document extends. Not a runnable stack today. |
| **`deploy/factory-open-design/`** | **out of scope — but note it** | The standalone Factory **Open Design** edition (pinned `nexu-io/open-design` submodule, own compose, own data volume, Basic-Auth edge, `factory.shristyverse.com`). It is a **separate product with its own persistence model** and does not participate in this architecture. If it ships alongside, it needs its own local-first pass — do not assume this analysis covers it. |
| `ops/systemd/shinrai-runtimes.service` | **⧫** | Becomes a Spark-side service unit for the stateless executors; the desktop uses its own OS service/launch agent. |
| `projects/shinrai/{datasets,testdata,docs}/`, `evaluation/` | **S** (dev) | Fixtures, golden corpora, eval outputs. No tenant data — but `evaluation/outputs/` and `datasets/**/hf/` are already gitignored generated artifacts and must not ride into a server image. |

---

## 6. New stateless services to build

Attributes per service: **Cls** (S/⧫) · **HW** · **Mode** (sync/async/stream) · input → output ·
ephemeral state · destruction trigger · own container · interface · independent scaling.

### 6.1 Retrieval-quality services

| Service | Cls | HW | Mode | Input → Output | Ephemeral state | Destroyed |
|---|---|---|---|---|---|---|
| **Query Understanding** (expansion · reformulation · HyDE · JA/EN bridging) | S | GPU (fast lane) | sync | `{query, locale, hints}` → `{variants[], filters, intent}` | prompt + logits | end of response |
| **Embedding Service** (exists) | S | GPU | sync/batch | `{texts[]}` → `{vectors[]}` | token batch, activations | after vectors serialized |
| **Reranker Service** (exists) | S | GPU | sync | `{query, passages[]}` → `{index, score}[]` | cross-encoder activations | after scores returned |
| **Context Distiller** (prompt compression) | S | GPU | sync | `{question, chunks[], budget_tokens}` → `{compressed_context, kept_spans[]}` | chunk text in RAM | on response |
| **Semantic Deduplication** | S | GPU (embed reuse) | sync | `{chunks[]}` → `{keep[], duplicate_of{}}` | vectors | on response |
| **Evidence Verification** (claim ⊨ chunk entailment) | S | GPU | sync | `{claims[], chunks[]}` → `{claim_id, support, chunk_ids[], score}[]` | NLI activations | on response |
| **Hallucination Detection** | S | GPU | sync | `{answer, context}` → `{unsupported_spans[], risk}` | tokenized answer | on response |

!!! tip "Why these three matter to the current numbers"
    The [2026-07-25 eval](../evaluation/corporate-rag-results-2026-07-25.md) shows
    **Recall@5 90.3 %** with **answer accuracy 31.3 %** and **86.9 %** of flagged failures being
    *"wrong answer despite a retrieval hit"*. Retrieval is no longer the bottleneck —
    **answer discipline is**. Context Distiller (fewer, better chunks), Evidence Verification
    (does the number actually appear in the cited chunk?) and Response Post-Processor
    (§6.5, single-value answers, no locale banner) attack exactly that gap.

### 6.2 Document-understanding services

| Service | Cls | HW | Mode | Input → Output | Ephemeral state | Destroyed |
|---|---|---|---|---|---|---|
| **Document Classifier** (kind, tier, language, lane router) | S | GPU small | sync | first-page image/text → `{doc_kind, tier, lang, lane}` | page raster | on response |
| **Layout Analysis** | S | GPU | sync | page images → `{regions[], reading_order, headings[]}` | rasters, feature maps | on response |
| **OCR Enhancement** (deskew · denoise · binarize · super-res) | S | GPU | sync | page image → enhanced image | image tensors | after enhanced bytes returned |
| **Table Extraction** | S | GPU | sync | region crops → `{cells[], markdown, bbox[]}` | crops | on response |
| **Diagram / Chart Understanding** | S | GPU | sync | figure crop → `{description, series[], axes}` | crop | on response |
| **Semantic Chunking** | S | GPU/CPU | sync | `{text, sections[], target_size}` → `{chunks[] with spans}` | text buffer | on response |
| **Metadata Extraction** (title, org, period, parties, amounts) | S | GPU | sync | text → typed metadata | text buffer | on response |
| **Multi-modal Fusion** | S | GPU | sync | `{ocr_text, vlm_regions, deterministic_bboxes}` → unified evidence graph | all three inputs | on response |
| **Translation** (JA ⇄ EN) | S | GPU | sync/stream | `{text, target}` → `{text}` | prompt/KV | on stream close |

!!! warning "Fusion must not own coordinates"
    Multi-modal Fusion may *rank* and *link* evidence, but the **rectangle a citation
    highlights must still come from the deterministic extractor**, resolved on the desktop. A
    VLM proposing bboxes fails the measured IoU bar and breaks the TRUST moat.

### 6.3 Quality / TRUST services

| Service | Cls | HW | Mode | Input → Output | Ephemeral state | Destroyed |
|---|---|---|---|---|---|---|
| **Citation Validation** (semantic half) | ⧫ | GPU | sync | `{claim, quoted_span, chunk}` → `{valid, confidence}` | activations | on response |
| **Response Post-Processor** (locale enforcement, banner strip, numeric normalization, viz-JSON validation, single-value discipline) | S | CPU + small GPU | sync/stream | `{draft, locale, question_type}` → `{clean_answer, warnings[]}` | draft buffer | on stream close |
| **Prompt-Injection / Guardrail Scanner** | S | GPU small | sync | fetched web/doc text → `{threats[], sanitized}` | text buffer | on response |
| **Consistency Checker** (grading/exam parity) | S | GPU | sync | `{rubric, submissions[], drafts[]}` → `{outliers[], notes}` | batch buffers | on response |

!!! danger "Redaction belongs on the desktop, not Spark"
    A "PII redaction service" **on the server** is a contradiction — the data already left. Add
    an **Egress Policy Gate** as a **LOCAL ONLY** component: it decides, per request, what may be
    sent (page images vs whole file, chunk text vs full document, structural digest vs raw DOM),
    strips identifiers, and writes a local audit line. This is what makes the privacy claim
    enforceable rather than aspirational.

### 6.4 Agent / planning services

| Service | Cls | HW | Mode | Input → Output | Ephemeral state | Destroyed |
|---|---|---|---|---|---|---|
| **Agent Turn Executor** (Hermes, stateless) | S | GPU | stream | `{history[], system, tools[], context, budget}` → SSE frames + `ActionIntent[]` | messages, KV, tool results | end of turn, or `kv_ttl` inactivity |
| **Tool Planner** (which tool, which args) | S | GPU fast | sync | `{turn, tool_schemas[]}` → `{plan[]}` | prompt | on response |
| **Workflow Planner** (multi-step DAG) | S | GPU | sync | `{goal, capabilities[]}` → `{dag}` | prompt | on response |
| **Model Router** (generalized Conductor) | S | GPU tiny / CPU | sync | `{turn, signals}` → `{model, thinking, web, ground, budget}` | prompt | on response |
| **Action Intent Proposer** | S | GPU | sync | `{turn, action_schemas}` → **unsigned** `ActionIntent` | draft payload | on response — **never signed server-side** |

### 6.5 Speech / streaming services

| Service | Cls | HW | Mode | Input → Output | Ephemeral state | Destroyed |
|---|---|---|---|---|---|---|
| **ASR + Diarization** (exists) | S | GPU on Spark | async | audio → `{text, segments[], speakers[]}` | decoded PCM in **tmpfs** | `finally` block, per request |
| **Streaming Dictation** | S | GPU | stream (WS) | audio frames → partial transcripts | rolling audio window | on socket close |
| **TTS** (new) | S | GPU | stream | `{text, voice, locale}` → audio frames | mel buffers | on stream close |
| **Token Streaming Gateway** | S | CPU | stream | upstream tokens → SSE/WS to desktop | frame buffers | on disconnect |

### 6.6 Platform services

| Service | Cls | HW | Mode | Purpose | Ephemeral state | Destroyed |
|---|---|---|---|---|---|---|
| **Compute Gateway** | S | CPU | stream | mTLS termination, per-desktop quota, routing, request id | request buffers | on response |
| **Admission / Batch Scheduler** | S | CPU | async | queue + continuous-batch assembly under a bandwidth budget | queue entries (**no payload persistence**) | on dispatch |
| **GPU Resource Manager** | S | CPU | sync | model residency in 128 GB unified memory; replaces `ws-llm-switch.sh` | residency table (**no user data**) | n/a — infra only |
| **KV Cache Manager** | S | GPU mem | async | conversation-scoped KV reuse keyed by an **opaque handle** | **KV blocks only** | `kv_ttl` (default 15 min) · explicit `DELETE /kv/{handle}` · turn end if `reuse=false` · process exit |
| **Ephemeral Session Manager** | S | CPU | sync | maps `{handle → kv blocks, model, expiry}`; **stores no messages** | handle table | same triggers as KV manager |
| **Zero-Persistence Auditor** | S | CPU | daemon | asserts read-only rootfs, tmpfs-only scratch, no volume mounts, content-free logs; fails health if violated | none | n/a — the guarantee's enforcement |
| **Eval Runner** | S | GPU | async batch | runs harnesses on caller-supplied corpora | corpus in tmpfs | end of run |
| **MCP Gateway** | S | CPU | sync | exposes every service above as MCP tools for the desktop agent | request buffers | on response |

### 6.7 The rest of your candidate list — including the ones that should stay local

Four items from the brief are **better local**, and saying so is part of the answer.

| Service | Cls | HW | Mode | Input → Output | Ephemeral state | Destroyed | Why this side |
|---|---|---|---|---|---|---|---|
| **Context Builder** (assemble system + persona + memory + chunks + tools into a message array) | **L** | CPU | sync | local stores → message array | assembled buffer | after the request is issued | **Prompt authority must stay with the user.** The builder decides what the model may see; that is an access-control decision, not compute. It is also microseconds of string work. Its *expensive* half is the Context Distiller, which is remote. |
| **Prompt Optimizer** (rewrite/tune a prompt template against examples) | **S** | GPU | async batch | `{template, examples[], metric}` → `{candidates[], scores}` | candidate prompts, eval traces | end of batch | Offline, GPU-heavy, no tenant data if examples are synthetic/fixture. **Must be eval-gated** and never auto-applied to a live path. |
| **Citation Generator** (attach `[n]` markers + resolve to spans/bboxes) | **L** | CPU | sync | `{answer, chunks with char/page spans + bbox}` → `{answer with markers, citation[]}` | span map | on response | **This is the TRUST moat.** Rectangles come from deterministic extractors and resolve against blobs only the desktop holds. A VLM-proposed bbox measured IoU≈0 on this stack. The *semantic* half (does the claim match the span?) is remote — see Citation Validation. |
| **Markdown Renderer** (markdown/table/math/diagram → DOM) | **L** | CPU | sync | markdown → rendered view | parse tree | on unmount | Rendering on the server means shipping the answer back as HTML — more bytes, XSS surface, and no offline reading. Browsers render markdown in single-digit ms. |
| **Image Preprocessing** (decode · rotate · deskew · crop · normalize · tile) | **S** | GPU | sync | image bytes → normalized tensors/pages | decoded rasters | after the downstream stage consumes them | Feeds OCR/layout/VLM; fusing it into those services avoids a second upload. Distinct from OCR Enhancement (quality restoration). |
| **Vision Pipeline** (orchestrates classify → preprocess → layout → OCR → tables → fusion in one call) | **S** | GPU | async | document bytes + page selection → unified evidence bundle | all intermediate rasters and text | on response, or on job cancel | **This is the composite endpoint that fixes round-trip amplification** ([§10.2](#102-the-one-real-regression-risk-round-trip-amplification)) for documents: one upload, one result, no per-stage chatter. |
| **Continuous Batch Manager** (in-flight batching, prefill/decode interleave, preemption) | **S** | GPU | daemon | queued requests → batched GPU steps | batch slots, KV block refs | slot freed at sequence end | The mechanism that turns 273 GB/s into *aggregate* throughput. Distinct from the Admission Scheduler (which decides *whether* to admit) and the KV Cache Manager (which owns *blocks*). |

### 6.8 Container, interface, and scaling per service

The blanket claim "each gets a container" is wrong for several of these. Explicitly:

| Service | Own container? | Interface | Scales independently? |
|---|---|---|---|
| genius / fast lane / vision inference | **Yes** — one per model | OpenAI-compatible `/v1` | Concurrency slots (`-np`), not replicas |
| embed · rerank | **Yes** (one each) | `/v1/embeddings`, `/v1/rerank` | Yes — batch size |
| Unlimited-OCR · layout · tables · diagram · OCR enhancement · image preprocessing | **Shared "doc-vision" container** | HTTP + MCP | Yes — worker count, but bounded by VRAM |
| Vision Pipeline (composite) | **No** — orchestrator inside doc-vision | HTTP + MCP | Follows doc-vision |
| Semantic chunking · doc classification · metadata extraction | **Shared "doc-understanding" container** | HTTP + MCP | Yes |
| ASR · dictation · TTS · diarization | **Yes** — one speech container | HTTP + WebSocket | Yes |
| Query understanding · context distiller · dedup | **Shared "retrieval-aug" container** | HTTP + MCP | Yes |
| Evidence verification · hallucination detection · citation validation (semantic) · guardrail scanner | **Shared "verification" container** | HTTP + MCP | Yes |
| Agent turn executor | **Yes** | SSE `/v1/runs` (existing contract) | Yes — but each turn pins KV, so bounded by memory |
| Tool planner · workflow planner · model router · action intent proposer | **No** — inside the turn executor | Internal + MCP for direct use | Follows executor |
| Response post-processor | **No** — in the gateway stream path | Inline | Follows gateway |
| Factory extract (vision) | **Yes** | HTTP + MCP | Yes |
| Factory kernel (IR → verify → emit) | **Yes** — pure CPU, cheap to scale | HTTP + MCP | **Yes, freely** — the best scale-out candidate |
| Factory render · compile | **Yes** (one each) | HTTP | Yes — CPU-bound, so cap to leave cores for inference |
| Factory mesh (TRELLIS) | **Yes** | HTTP | No — ~22 GB VRAM, one at a time |
| Compute gateway · admission scheduler · token streaming | **Yes** — one control-plane container | mTLS HTTP/SSE + MCP gateway | Yes (stateless proxy) |
| GPU resource manager · KV cache manager · continuous batch manager | **No** — must live *inside* the serving process to touch VRAM | Admin API | n/a — one per GPU |
| Ephemeral session manager | **No** — colocated with KV manager | Admin API | n/a |
| Zero-persistence auditor | **Yes** — sidecar with host visibility | `/health` | n/a |
| Eval runner | **Yes** | HTTP + CLI | Yes |
| Prompt optimizer | **Yes** — offline profile only | CLI + HTTP | Yes |
| SearXNG | **Yes** (existing) | HTTP | Yes |

!!! note "What 'scales independently' means on one box"
    On a single Spark it means an **independent concurrency limit and memory budget** enforced by
    the GPU resource manager — not replica counts. Cross-Spark scale-out over ConnectX-7 becomes
    possible precisely *because* nothing is stateful: any Spark can serve any request.

---

## 7. The zero-persistence enforcement mechanism

A promise in a design doc is not an architecture. Make it structural:

| Control | Implementation | Failure mode it removes |
|---|---|---|
| **Read-only root filesystem** | `read_only: true` per container | Accidental writes anywhere |
| **tmpfs-only scratch** | `tmpfs: /tmp` with `size=`, `noexec`; **no named volumes** except read-only model mounts | Survives-reboot leftovers (today's `/tmp/uocr_*` leak, `factory-render`/`factory-compile` volumes) |
| **No writable volume in compose** | CI assertion over `deploy/spark/*.yml` | State creeping back in |
| **Content-free logging** | Log ids, hashes, byte counts, latencies — never text, prompts, filenames, or answers | Transcripts reconstructable from `agent.log` |
| **Explicit zeroization** | Overwrite decoded audio/image/prompt buffers before free on the hot paths | Memory-dump recovery |
| **Bounded KV TTL** | `kv_ttl` default 15 min; hard cap; sweeper thread | Indefinite retention of reasoning state |
| **Request self-containment test** | Cold-start the service, replay one request, assert identical output | Hidden server-side dependency on prior state |
| **Auditor health gate** | `/health` fails if any control is violated | Silent regression |

**Bug to fix before the port:** `ingest/unlimited-ocr/server.py` creates `/tmp/uocr_pdf_*`,
`/tmp/uocr_img_*`, `/tmp/uocr_out_*` via `mkdtemp` and **does not clean them up**. Under the
never-store rule this is a defect, not untidiness.

---

## 8. arm64 + Blackwell port list

Every server container must be rebuilt for `linux/arm64` and GB10 (`sm_121`, not `sm_89`).

| Component | Port difficulty | Note |
|---|---|---|
| llama.cpp CUDA (genius, fast, vision, embed, rerank) | **Medium** | Rebuild for Blackwell; expect one-time PTX JIT on first request — measure throughput on the *second* call |
| Unlimited-OCR (PyTorch) | **Medium** | arm64 CUDA wheels exist; eager/SDPA attention (no flash-attn) |
| ASR (faster-whisper / CTranslate2) | **Medium** | arm64 build required; moving to GPU is the payoff |
| Ingest (LiteParse, pypdfium2, python-docx/pptx) | **Easy** | Pure Python + portable natives |
| ODL tables (JVM) | **Easy** | arm64 JDK is fine |
| **PaddleOCR / paddlepaddle** | **Hard** | Weakest arm64 story. **Recommendation: retire from Spark** — keep on desktop CPU or replace with Unlimited-OCR + OCR Enhancement |
| CadQuery / OCCT (compile) | **Medium** | aarch64 conda-forge builds exist |
| OpenSCAD + xvfb (render) | **Easy** | Debian arm64 packages; still CPU-bound |
| **TRELLIS.2 mesh** | **Hard** | Custom CUDA kernels. **Defer** — eval-only feature |
| Sudachi | **Easy** | Moves to the desktop anyway |

---

## 9. Migration sequence

Ordered so each phase ships independently and never regresses the moat.

| Phase | Move | Exit gate |
|---|---|---|
| **P1 — Prove statelessness** | Add the Zero-Persistence Auditor; make every existing sidecar (ingest, OCR, Unlimited-OCR, ASR, render, compile) read-only + tmpfs; fix the `uocr` temp leak | Auditor green; existing eval numbers unchanged |
| **P2 — Move the signer** | Runtime emits unsigned `ActionIntent`; desktop validates against the frozen union and signs; remove `MOAT_SECRET` from every Hermes home | Byte-parity 20/20 + moat-loop smokes still pass; secret absent from server env |
| **P3 — Stateless turns** | Desktop supplies full `conversation_history` per turn; disable SessionDB writes; add ephemeral KV handle + TTL | Multi-turn recall verified with the server's `state.db` deleted between turns |
| **P4 — Split GBrain** | Extract `shinrai-index` as a local library (store, BM25, dense dot, RRF); keep only embed/rerank remote | Re-run the corporate eval: Recall@5 within noise of **90.3 %** |
| **P5 — Move the stores** | Core SQLite + blobs + factory jobs to the desktop; delete `/internal/read/*`; sync loop and connector vaults become desktop-side | Offline mode: browse, BM25 search, and open citations with Spark powered off |
| **P6 — Port to Spark** | arm64 + Blackwell rebuilds; gateway, admission control, GPU resource manager; retire `ws-llm-switch.sh` | Concurrency target met (e.g. 8 simultaneous turns) with p95 within budget |
| **P7 — New services** | Semantic chunking → context distiller → evidence verification → response post-processor, each **eval-gated** | Answer accuracy materially above **31.3 %** on the same corpus |

!!! warning "Eval-gate every new service"
    This codebase has a documented history of plausible-sounding additions measuring
    **net-negative** — multi-query RRF regressed recall and was defaulted off; a reflexion
    self-correction tier was removed after measurement. Each service in [§6](#6-new-stateless-services-to-build)
    must beat the recorded baseline on the real corpus before it goes on a user-waiting path.

---

## 10. Performance: does local state make it slower?

**No — most interactive operations get faster, because they stop crossing the network.** The work
that moves local is cheap CPU work; the work that stays remote is the work that was always the
bottleneck.

### 10.1 Where a grounded turn's time actually goes

| Stage | Runs | Cost | Notes |
|---|---|---|---|
| List chats / files / approvals / calendar | **Local SQLite** | **~1 ms** | Today: HTTPS through the tunnel → `core-be` → SQLite. Tens to hundreds of ms |
| Open a citation (fetch original PDF bytes) | **Local disk** | **instant** | Today: a 20 MB PDF streams over the tunnel — seconds |
| Query tokenization (Sudachi) | Local CPU | ~1–3 ms | Dictionary resident in memory |
| FTS5 BM25 ranking | Local SQLite | ~2–10 ms | Index lookup |
| Dense vector scan (numpy dot) | Local CPU | **~1 ms / 10 k chunks**, ~13 ms / 100 k | 1024-dim float32 = 4 KB per vector; it is a **memory-bandwidth read**, not real compute |
| RRF fusion + dedup | Local CPU | <1 ms | Arithmetic over ~100 candidates |
| **Query embed** (bge-m3, 1 text) | **Spark GPU** | ~10–20 ms + RTT | Single forward pass |
| **Rerank** (cross-encoder, ~50 passages) | **Spark GPU** | ~50–150 ms | The heaviest retrieval step |
| **Generation** (26B-A4B, ~400 tokens) | **Spark GPU** | **seconds** | Dominates everything above by 1–2 orders of magnitude |

**Retrieval is a rounding error against generation.** Moving the index local changes a ~10 ms
line item; it does not touch the seconds-long line item. Meanwhile every list, open, and preview
in the UI drops from a network round trip to a local file read.

### 10.2 The one real regression risk: round-trip amplification

Today `core-be` sits on the same docker network as GBrain, embed, rerank, and the runtime, so a
turn's internal hops are effectively free. If the desktop naively orchestrates each new service
as its own call — query-understanding → embed → rerank → distill → generate → verify — a turn
becomes **six desktop↔Spark round trips instead of one**.

| Link | RTT | Six round trips cost |
|---|---|---|
| LAN (desktop ↔ Spark, mTLS, same switch) | <1 ms | negligible |
| WAN / cloudflared tunnel | 20–100 ms | **120–600 ms of pure waiting** |

**Mitigations, in priority order:**

1. **Put Spark on the LAN.** Direct mTLS, not the tunnel. This is also why `cloudflared` is
   marked "keep only if remote access is a product requirement" in [§5.10](#510-platform-ops).
2. **Expose a composite pipeline endpoint.** One `POST /pipeline/turn` that carries history +
   retrieved chunks + budget and runs plan → distill → generate → verify **server-side in a
   single request**, streaming tokens back. The desktop supplies everything up front; the server
   still stores nothing.
3. **Overlap, don't serialize.** Embed the query while BM25 runs; start prefill while rerank
   finishes the tail.

### 10.3 Where it can genuinely feel slow

| Situation | Why | Mitigation |
|---|---|---|
| **Bulk first-time indexing** of a large library | SQLite is single-writer even in WAL | Batch inserts in one transaction per document; embedding is remote so the GPU is not the limit |
| **Very large local corpus** (≫100 k chunks) | Linear vector scan becomes tens of ms, then hundreds | Add an ANN index locally *only when measured* — today's brute force gives **exact** Recall@20 = 1.0, which an ANN index would trade away |
| **Thin laptop desktop** | Sudachi dictionary + vector pages resident in RAM | `mmap` the vectors; lazy-load the dictionary |
| **Many desktops, one Spark** | 273 GB/s shared across concurrent decode | Admission control + continuous batching ([§6.6](#66-platform-services)); this is a Spark capacity limit, **not** a consequence of local state — the current single-GPU workstation has the same ceiling |

### 10.4 Net verdict

| Dimension | Direction |
|---|---|
| UI responsiveness (lists, opens, previews, citations) | **Faster** — local reads replace network round trips |
| Retrieval latency | **Slightly faster** — index access loses a hop |
| Generation latency | **Unchanged** — same models, same GPU-bound work |
| First-token latency | **Unchanged on LAN**, worse on WAN unless composited |
| Desktop CPU/RAM | Modest increase (SQLite + vectors + Sudachi) |
| Desktop GPU | **Zero** — no local model weights, no VRAM floor |
| Works with the server off | **Yes** (read, BM25 search, open citations) vs. **no** today |

---

## 11. Identity and isolation: can someone with my login see my files?

### 11.1 How tenancy works today

`BE/src/lib/tenancy.ts` derives the namespace from the login itself:

`projects/shinrai/BE/src/lib/tenancy.ts`, lines 10–32:

```ts
// * perUserTenant() replaces that with a
// * deterministic per-(email, product) tenant id.

export function perUserTenant(email: string, product: Product): string {
    const prefix = product === "education" ? "edu" : product === "factory" ? "fac" : "corp";
    const digest = createHash("sha256").update(`${product} ${email}`).digest("hex").slice(0, 16);
    return `tenant-${prefix}-u-${digest}`;
}
```

Every namespaced table, every blob path, and every GBrain file keys off that `tenant_id`, and it
travels in the JWT `tid` claim. So:

> **An account *is* the data boundary.** Two people signing in with the same email and password
> resolve to the same `tenant_id` and therefore see the same chats, files, and brain. The system
> cannot distinguish "two people sharing one account" from "one person on two devices" —
> and it should not try to, because that is what an account means.

The same hash also encodes `product`, which is why the *same* email in `corporate` and
`education` lands in **distinct** tenants — that is Edu ⊥ Corp separation (sacred invariant #3).

### 11.2 What local-first changes — and it is significant

The architecture does not change *who is authorized*. It changes **what an attacker gets for
knowing a password**.

| | Today (server owns state) | Target (desktop owns state) |
|---|---|---|
| Where your files live | Shared server volume `be-data` | **Your desktop's disk** |
| Someone signs in as you **from their own machine** | Reaches `shinrai.shristyverse.com` from anywhere on the internet and **downloads everything** | Gets an **empty app**. Their local store has no data, and the server has nothing to hand over |
| To actually read your files they need | Your password | Your password **and** OS access to your machine |
| A compromised server leaks | Every tenant's documents, chats, mailboxes, OAuth refresh tokens | **In-flight requests only** — no history, no corpus, no credentials |

**That is the core security win: local-first converts "knows the password" into "has the
device."** Credentials alone stop being sufficient, because there is no remote copy to fetch.

### 11.3 What you still have to get right

Local state is not automatically private. These are requirements, not side effects:

| Requirement | Why | How |
|---|---|---|
| **Per-OS-user data directory** | Two people sharing one Windows/macOS login share the store | Store under the OS user profile, never a world-readable or shared path |
| **Encryption at rest keyed to the OS user** | A stolen laptop or a second admin account | OS keychain / DPAPI / Keychain Services; SQLite encrypted or full-disk encryption enforced |
| **Secrets in the keychain, not a dotfile** | `MOAT_SECRET`, Google refresh tokens, IMAP passwords are all in `~/.shinrai/product.env` and Core DB fields today | Platform credential store, unlocked by the OS session |
| **Separate store per product** | Edu ⊥ Corp becomes physical, not a query filter | One store file per `(principal, product)` — the same shape as today's `ns-*.db`, just relocated |
| **Per-desktop client identity to Spark** | Quotas, rate limits, revocation | mTLS client cert per device. **Not** for data isolation — there is no data on Spark to isolate |
| **Don't send a tenant name to Spark** | A stateless server has no use for it | Opaque per-device id for logging and quota only, explicitly non-authoritative ([§3.1](#31-a-simplification-that-falls-out)) |

### 11.4 The open question this raises

If one person legitimately wants their files on **two of their own machines**, that is
multi-device sync — and it reintroduces a server that holds user data. Do not solve it by
weakening this design. The two acceptable shapes:

- **End-to-end encrypted sync**: the server stores opaque ciphertext blobs it cannot decrypt.
  Keys never leave the devices. The server remains, in effect, stateless about *content*.
- **Device-to-device sync**: direct transfer over the LAN, no server copy at all.

Either is a separate feature with its own design; neither is in scope here. What matters is that
**Spark must not become that sync server** — that is the "remote GPU engine, not a cloud storage
backend" line.

---

## 12. What this buys

| Dimension | Effect |
|---|---|
| **Privacy** | The server has nothing to seize, subpoena, or leak. Edu ⊥ Corp separation becomes physical (separate local stores) rather than a server-side check. |
| **Latency** | Retrieval loses a network hop (index is local). Prefill-heavy grounding lands on FP4 silicon. Small deterministic work stops crossing the wire. |
| **Client resource use** | GPU work leaves the desktop entirely — no local model weights, no VRAM requirement. A CPU-only desktop becomes viable. |
| **Multi-user scalability** | One Spark serves many desktops because it holds no per-user state; continuous batching amortizes bandwidth. Adding a second Spark is trivial precisely because nothing is stateful. |
| **Resilience** | Spark reboot loses nothing. Today a lost `factory-jobs` volume or an in-flight `BackgroundTasks` restart destroys work. |
| **Offline** | Read, search (BM25), and cite with the server off. |
| **Simpler desktop?** | **No — deliberately more capable.** The desktop gains the stores, the signer, and the orchestrator. What it *loses* is every GPU dependency. The simplification lands on the **server**, which drops all six state blockers and its tenant model. |

---

## 13. Port and interface registry

Every listener in the repo, verified against source (not docs), with its target side. Everything
today binds `127.0.0.1` and is reached either through the cloudflared tunnel or via
`host.docker.internal`.

### 13.1 Product plane

| Port | Service | Source | Target side |
|---|---|---|---|
| **3001** | `core-be` (`PORT: "3001"`) | `deploy/product/docker-compose.yml:79-83`, `Dockerfile.be:18` | **Desktop** — becomes a local service or in-process |
| **3137** | `core-fe` | compose `:270-277`, `Dockerfile.fe:25` | **Desktop** — becomes the app shell |
| **8210** | `gbrain` (corporate + education) | compose `:37` | **Split** — store desktop, models Spark |
| **8212 → 8210** | `gbrain-factory` | compose `:58` | Same |
| **8209** | `ingest` sidecar | `ingest/docker-compose.yml`; probed in `ws-bootstrap.sh:223` | **Spark** |
| **8829** | `ocr-server` (PaddleOCR-jpn) | `ingest/docker-compose.yml`; `FACTORY_OCR_URL` in `ws-factory-sketch-verify.sh:22` | **Spark** (or retire — arm64) |
| **8211** | `asr` | `asr/docker-compose.yml` | **Spark** (CPU → GPU) |
| **9011 → 9010** | `unlimited-ocr` | compose `:170` | **Spark** |
| **8420** | `factory` API | compose `:201` | **Split** — orchestration desktop, compute Spark |
| **8421** | `factory-render` (OpenSCAD) | compose `:180` | **Spark** or desktop (CPU) |
| **8422** | `factory-compile` (CadQuery) | compose `:190` | **Spark** or desktop (CPU) |
| **8230 → 8080** | `searxng` | `deploy/searxng/docker-compose.yml:17` | **Spark** |
| — | `cloudflared` | compose | **Retire on LAN** |

### 13.2 Model plane

| Port | Service | Status |
|---|---|---|
| **8003** | `llm-genius` (Gemma 4 26B-A4B + mmproj) | Live · **Spark** |
| **8004** | `llm-qwopus` fast lane | Live · **Spark** |
| **8009** | `llm-qwen9b` vision | Live · **Spark** |
| **8220** | `llm-embed` (bge-m3) | Live, always-on · **Spark** |
| **8221** | `llm-rerank` (bge-reranker-v2-m3) | Live, always-on · **Spark** |
| **8005** | `coder` / legacy 12B factory-vision escape hatch (`factory_model_policy.py:30`) | Eval only |
| **8007** | `FACTORY_ERNIE_VL_URL` | Eval only |
| **8008** | `FACTORY_GENIE_VL_URL` | Eval only |
| **8207** | `mcp-asr` (legacy, profile-gated, commented in compose) | Superseded by `:8211` |
| **8090** | Shared OpenAI-compatible gateway fronting the genius | **Code default, deliberately bypassed** — see [§13.4](#134-three-defects-worth-fixing-before-the-port) |
| **11500** | External gateway used in some Factory eval docs | Eval only, not product |

### 13.3 Agent runtime plane

| Port | Runtime home | Model lane | Source |
|---|---|---|---|
| **8801** | `corporate` | genius | `ws-runtime-resync.sh:66`, `ws-product-deploy.sh:106` |
| **8802** | `education` | genius | `ws-runtime-resync.sh:67` |
| **8803** | `corporate-fast` (optional) | fast lane | `ws-runtime-resync.sh:70` |
| **8804** | `education-fast` (optional) | fast lane | `ws-runtime-resync.sh:71` |
| **8805** | `factory` | genius | `ws-runtime-resync.sh:68`, `systemd/shinrai-runtimes.service` |
| **8642** | **Hermes `api_server` DEFAULT_PORT** | — | `gateway/platforms/api_server.py:99-100` — **latent**, see below |

Bind host is `0.0.0.0` via `SHINRAI_RUNTIME_BIND_HOST` so containerized `core-be` can reach the
runtimes through `host.docker.internal` / `172.17.0.1`. Stale **socat** bridges on
`172.17.0.1:8801-8805` are the documented cause of container `fetch failed` / `401 Invalid API key`.

!!! success "A whole failure class disappears"
    Desktop → Spark over mTLS removes the `host.docker.internal` / socat-bridge / bind-host
    problem entirely, along with `ws-runtime-kill-socat.sh` and `ws-runtime-bind-all-fix.sh`.

### 13.4 Three defects worth fixing before the port

**1. `:8422` is double-allocated.** `factory-compile` binds it in compose (`:190`), and the mesh
client's own docstring points at it:

`projects/shinrai/factory/adapters/mesh_preview.py`, line 1:

```python
"""Mesh preview client — calls factory-mesh sidecar (:8422) when GPU eval window is open.
```

It never bites today only because `FACTORY_MESH_URL` is unset by default, so mesh is disabled.
Assign mesh its own port (e.g. `:8423`) before anyone enables it.

**2. Hermes silently binds `:8642` if `API_SERVER_PORT` is unset.** `DEFAULT_PORT = 8642` in
`api_server.py`. SHINRAI always sets the port per home, and the recent hardening work makes all
four `RUNTIME_PORT_*` values **required** from the protected `product.env` — but the library
default remains. On a shared Spark, a misconfigured runtime binding an unexpected port is a
surface you did not plan for. Add it to the Zero-Persistence Auditor's assertions: fail health if
any runtime listens on a port not in the declared allocation.

**3. Do not rebuild `:8090` as the Spark front door.** That shared OpenAI-compatible gateway is
the *documented code default* of `FACTORY_GENIUS_URL` / `SHINRAI_GENIUS_URL`, and the product
**bypasses it and addresses the genius directly** because the gateway **hangs on OpenAI
`tool_calls`**. The Compute Gateway in [§6.6](#66-platform-services) is the same architectural
shape, so it must pass tool-calling through correctly and be tested against a tool-calling turn —
not just a plain completion.

### 13.5 Out-of-plane listeners

| Port | Service | Note |
|---|---|---|
| **3000** (fallback **3010**) | Forgejo | `ws-bootstrap.sh:111,149,215`. Ops infrastructure, loopback-only, never on Spark |
| **7456** | Factory **Open Design** app (`OD_PORT`, `OD_WEB_PORT`) | `deploy/factory-open-design/docker-compose.yml:34-35` |
| **7457** | Open Design proxy (`OPEN_DESIGN_PROXY_PORT`) | `.env.example:1` |
| **7460** | Open Design mail intake (`FACTORY_MAIL_PORT`) | compose `:79` |
| **7461** | Open Design auth (`FACTORY_AUTH_PORT`) | compose `:173` |
| **8080** | Open Design local-model container | compose `:135` |

!!! warning "The 7456–7461 range is a separate product"
    Factory Open Design has **its own persistence model, its own auth edge, and its own data
    volume**. It is not covered by this analysis and must not be assumed to inherit the
    zero-persistence guarantee. If it ships alongside, it needs an independent local-first pass.

**Test-only ports** (fixtures in `ops/tests/core-auth-boundary.test.mjs`, never live): `8898`,
`8899`, `9811`–`9814`.

### 13.6 Suggested Spark allocation

With nothing stateful, ports become a flat service map. Reserve by plane so the auditor can assert
membership:

| Range | Plane |
|---|---|
| `8000–8099` | Model serving (genius, fast, vision, embed, rerank) |
| `8200–8299` | Document + speech compute (ingest, OCR, layout, tables, ASR/TTS) |
| `8400–8499` | Factory compute (extract, kernel, render, compile, mesh) |
| `8600–8699` | Agent turn executors |
| `8700–8799` | New quality/TRUST + retrieval-augmentation services |
| `8900–8999` | Control plane (gateway, admission, auditor, MCP) |

---

## Appendix A — the nine questions, answered per class

The brief asks nine questions of every component. Rather than repeat them 200 times, here is the
decision rule each class encodes. Any component can be re-derived from it.

| Question | LOCAL ONLY | SERVER STATELESS | SPLIT |
|---|---|---|---|
| Requires permanent user state? | **Yes — it owns it** | No | Yes, in its local half only |
| Can it be a stateless service? | No, by definition | **Yes, already or trivially** | Its compute half can |
| Can it run entirely on Spark? | No — that would recreate cloud storage | **Yes** | No — only the compute half |
| Can it discard all user data after the request? | No — discarding *is* data loss | **Yes** — that is the contract | Remote half yes; local half retains by design |
| Does moving it improve **performance**? | **No — it gets worse** (network hop replaces a ~1 ms local read) | **Yes** — GPU work the desktop cannot do well | Yes for the heavy half only |
| Does moving it reduce **client resource use**? | Marginally, at the cost of privacy | **Yes** — no local weights, no VRAM floor | Yes |
| Does moving it improve **multi-user scalability**? | No — per-user state on a shared box is the anti-goal | **Yes** — statelessness is what makes one Spark serve many desktops | Yes |
| Does moving it reduce **latency**? | **No** — it adds RTT | Yes for GPU-bound work; watch round-trip amplification ([§10.2](#102-the-one-real-regression-risk-round-trip-amplification)) | Yes if composited into one call |
| Does moving it simplify the desktop? | It is *why* the desktop exists | Yes — removes the GPU dependency entirely | Partially |

**The one-line test:** *if losing it would lose user work, it is LOCAL ONLY; if it is a pure
function of its inputs, it is SERVER STATELESS; if both are true of different halves, split it at
that seam.*

## Appendix B — coverage and explicit non-scope

**Classified in full:** all 22 BE route modules and every endpoint · all 40+ `BE/src/lib` modules
plus `middleware`, `events`, `db`, `app.ts`, `server.ts` · all 23 persisted tables · every
background worker, timer, queue and cache · GBrain (10 endpoints, 8 tables, every pipeline stage)
· ingest (5 endpoints, every parser/adapter, `coords`/`chunker`/`guards`) · both OCR services ·
ASR · all 5 model-serving services · the Hermes runtime plus the SHINRAI/`shinrai_read` overlays,
all 10 mint tools, all 6 memory tiers, and the 3 dev-loop agents · every Factory module across
`api`/`vision`/`kernel`/`engineering_parser`/`adapters` and all 4 sidecars · frontend routes,
client compute, and all 9 client-persistence keys · every compose service, volume, and ops script.

**Deliberately not classified module-by-module, with the reason:**

| Area | Why | What was done instead |
|---|---|---|
| `agents/hermes/` upstream internals (~900 test files, dozens of unused subsystems) | SHINRAI uses only the `api_server` platform and a toolset subset; classifying unused upstream code is noise | A **strip/disable audit** of the 14 subsystems that would break the never-store guarantee or open egress ([§5.7.1](#571-the-vendored-hermes-surface-a-strip-list-not-a-classification)) |
| `deploy/factory-open-design/` | A **separate product** — pinned upstream submodule, own compose, own persistence | Flagged in [§5.10](#510-platform-ops) as needing its own local-first pass; **not** covered by this analysis |
| Test suites (`tests/`, `*.test.mts`, `eval/` fixtures) | Never ship to a server image | Noted as dev-only; excluded from the image by policy |
| `node_modules/`, `datasets/**/hf/`, `evaluation/outputs/` | Generated/vendored artifacts, already gitignored | Called out as must-not-ride-into-the-image |
| Third-party model weights | Read-only mounts, not code | Covered as the **only** permitted persistent mount on Spark |

**Known open items this analysis surfaces but does not resolve:**

1. **Multi-device sync** for one user reintroduces a data-holding server — two acceptable shapes
   given in [§11.4](#114-the-open-question-this-raises), neither designed.
2. **The `factory` mint gap** — `_mint.py` accepts only `corporate|education`, so the factory
   runtime cannot mint today. Moving the signer to the desktop is the natural place to fix it.
3. **Auth model on a single-user desktop** — whether JWTs survive at all, or collapse into an
   OS-session check, is undecided ([§5.1](#51-core-backend-routes-besrcroutes)).
4. **Local ANN index** — deferred until a corpus size actually demands it; brute force is exact.
5. **Concurrency target** — how many simultaneous turns one Spark must serve is unset, and it
   determines the admission-control budget. Needs measurement, not estimation.
6. **Three port defects** found during the audit and not yet fixed: the `:8422` compile/mesh
   double-allocation, Hermes' latent `:8642` default bind, and the `:8090` tool-calling hang that
   the new Compute Gateway must not reproduce ([§13.4](#134-three-defects-worth-fixing-before-the-port)).
7. **`auxiliary_client.py` lane audit** — each side-LLM task can pin its own provider/base_url, so
   a config accident could route tenant text to a cloud endpoint. Needs an assertion, not a review.

## Related

- [Spark GPU OS](spark-gpu-os.md) — how the server plane actually works
- [Architecture review — 2026-07-25](spark-architecture-review-2026-07-25.md) — what is still missing
  before implementation, with a remediation plan
- [Client on-prem appliance architecture](../CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md) — the CPU/GPU plane split this builds on
- [Files, Ingest & RAG pipeline](../pipelines/files-rag.md) · [GBrain](gbrain.md) · [Agent runtime](agents.md)
- [Corporate RAG results — 2026-07-25](../evaluation/corporate-rag-results-2026-07-25.md) — the baseline every new service must beat
- [ADR-0004 HMAC approve-then-send](../adr/0004-hmac-approve-then-send.md) · [ADR-0005 Edu ⊥ Corp separation](../adr/0005-edu-corp-namespace-separation.md)
- [ADR-0001 SQLite per namespace](../adr/0001-sqlite-per-namespace.md) — the decision this architecture relocates rather than reverses

---

_Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · Analysis date 2026-07-25,
against the live codebase._
