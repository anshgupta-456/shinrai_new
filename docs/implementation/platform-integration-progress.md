---
title: Platform Integration Phase — progress
description: >-
  Progress ledger for integrating Spark into the Shinrai product plane without
  modifying Spark Phase 3 architecture or starting Meetings/SIL application work.
date: 2026-08-02
last_updated: 2026-08-04
---

# Platform Integration Phase — progress

| Field | Value |
|---|---|
| Audit A/B | [platform-integration-phase-audit-2026-08-02.md](platform-integration-phase-audit-2026-08-02.md) |
| C/D validation | [platform-integration-cd-validation-report-2026-08-02.md](platform-integration-cd-validation-report-2026-08-02.md) |
| Spark Phase 3 | Frozen — no runtime/ABI changes |
| After Phase 6 | **Next parallel track** — [spark-parallel-tracks-2026-08-03](spark-parallel-tracks-2026-08-03.md) |

---

## Status by phase

| Phase | Status | Notes |
|---|---|---|
| **A** Audit | ✅ | Subsystem inventory + dependency graph |
| **B** Matrix | ✅ | Integration matrix |
| **C** Wiring | ✅ | SparkClient + OpenAI embed/rerank adapters + SSE generate |
| **D** Live validation | ✅ | H200 live **5/5** 2026-08-03 (`:8900`) — health · embed · rerank · genius · GBrain spark embed |
| **D–H** product plane | ✅ verify | GBrain/Ingest/Factory/Moat/Memory already wired (Hermes path) |
| **I** E2E | 🟡 | Gateway+GBrain embed live; Core authed binding + product ingest E2E still open |
| **J** Bugfixes | ✅ | SSE generate fix; health/error mapping |
| **K** Deliverables | ✅ | See validation report |

### Live cutover checklist (H200)

1. ✅ Spark gateway up (`http://127.0.0.1:8900`); aliases embed/rerank/genius flipped
2. ✅ Live smoke — [evidence/platform-live-cutover-h200-2026-08-03.json](evidence/platform-live-cutover-h200-2026-08-03.json)
3. ✅ GBrain embed → Spark:
   - `SHINRAI_EMBED_URL=http://127.0.0.1:8900`
   - `SHINRAI_EMBED_BACKEND=spark`
   - Spark model alias forced via `SHINRAI_SPARK_EMBED_MODEL=embed` (HF id `BAAI/bge-m3` is registry-only)
4. 🟡 Core JWT ↔ Spark identity — hermetic + `/agent/spark/binding` shipped; **live authed call** still open (identity_mode=`fake` on this H200 gateway)
5. ✅ Record live evidence (this ledger + evidence JSON)

**Live (2026-08-03 H200):** gateway ready · embed 1024-d · rerank · genius SSE · GBrain spark embed 1×1024.

**B1 restore (2026-08-03 later):** re-wired to binding architecture (feasibility B1 / Arch Rev §7) after an accidental bare restart lost GPU access:
- `ops/h200-spark-b1-bringup.sh` — `gpurun -g 1`, `PATH` includes `~/ansh/llama.cpp/build/bin`, `max_llm_residents=1`, H200 memory pools from `config/base.toml`
- aliases **embed + rerank + genius** only (co-resident 4B/12B **superseded** — roadmap §6)
- embed/rerank manifests **pinned** (`idle_timeout_s=0`) so quiet periods no longer drain auxiliaries
- smoke re-passed 5/5 — [evidence/platform-live-cutover-h200-2026-08-03.json](evidence/platform-live-cutover-h200-2026-08-03.json)
- helpers: `ops/h200-spark-reenable-aliases.sh`, `ops/h200-platform-live-cutover-smoke.sh`

**Hermetic prep (2026-08-03):** GBrain `EmbedClient` supports `SHINRAI_EMBED_BACKEND=spark` — live proven on H200 (alias `embed` via `SHINRAI_SPARK_EMBED_MODEL`).

**Hermetic identity (2026-08-03):** Core tenant → Spark Bearer map + auto `session_id=core:{tenant}:{product}:{user}`; fail-closed when `SHINRAI_SPARK_REQUIRE_MAP=1`. Smoke covers map hit, require miss, default-token fallback. Authed binding probe never returns the token. H200 gateway currently `identity_mode=fake`.

