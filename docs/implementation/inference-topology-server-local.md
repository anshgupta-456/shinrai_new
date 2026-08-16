---
title: Inference topology — server vs local
description: Binding split for LLM, embed/rerank, OCR, vision, ASR between Spark server and desktop.
date: 2026-08-03
last_updated: 2026-08-04
---

# Inference topology — what runs where

Authority: [spark-stateless-compute](../architecture/spark-stateless-compute.md) · [desktop-runtime](../architecture/desktop-runtime.md) · Arch Rev §7 / feasibility **B1** · [OCR recommendation](platform-integration-spark-ocr-recommendation.md).

Machine-readable: `projects/spark/config/inference-topology.json` · desktop `stage9/src/inferenceTopology.js`.

## Vertical slice status (2026-08-03)

| Piece | Status |
|---|---|
| Local blob + catalog + index | ✅ Stage 4 ingest (`serverCompute`) |
| Product OCR (Unlimited-OCR multipart) | ✅ `stage4/sparkExtract.js` · Stage 9 `spark-doc-parse` |
| Spark embed 1024-d → local vectors | ✅ `stage4/sparkEmbed.js` |
| Local BM25 + dense retrieve | ✅ Stage 5 `embedFn` / dim=1024 |
| Gate | `cd projects/shinrai/desktop/stage4 && npm run gate:slice` |

Hermetic stubs when `SIL_PRODUCT_OCR_URL` / `SHINRAI_SPARK_URL` unset. Live URLs optional.

## Core local-first wedge (2026-08-04)

Opt-in on **desktop/laptop Core** (or bind-mounted data root). Default remains server-owned Core.

| Env | Meaning |
|---|---|
| `SHINRAI_LOCAL_FIRST=1` | Enable wedge (default off) |
| `SHINRAI_DATA_ROOT` | **Required** when enabled — workspace root |
| `SIL_PRODUCT_OCR_URL` or `SHINRAI_UNLIMITED_OCR_URL` | Unlimited-OCR multipart (never Spark `/v1/ocr`) |
| `SHINRAI_SPARK_URL` | Spark gateway; embed alias `embed`, dim 1024 |

