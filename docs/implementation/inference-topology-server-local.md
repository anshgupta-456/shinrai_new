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
| Hermetic smoke | ✅ `npm run test:local-first` (ingest + chats + history) |
| Live prove (H200 OCR+embed) | ✅ 2026-08-04 real Unlimited-OCR + Spark embed · Paddle `:8829` up · [evidence](evidence/local-first-live-h200-2026-08-04.json) |

**Do not enable** on multi-tenant appliance until workspace-per-user mapping is complete.

**Still deferred:** MOAT secret (B6) · OAuth/IMAP vaults · full Hermes SessionDB disable/delete (B4 complete) · durable `runs` journal on desktop · full GBrain retirement · Core files catalog dual-write cleanup.

## One picture

```text
LOCAL (laptop / desktop)
  owns: catalog · blobs · index · chats · moat · credentials
  runs: MCP broker · 8 local MCP servers · orchestrator · Sudachi/FTS
  does NOT ship: genius / embed / OCR / ASR as required installs

SERVER (Spark / appliance GPU+CPU)
  B1 pinned: genius(26B) · embed · rerank     ← aliases only
  product OCR: Unlimited-OCR (SIL_PRODUCT_OCR_URL)  ← NOT Spark /v1/ocr
  ASR: whisper lane (SHINRAI_ASR_URL)
  vision: genius mmproj when wired (payload images only)
  remote MCP: spark-embed|rerank|doc-parse|vision|transcribe|cad|websearch
```

## Server MUST have (B1 live cutover)

| Alias / service | Role | Bring-up |
|---|---|---|
| `genius` | Sole LLM | `ops/h200-spark-b1-bringup.sh` |
| `embed` | bge-m3, pinned, `idle_timeout_s=0` | same |
| `rerank` | bge-reranker-v2-m3, pinned | same |
| Unlimited-OCR | Product document OCR + bbox TRUST | Host publish **`:9011`→`:9010`** — `SIL_PRODUCT_OCR_URL=http://127.0.0.1:9011/v1/parse` (WS). Container DNS: `http://shinrai-unlimited-ocr:9010/v1/parse`. Bare H200 process bind may use host `:9010` — do not confuse with WS sibling MCP on `:9010`. |
| ASR (optional warm) | Meetings audio → transcript | `SHINRAI_ASR_URL` |

`max_llm_residents=1`. Co-resident 4B+12B is **superseded**.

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