---

## Phase C/D — what landed

| File | Role |
|---|---|
| `BE/src/lib/sparkClient.ts` | Public-gateway client: health report, SSE generate/stream/cancel, embed(+OpenAI compat), rerank(+documents), ocr, error map, optional `identity` |
| `BE/src/lib/sparkIdentity.ts` | Core tenant → Spark Bearer map + session_id correlation + auth helper |
| `BE/src/routes/spark.ts` | Authed `GET /agent/spark/binding` + `/agent/spark/status` (token never returned) |
| `BE/src/app.ts` | `/health` → `spark` = full health report; mounts spark router |
| `BE/tests/spark-client.smoke.mjs` | Hermetic protocol suite + identity map/require + optional `SHINRAI_SPARK_LIVE=1` |
| Embed decision | [platform-integration-embed-adapter-decision.md](platform-integration-embed-adapter-decision.md) |
| OCR recommendation | [platform-integration-spark-ocr-recommendation.md](platform-integration-spark-ocr-recommendation.md) |

Env:

| Var | Meaning |
|---|---|
| `SHINRAI_SPARK_URL` | Gateway base; unset = OFF |
| `SHINRAI_SPARK_TOKEN` | Optional Bearer (single-tenant fallback) |
| `SHINRAI_SPARK_TOKEN_MAP` | JSON `coreTenantId → token \| {token, spark_tenant}` |
| `SHINRAI_SPARK_REQUIRE_MAP` | `1` = fail-closed if tenant missing from map |
| `SHINRAI_SPARK_TIMEOUT_MS` | Default 30000 |
| `SHINRAI_SPARK_LIVE` / `SHINRAI_SPARK_LIVE_URL` | Optional live probe in smoke |
| `SHINRAI_EMBED_BACKEND=spark` | GBrain uses Spark `/v1/embed` |
| `SHINRAI_SPARK_EMBED_MODEL` | Spark alias (default `embed`; do not send HF ids) |

Hermes chat path **unchanged**. Product OCR **unchanged**.

---

## Phase K — deliverables

1. **Dependency graph / matrix** — A/B audit + canvas  
2. **Files modified** — listed above  
3. **Bugs fixed** — SSE generate assumption; thin health; coarse errors  
4. **Integration tests** — hermetic 10/10 passed  
5. **Live Spark report** — ✅ H200 2026-08-03 [evidence](evidence/platform-live-cutover-h200-2026-08-03.json)  
6. **Remaining blockers** — Core authed binding live proof (token identity); product ingest E2E  
7. **Embed adapter** — **sufficient** + GBrain spark backend live; do not modify Spark  
8. **OCR** — optional only; policy aligns **P5-C4**  
9. **Production readiness** — Spark embed/rerank/genius live on H200; Core product plane cutover incomplete  

## Out of scope (stop line)

- Meetings pipeline  
- SIL DAG / recipes (see Phase 4/5 programmes)  
- Hermes replacement  
- Spark scheduler/residency/ABI changes  

## MCP three-plane (GPU OS §9 / Desktop §14)

| Plane | Status | Notes |
|---|---|---|
| **Local** (8 servers) | ✅ Stage 9 | filesystem · workspace · git · retrieval · context · calendar · email · plugin-bridge |
| **Broker** | ✅ | sole path · policy · pins · 256 KiB caps · UNTRUSTED fence |
| **Remote (Spark)** | ✅ hermetic | embed · rerank · **doc-parse (product OCR)** · vision · transcribe · cad · websearch |

Gate **52/52** (`projects/shinrai/desktop/stage9`). Binding split: [inference-topology-server-local](inference-topology-server-local.md) · `projects/spark/config/inference-topology.json`.

**OCR / vision:** product OCR = Unlimited-OCR on **server** (`SIL_PRODUCT_OCR_URL`); Spark `/v1/ocr` stays optional architectural only; vision/ASR are remote MCP → server. Laptop does not host required OCR/LLM weights.