| Piece | Status |
|---|---|
| Config + workspace binder | ✅ `BE/src/lib/localFirst/` |
| Local CA blob + index + vectors | ✅ under `SHINRAI_DATA_ROOT/workspaces/<id>/` |
| Ingest + brain search routes | ✅ gated in `routes/ingest.ts` · `routes/brain.ts` |
| `gbrainClient.search` / `searchRaw` / `searchGrounded` | ✅ local-first branch (omnisearch + grounding inherit) |
| **Chats / turns (B1 transcript)** | ✅ `catalog.db` via `localFirst/chats.ts`; gated in `routes/chats.ts` + memory episodic + omnisearch chats |
| **Explicit history → Hermes (B4 wedge)** | ✅ local-first builds `conversation_history` from catalog and sends on `POST /v1/runs` (wins over SessionDB hydrate) |
| **Durable runs journal (B1 runs)** | ✅ `runs` + `run_events` on `catalog.db`; `agentRuntime` + active-run/resume routes gated |
| **SessionDB write-suppress (B4 / P3)** | ✅ Hermes `attach_session_db=False` when `conversation_history` key present (VENDOR #11f) |
| **SessionDB ephemeral wipe (B4 / P3)** | ✅ after history-supplied turns purge session; `SHINRAI_SESSIONDB_EPHEMERAL=1` unlinks `state.db` when idle (VENDOR #11h) |
| **Unsigned ActionIntent (B6 wedge)** | ✅ `SHINRAI_MOAT_UNSIGNED_INTENT=1` → Hermes emits intent; Core `signActionIntent` first-signs |
| **Approvals on catalog.db (B1/B6)** | ✅ local-first drafts + CAS land on workspace catalog; `mk-home` omits `MOAT_SECRET` when `SHINRAI_LOCAL_FIRST=1` |
| **OAuth/IMAP/GitHub vaults (B6)** | ✅ encrypted credential rows on `catalog.db`; `openCredentialStore` + sync-loop discovery |
| **Files catalog (B1)** | ✅ `files` on `catalog.db` + content/pages/preview from local CA blobs; no Core `insertFile` dual-write |
| **Inbox/calendar mirrors (B1)** | ✅ threads/messages/cals/events/`email_ai_cache` on `catalog.db`; `openMirrorStore` gates sync+routes |
| **GBrain retirement wedge** | ✅ `brainBaseUrl` null under local-first; semantic `memory_facts` on catalog; remember/recall/list/index no HTTP |
| **F11 key-split Core inject (Stage-7)** | ✅ `SHINRAI_CRED_ENC_KEY` for vault AES; moat-sign ≠ cred-enc; HKDF matches desktop `stage7/keys.js`; legacy SHA256(MOAT) when unset |
| **Keychain→Core env broker (Stage-7)** | ✅ `keyBroker.brokerCoreEnvFromWorkspace` — device unwrap → derived keys only; sets `MOAT_MINT_EXTERNAL`; `test:local-first:broker` |
| **Desktop-owned mint port** | ✅ `SHINRAI_MOAT_MINT_EXTERNAL=1` + `setMoatMintHandler` / `createDesktopMintHandler`; Core refuses first-sign |
| **Core spawn + mint boot** | ✅ fork stand-in + `installDesktopMintFromEnv`; `test:local-first:spawn` |
| **Electron utilityProcess Core** | ✅ `mode:"electron"` + MessagePort child; `gate:electron-core` 5/5; stage7 gate 38/38 |
| **Desktop shell wedge** | ✅ picker + session restore + Core attach; `desktop/shell` gate **13/13** |
| **Electron BrowserWindow picker** | ✅ cream/ink/terracotta chrome + IPC open/close/restore; `gate:electron` **9/9**; Core attach opt-in via `SHINRAI_SHELL_ATTACH_CORE` |
| **Electron BrowserWindow Core attach** | ✅ `ATTACH_CORE=1` → utilityProcess Core + desktop mint; `gate:electron-attach` **13/13** |
| **Shell Main RSS governor** | ✅ Stage-12 `FleetRssGovernor` on product Main; `gate:electron-rss` **11/11**; idle **product ≈174 MB ≤ 260** (Chromium helpers excluded from footprint) |
| **DESIGN-LANGUAGE shell chrome** | ✅ topbar · Corp/Edu rail · 3-question briefing · EN/JA; `gate:electron` **13/13** |
| **Rail page surfaces** | ✅ Corp/Edu page cockpits + honest empties; Approvals no-dock; `gate:electron` **17/17** |
| **AssistantDock desktop** | ✅ hanko launcher · chips · composer · no Approvals/Assistant; `gate:electron` **22/22** |
| **Core dock turns** | ✅ `dock_turn` IPC + localFirst/journal; hermetic **18/18** · `gate:electron-attach` **16/16** |
| **Hermes dock SSE** | ✅ Core prefers `/v1/runs`+SSE when runtime URL/key set; fail-soft stub; Main forwards `hermes`/`run_id` |
| **Live page data** | ✅ `page_list` email/calendar/meetings from mirrors (fork) / page-cache (Electron); shell list UI |
| **Dock streaming deltas** | ✅ `message.delta` → `dock_delta` → renderer bubble; `streamed`/`delta_count`/`ui_deltas` proved |
| **Meetings catalog SoR** | ✅ local-first `meetings` (catalog v8) + mirror `page_list`; Electron via page-cache |
| **ASR/minutes → meetings** | ✅ `touchMeetingCatalog` on upload/ASR/fail/minutes writeback; `test:local-first:meetings` |
| **Desktop mirror sync** | ✅ `page_sync` fixture + live Google fail-soft; shell Refresh; hermetic **22/22** · attach **19/19** |
| Hermetic smoke | ✅ `npm run test:local-first` (+ keys + broker + desktop-mint + spawn + meetings) |
| Live prove (H200 OCR+embed) | ✅ 2026-08-04 real Unlimited-OCR + Spark embed · Paddle `:8829` up · [evidence](evidence/local-first-live-h200-2026-08-04.json) |

**Do not enable** on multi-tenant appliance until workspace-per-user mapping is complete.

**Still deferred:** live OAuth-connected Gmail/Graph sync prove on a workstation (path is wired; needs connected account).

**Product WS → Spark/laptop (2026-08-05):** ownership matrix + genius OpenAI proxy `:8910` + cutover env collapses fast-lane; compose override retargets Core/Factory/GBrain. See [product-ws-to-spark-local-matrix.md](product-ws-to-spark-local-matrix.md).

**Fix (2026-08-04):** Hermes `/v1/runs` treated empty `conversation_history: []` as absent (`if raw_history:`), so SessionDB still hydrated on local-first turn 1. Now key presence wins (including `[]`). Core always sends the key when local-first. Catalog store handles are cached.

## One picture

```text
LOCAL (laptop / desktop)
  owns: catalog · blobs · index · chats · moat · credentials
  runs: MCP broker · 8 local MCP servers · orchestrator · Sudachi/FTS · Core/Hermes
  does NOT ship: genius / embed / OCR / ASR as required installs

SERVER (Spark / H200)
  B1 pinned: genius(26B) · embed · rerank     ← Spark aliases + genius OpenAI proxy :8910
  product OCR: Unlimited-OCR (SIL_PRODUCT_OCR_URL)  ← NOT Spark /v1/ocr
  ASR: whisper lane (SHINRAI_ASR_URL)
  vision: genius mmproj when wired; Factory Qwen = optional H200 sidecar
  remote MCP: spark-embed|rerank|doc-parse|vision|transcribe|cad|websearch

NO Product WS GPU plane — see product-ws-to-spark-local-matrix.md
```

## Server MUST have (B1 live cutover)

| Alias / service | Role | Bring-up |
|---|---|---|
| `genius` | Sole LLM | `ops/h200-spark-b1-bringup.sh` |
| genius OpenAI proxy `:8910` | Hermes/BE/Factory chat+tools | `ops/h200-genius-openai-proxy.sh` |
| `embed` | bge-m3, pinned, `idle_timeout_s=0` | same B1 |
| `rerank` | bge-reranker-v2-m3, pinned | same |
| Unlimited-OCR | Product document OCR + bbox TRUST | Host publish **`:9011`→`:9010`** — `SIL_PRODUCT_OCR_URL=http://127.0.0.1:9011/v1/parse` (WS). Container DNS: `http://shinrai-unlimited-ocr:9010/v1/parse`. Bare H200 process bind may use host `:9010` — do not confuse with WS sibling MCP on `:9010`. |
| ASR (optional warm) | Meetings audio → transcript | `SHINRAI_ASR_URL` |

`max_llm_residents=1`. Co-resident 4B+12B is **superseded**. Fast-lane collapses to genius under cutover.

## Local MUST have

| Piece | Role |
|---|---|
| Workspace DB + blobs + index | Permanent state |
| MCP broker + policy + pins | Sole tool path |
| 8 local MCP | filesystem · workspace · git · retrieval · context · calendar · email · plugin-bridge |
| Local guards before upload | Never send zip-bombs / oversize |

## OCR / vision — do not confuse

| Path | Where | Product default? |
|---|---|---|
| Unlimited-OCR / LiteParse / Paddle | **Server** (product OCR) | **Yes** |
| Spark `POST /v1/ocr` | Spark architectural kind | **No** (ops/SIL proof only) |
| Vision caption | Server via `spark-vision` → genius | When mmproj wired |
| Laptop OCR models | Forbidden as required path | No |

## Gate

```bash
cd projects/shinrai/desktop/stage9 && npm run gate
```

Proves local plane clean · B1 max_llm=1 from topology JSON · remote embed/rerank/doc-parse/vision/transcribe · path+egress denials.