**Desktop vertical slice (2026-08-03):** Stage 4 `serverCompute` + `npm run gate:slice` — local blob/chunks/1024-d vectors; server OCR+embed (hermetic stubs or live URLs).

**Core local-first ingest wedge (2026-08-04):** opt-in `SHINRAI_LOCAL_FIRST=1` + required `SHINRAI_DATA_ROOT` — Core BE mirrors Stage 4 extract/embed contracts under `BE/src/lib/localFirst/`; ingest skips GBrain write + server blob put (metadata pointer OK); brain/`gbrainClient` search (incl. omnisearch + `searchGrounded`) hits local FTS+dense. Smoke: `cd projects/shinrai/BE && npm run test:local-first` (6/6). Moat/chat/OAuth/Hermes SessionDB unchanged. Topology note: [inference-topology-server-local](inference-topology-server-local.md). Do not enable on multi-tenant appliance until workspace-per-user mapping is complete.

**Core local-first live prove (2026-08-04):** ✅ Spark embed + real Unlimited-OCR · [evidence/local-first-live-h200-2026-08-04.json](evidence/local-first-live-h200-2026-08-04.json).

**H200 server-plane port audit (2026-08-04):** REQUIRED all up — Spark `:8900` + engines `:8080/8081/8082`, Unlimited-OCR `:9010` (`model_loaded`), Paddle `:8829`, ingest `:8209`. **Gap:** ASR `:8211` — models not staged (`~/ansh/models/asr`). **Not on H200 (WS plane):** `:3001` BE, `:3137` FE, `:8210` GBrain, `:8801` Hermes, `:8420` Factory, `:8220/8221` direct embed/rerank. **`:8229` unused** (not Paddle). Audit: `ops/h200-server-port-audit.sh` · evidence [h200-server-port-audit-2026-08-04.json](evidence/h200-server-port-audit-2026-08-04.json).
**Wiring alignment (2026-08-04):** Core/FE defaults → `:3001`; ASR/Factory host fallbacks → `127.0.0.1` (compose keeps service DNS); Factory genius → `:8003` (not `:8090`); WS host OCR → `:9011`. Brief: [cursor-wiring-brief.md](cursor-wiring-brief.md). **Spark freeze blocker:** `projects/spark/config/inference-topology.json` still lists host `default_url` `:9010` — desktop exports `PRODUCT_OCR_HOST_DEFAULT=…:9011` until a Spark-lane owner updates the JSON.

**Product Spark cutover wiring (2026-08-04):** Opt-in `deploy/product/docker-compose.spark-cutover.yml` + `ops/h200-spark-product-cutover-env.sh`. GBrain gained `SHINRAI_RERANK_BACKEND=spark` (passages + alias `rerank`). Hermetic backends unit **90 passed**. Live H200 re-enable hit `unsigned` on admin enable after B1 restart — restore aliases before claiming live cutover. Default compose still llm-embed/llm-rerank. B1–B6 SessionDB/moat move not started.

**H200 B1 restored + cutover prove (2026-08-04):** Root cause of `unsigned` enable = missing `model.yaml.minisig` under `REQUIRE_SIGNATURES=false` (AcceptUnsigned needs a signature *file*; catalog admits `signed=False` otherwise). `ops/h200-spark-b1-bringup.sh` now stages dummy minisigs. Live: embed/rerank/genius enable+flip, health ready, embed 1024-d, generate OK, gbrain embed OK. GBrain spark rerank fixed: omit `top_n` (Spark `extra=forbid`). Spark binds loopback-only on H200 — laptop must tunnel. Stopped before Hermes SessionDB / moat-to-desktop (B1–B6 programme).

**Laptop Spark tunnel cutover (2026-08-04):** `ops/h200-spark-laptop-tunnel.sh` LocalForwards `8900/9010/8211` to H200 loopback. Live prove via tunnel: health ready, embed 1024-d, rerank 200, GBrain spark embed+rerank OK, Core `spark-laptop-prove.ts` (`CORE_OK`), ASR health OK. Cutover env comments point at tunnel. Stopped before SessionDB/moat (B1–B6).
