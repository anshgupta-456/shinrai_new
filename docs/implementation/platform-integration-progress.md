---
title: Platform Integration Phase — progress
description: >-
  Progress ledger for integrating Spark into the Shinrai product plane without
  modifying Spark Phase 3 architecture or starting Meetings/SIL application work.
date: 2026-08-02
last_updated: 2026-08-05
---

# Platform Integration Phase — progress

| Field | Value |
|---|---|
| Audit A/B | [platform-integration-phase-audit-2026-08-02.md](platform-integration-phase-audit-2026-08-02.md) |
| C/D validation | [platform-integration-cd-validation-report-2026-08-02.md](platform-integration-cd-validation-report-2026-08-02.md) |
| Spark Phase 3 | Frozen — no runtime/ABI changes |
| After Phase 6 | **Next parallel track** — [spark-parallel-tracks-2026-08-03](spark-parallel-tracks-2026-08-03.md) |
| Era B combined status | [era-b-cutover-status-2026-08-05](era-b-cutover-status-2026-08-05.md) — what has been built/proven through laptop Hermes |

---

## Status by phase

| Phase | Status | Notes |
|---|---|---|
| **A** Audit | ✅ | Subsystem inventory + dependency graph |
| **B** Matrix | ✅ | Integration matrix |
| **C** Wiring | ✅ | SparkClient + OpenAI embed/rerank adapters + SSE generate |
| **D** Live validation | ✅ | H200 live **5/5** 2026-08-03 (`:8900`) — health · embed · rerank · genius · GBrain spark embed |
| **D–H** product plane | ✅ verify | GBrain/Ingest/Factory/Moat/Memory already wired (Hermes path) |
| **I** E2E | ✅ | Gateway+GBrain embed live · Core binding hermetic+live ✅ · Core platform ingest hermetic ✅ · **live Core→sidecar→GBrain→Spark ingest ✅** · GBrain spark rerank hermetic ✅ |
| **J** Bugfixes | ✅ | SSE generate fix; health/error mapping |
| **K** Deliverables | ✅ | See validation report |

### Live cutover checklist (H200)

1. ✅ Spark gateway up (`http://127.0.0.1:8900`); aliases embed/rerank/genius flipped
2. ✅ Live smoke — [evidence/platform-live-cutover-h200-2026-08-03.json](evidence/platform-live-cutover-h200-2026-08-03.json)
3. ✅ GBrain embed → Spark:
   - `SHINRAI_EMBED_URL=http://127.0.0.1:8900`
   - `SHINRAI_EMBED_BACKEND=spark`
   - Spark model alias forced via `SHINRAI_SPARK_EMBED_MODEL=embed` (HF id `BAAI/bge-m3` is registry-only)
4. 🟢 Core JWT ↔ Spark identity — hermetic HTTP **4/4** + **live** ephemeral `:3011` + **long-lived `:3001` cutover** with tunnel (2026-08-04). Live ingest E2E ✅.
5. ✅ Record live evidence (this ledger + evidence JSON)

**Live (2026-08-03 H200):** gateway ready · embed 1024-d · rerank · genius SSE · GBrain spark embed 1×1024.

**B1 restore (2026-08-03 later):** re-wired to binding architecture (feasibility B1 / Arch Rev §7) after an accidental bare restart lost GPU access:
- `ops/h200-spark-b1-bringup.sh` — `gpurun -g 1`, `PATH` includes `~/ansh/llama.cpp/build/bin`, `max_llm_residents=1`, H200 memory pools from `config/base.toml`
- aliases **embed + rerank + genius** only (co-resident 4B/12B **superseded** — roadmap §6)
- embed/rerank manifests **pinned** (`idle_timeout_s=0`) so quiet periods no longer drain auxiliaries
- smoke re-passed 5/5 — [evidence/platform-live-cutover-h200-2026-08-03.json](evidence/platform-live-cutover-h200-2026-08-03.json)
- helpers: `ops/h200-spark-reenable-aliases.sh`, `ops/h200-platform-live-cutover-smoke.sh`

**Hermetic prep (2026-08-03):** GBrain `EmbedClient` supports `SHINRAI_EMBED_BACKEND=spark` — live proven on H200 (alias `embed` via `SHINRAI_SPARK_EMBED_MODEL`).

**Hermetic identity (2026-08-03):** Core tenant → Spark Bearer map + auto `session_id=core:{tenant}:{product}:{user}`; fail-closed when `SHINRAI_SPARK_REQUIRE_MAP=1`. Smoke covers map hit, require miss, default-token fallback. Authed binding probe never returns the token.

**Token identity cutover (2026-08-04):** H200 B1 bringup default `H200_SPARK_TOKEN_IDENTITY=1` → `SPARK_SECURITY__IDENTITY_MODE=token` + `~/.shinrai/spark-dev-tokens.txt`. Fake mode remains via `H200_SPARK_TOKEN_IDENTITY=0`. Platform smoke/reenable pass Bearer. (Do not use a bare `SPARK_TOKEN_*` env flag — Spark rejects unknown `SPARK_` keys.)

---

## Phase C/D — what landed

| File | Role |
|---|---|
| `BE/src/lib/sparkClient.ts` | Public-gateway client: health report, SSE generate/stream/cancel, embed(+OpenAI compat), rerank(+documents), ocr, error map, optional `identity` |
| `BE/src/lib/sparkIdentity.ts` | Core tenant → Spark Bearer map + session_id correlation + auth helper |
| `BE/src/routes/spark.ts` | Authed `GET /agent/spark/binding` + `/agent/spark/status` (token never returned) |
| `BE/src/app.ts` | `/health` → `spark` = full health report; mounts spark router |
| `BE/tests/spark-client.smoke.mjs` | Hermetic protocol suite + identity map/require + optional `SHINRAI_SPARK_LIVE=1` |
| `BE/tests/spark-binding.smoke.mjs` | Hermetic authed `/agent/spark/binding` + `/status` (no token leak) |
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
6. Remaining blockers — B1–B6 desktop-owns-state (SessionDB/moat); optional WS compose spark-cutover default. Live Core cutover + ingest E2E ✅ 2026-08-04
7. **Embed adapter** — **sufficient** + GBrain spark backend live; do not modify Spark  
8. **OCR** — optional only; policy aligns **P5-C4**; topology host `default_url` is `:9011` (container `:9010`)  
9. **Production readiness** — Spark embed/rerank/genius live on H200 when host up; Core product plane cutover incomplete (opt-in compose/env only)  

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

**H200 server-plane port audit (2026-08-04):** REQUIRED Spark `:8900` + engines, Unlimited-OCR `:9010`, Paddle `:8829`, ingest `:8209`. **ASR `:8211` later staged** (`ops/h200-asr-bringup.sh`; kotoba + large-v3-turbo) and healthy when H200 was last up. **Not on H200 (WS/laptop plane):** `:3001` BE, `:3137` FE, `:8210` GBrain, Hermes, Factory. Audit: `ops/h200-server-port-audit.sh`.

**Wiring alignment (2026-08-04):** Core/FE defaults → `:3001`; ASR/Factory host fallbacks → `127.0.0.1`; Factory genius → `:8003`; WS host OCR → `:9011`. Brief: [cursor-wiring-brief.md](cursor-wiring-brief.md). Topology JSON host OCR `default_url` is **`:9011`** (container_url `:9010`) — freeze-blocker note superseded.

**Product Spark cutover wiring (2026-08-04):** Opt-in `deploy/product/docker-compose.spark-cutover.yml` + `ops/h200-spark-product-cutover-env.sh`. GBrain gained `SHINRAI_RERANK_BACKEND=spark` (passages + alias `rerank`). Hermetic backends unit **90 passed**. Live H200 re-enable hit `unsigned` on admin enable after B1 restart — restore aliases before claiming live cutover. Default compose still llm-embed/llm-rerank. B1–B6 SessionDB/moat move not started.

**H200 B1 restored + cutover prove (2026-08-04):** Root cause of `unsigned` enable = missing `model.yaml.minisig` under `REQUIRE_SIGNATURES=false` (AcceptUnsigned needs a signature *file*; catalog admits `signed=False` otherwise). `ops/h200-spark-b1-bringup.sh` now stages dummy minisigs. Live: embed/rerank/genius enable+flip, health ready, embed 1024-d, generate OK, gbrain embed OK. GBrain spark rerank fixed: omit `top_n` (Spark `extra=forbid`). Spark binds loopback-only on H200 — laptop must tunnel. Stopped before Hermes SessionDB / moat-to-desktop (B1–B6 programme).

**Laptop Spark tunnel cutover (2026-08-04):** `ops/h200-spark-laptop-tunnel.sh` LocalForwards `8900/9010/8211` to H200 loopback. Live prove via tunnel: health ready, embed 1024-d, rerank 200, GBrain spark embed+rerank OK, Core `spark-laptop-prove.ts` (`CORE_OK`), ASR health OK. Cutover env comments point at tunnel. Stopped before SessionDB/moat (B1–B6).

**Live authed Core→Spark identity (2026-08-04):** H200 Spark flipped to `identity_mode=token` via `H200_SPARK_TOKEN_IDENTITY=1` + `~/.shinrai/spark-dev-tokens.txt` (lab token; never commit). `/health/*` and `/v1/*` require Bearer. Bringup/reenable/smoke pass Bearer via bash arrays. Live on H200: enable+flip embed/rerank/genius + platform smoke **5/5** with auth. Laptop tunnel proved **401 without / 200 with** Bearer. Ephemeral Core `/agent/spark/binding` prove script: `ops/h200-spark-authed-binding-prove.ts` (token gate OK earlier; full Core HTTP prove blocked mid-run when H200 SSH timed out). Long-lived laptop `:3001` still has `SHINRAI_SPARK_URL` unset — restart with cutover env to expose binding on the product BE. Stopped before B1–B6.

**Authed binding hermetic + H200 outage (2026-08-04):** Added `BE/tests/spark-binding.smoke.mjs` (`npm run test:spark-binding`) — Core JWT→map binding HTTP **4/4** without GPU (no token leak; REQUIRE_MAP 403; status honest when gateway dead). H200 `192.168.2.69` currently **unreachable** (ping/SSH timeout) — re-run `npx tsx ops/h200-spark-authed-binding-prove.ts` when host returns. Product `:3001` cutover restart deferred until Spark tunnel works again.

### Resume when H200 is back

1. Confirm Spark token mode still up (or `bash ops/h200-spark-b1-bringup.sh`). ✅ done 2026-08-04
2. Laptop tunnel: `ops/h200-spark-laptop-tunnel.sh` (or PowerShell `ssh -L 8900/9010/8211`). ✅
3. `SHINRAI_SPARK_URL=http://127.0.0.1:8900 SHINRAI_SPARK_TOKEN=<redacted: rotate and supply via environment> npx tsx ops/h200-spark-authed-binding-prove.ts` ✅ `AUTHED_BINDING_LIVE_OK`
4. Start/restart product Core `:3001` with `ops/h200-spark-product-cutover-env.sh` exports (laptop Core was down). ✅ long-lived `:3001` cutover 2026-08-04
5. **live product ingest E2E** ✅ `ops/h200-live-ingest-e2e-prove.ts` → `LIVE_INGEST_E2E_OK`. Tunnel now includes `:8209`.
6. **laptop one-shot + long-lived Core binding** ✅ `ops/h200-laptop-cutover-up.sh` + `ops/h200-laptop-cutover-prove.ts` → `LAPTOP_CUTOVER_PROVE_OK`.
7. **FE-facing API smoke + WS compose opt-in helper** ✅ `ops/h200-fe-cutover-smoke.ts` → `FE_CUTOVER_SMOKE_OK` (health/binding/status/chats/brain dense); `ops/ws-product-spark-cutover.sh` keeps default compose on llm-* (override only). Do not start B1–B6 unless explicitly asked.

**Product ingest Spark hermetic E2E (2026-08-04):** Platform embed is **GBrain-owned** (Core `/agent/ingest` only POSTs `/index`). Added `brain/tests/test_spark_index_search_e2e.py` — Spark backend `/index`→`/search` with Bearer assert (**2 passed**); `test_spark_sends_bearer_from_spark_token` on EmbedClient. Local-first `embedViaSpark` now forwards `SHINRAI_SPARK_TOKEN`/`SHINRAI_EMBED_TOKEN`. Live Core→sidecar→GBrain→Spark still needs H200. Stopped before B1–B6.

**Core platform ingest→GBrain hermetic (2026-08-04):** Added `BE/tests/platform-ingest-gbrain.smoke.mjs` (`npm run test:platform-ingest`) — fake sidecar + fake GBrain, local-first OFF: principal ns on `/ingest` form + `/index` body, Edu⟂Corp wall, honest skip on brain 503 / grounding OFF, sidecar 502 → **5/5**. Live Core→sidecar→GBrain→Spark still blocked on H200. Stopped before B1–B6.

**GBrain spark rerank hermetic (2026-08-04):** H200 still unreachable (SSH timeout). Closed offline gap: `TestRerankSparkBackend.test_spark_sends_bearer_from_spark_token` + `test_spark_search_rerank_sends_bearer_and_omits_top_n` (index→search with `SHINRAI_RERANK_BACKEND=spark`, Bearer on embed+rerank, no `top_n`/`documents`) — **7 passed**. Live Core cutover / ingest E2E still needs H200. Stopped before B1–B6.

**H200 restored + live authed binding (2026-08-04):** Host back; Spark `:8900` was down → `ops/h200-spark-b1-bringup.sh` → **B1 BRINGUP OK** (token identity, embed/rerank/genius enable+flip, platform smoke 5/5). Laptop tunnel up; `/health/ready` **401** without Bearer. `npx tsx ops/h200-spark-authed-binding-prove.ts` → **AUTHED_BINDING_LIVE_OK** (embed 401/200 gate + ephemeral Core binding/status reachable+live). Laptop GBrain spark embed **1×1024** + rerank via tunnel OK. Fixed `ops/h200-spark-laptop-prove.sh` for Bearer under token identity. Product Core `:3001` not running on laptop (cutover restart deferred). Unlimited-OCR `:9010` not listening on H200 (ingest `:8209` is). Next: start OCR if needed → live Core→sidecar→GBrain→Spark ingest E2E when `:3001` or ephemeral product path is up. Stopped before B1–B6.

**ONE command H200 server bringup (2026-08-04):** Added `ops/h200-server-bringup.sh` — single entrypoint for the compute plane (Paddle `:8829` → Unlimited-OCR `:9010` → ingest `:8209` → ASR `:8211` warm → Spark B1 `:8900`), skip-if-healthy, ends in port audit. Unlimited-OCR now **eager-loads** on startup (`model_loaded=true` after bringup, not lazy on first parse). Port audit uses Bearer for Spark under token identity. Live: **H200 SERVER BRINGUP OK** — all REQUIRED ports 200 + OCR `model_loaded=true`. Operator: `bash ops/h200-server-bringup.sh` on H200. Stopped before B1–B6 / long-lived `:3001`.

**Live product Core + ingest E2E (2026-08-04):** Laptop tunnel extended with ingest `:8209`. Started long-lived Core `:3001` with cutover env (Spark/OCR/ingest via tunnel, GBrain local `:8210` spark backends). `ops/h200-live-ingest-e2e-prove.ts` → **LIVE_INGEST_E2E_OK** — Core `/agent/ingest` 201 `chunks_indexed=1` → GBrain `/search` `dense_used=true` hit [evidence](evidence/live-ingest-e2e-h200-2026-08-04.json). Platform Phase **I** live ingest closed. B1–B6 SessionDB/moat still not started.

**Laptop cutover one-shot + Core binding prove (2026-08-04):** Added `ops/h200-laptop-cutover-up.sh` (tunnel + env recipes) and `ops/h200-laptop-cutover-prove.ts`. Cutover env fragment now includes `SHINRAI_INGEST_URL` / `SHINRAI_BRAIN_URL` / `SHINRAI_UNLIMITED_OCR_URL`. Live against long-lived Core `:3001`: Spark 401/200 Bearer gate, ingest/GBrain/Core health 200, `/agent/spark/binding` ok+token_present (no leak), `/agent/spark/status` reachable+live → **LAPTOP_CUTOVER_PROVE_OK**. Brief §1 documents laptop ONE command. Optional next: FE smoke / WS compose default cutover. B1–B6 not started.

**FE cutover smoke + WS compose helper (2026-08-04):** `ops/h200-fe-cutover-smoke.ts` → **FE_CUTOVER_SMOKE_OK** — Core `/health`, `/agent/spark/binding|status`, `/agent/chats`, `/agent/brain/search` with `dense_used=true` (no Next `:3137` required). Added opt-in `ops/ws-product-spark-cutover.sh` (validate / `--up` / `--down`); compose override gains `SHINRAI_SPARK_TOKEN_MAP`. Default `docker-compose.yml` still llm-embed/llm-rerank — cutover stays override-only. Platform live-cutover optional ops closed on laptop. B1–B6 not started.

**H200 GPU teardown after cutover proves (2026-08-04):** Live platform proves done → added `ops/h200-server-teardown.sh` (default stops Spark `:8900` + Unlimited-OCR `:9010`; `--all` also stops CPU sidecars). Live run: Spark+OCR down; GPUs **0 MiB** used. Hermetic non-GPU continue: `test:spark-binding` 4/4 + `test:platform-ingest` 5/5 green. CPU ports Paddle/ingest/ASR left warm. Bring back: `bash ops/h200-server-bringup.sh`. B1–B6 not started.

**Lab stack parked idle (2026-08-04 evening):** Tunnel had died (`Connection reset`). Laptop Core/FE/GBrain already down. Ran `ops/h200-server-teardown.sh --all` → Spark/OCR/Paddle/ingest/ASR all **down**; all 4×H200 GPUs **0 MiB**. Platform live-cutover lane **complete + parked**. Resume live: H200 `bash ops/h200-server-bringup.sh` → laptop `bash ops/h200-laptop-cutover-up.sh` (+ Core/GBrain). Next programme (explicit ask only): B1–B6 SessionDB/moat-to-desktop — do not start without ask.

**B1 local-first chats/turns (2026-08-04):** Started desktop-owns-state programme at Core wedge. `catalog.db` now stores chats/turns/summaries under `SHINRAI_DATA_ROOT` when `SHINRAI_LOCAL_FIRST=1` (`localFirst/catalogDb.ts` + `chats.ts`). Gated: `routes/chats.ts` CRUD + turn persist (fail-closed on user append), episodic memory + omnisearch chat hits. Runs journal stays on Core. Hermetic `npm run test:local-first` (ingest + chats) **ALL GREEN**. Moat (B6) / Hermes SessionDB (B4) untouched.

**B4 local-first history injection (2026-08-04):** When `SHINRAI_LOCAL_FIRST=1`, Core builds prior transcript from `catalog.db` (`buildConversationHistory` / `priorTurnsForHistory`) and sends `conversation_history` on Hermes `POST /v1/runs` (explicit history wins over SessionDB hydration). `runChatTurn` gains optional `conversationHistory`. Hermetic history smoke **ALL GREEN**; full `test:local-first` green. Honesty: SessionDB may still write on Hermes — SoR for FE remains catalog; full SessionDB disable/delete still deferred. Moat (B6) untouched.

**B1 local-first durable runs (2026-08-04):** When `SHINRAI_LOCAL_FIRST=1`, durable run journal (`runs` + `run_events`) lands on workspace `catalog.db` instead of Core `shinrai.db`. Wired: `LocalChatStore` run APIs · `agentRuntime` journal/insert/terminal · chat `active-run` / resume / stop via `coreHandleFor`. Chat delete cascades run rows. Hermetic `test:local-first:runs` + full `test:local-first` green. Moat (B6) / full SessionDB disable still deferred.

**B4 SessionDB write-suppress (2026-08-04):** Hermes VENDOR #11f — when `POST /v1/runs` includes `conversation_history` (local-first always does), `_create_agent(attach_session_db=False)` → `session_db=None` so the turn neither creates nor appends SessionDB rows. Appliance path unchanged (no history key → hydrate+persist). Hermetic `local-first-sessiondb-suppress.smoke` + full `test:local-first` green. Full `state.db` delete-between-turns still deferred; moat (B6) untouched.

**B6 unsigned ActionIntent wedge (2026-08-04):** Opt-in `SHINRAI_MOAT_UNSIGNED_INTENT=1` on Hermes → mint tools emit `__shinrai_action_intent__` (no `MOAT_SECRET` on runtime). `api_server` forwards `action_intent` on `tool.result`. Core `signActionIntent` first-signs with `SHINRAI_MOAT_SECRET`, ns-cross-checks tenant/product, persists, FE still gets `approval_draft`. Landing verify unchanged. Hermetic `test:local-first:moat` + Python mint test. Appliance default unchanged (Hermes still signs). Full secret purge from Hermes homes + desktop keychain sole-signer still deferred.

**B1/B6 local-first approvals + Hermes secret omit (2026-08-04):** Approval drafts (insert/claim/resolve/list) live on workspace `catalog.db` when `SHINRAI_LOCAL_FIRST=1` (`routes/approvals.ts` + `agentRuntime` persist). `mk-home.sh` with `SHINRAI_LOCAL_FIRST=1` writes `SHINRAI_MOAT_UNSIGNED_INTENT=1` and **omits** `MOAT_SECRET` from the Hermes `.env` (Core keeps `SHINRAI_MOAT_SECRET`). Hermetic `local-first-approvals.smoke` green. OAuth/IMAP vaults still Core DB.

**GBrain local-first retirement wedge (2026-08-04):** Under `SHINRAI_LOCAL_FIRST=1`, `brainBaseUrl` returns null (no GBrain HTTP). Semantic memory (`remember`/`recall`/`listMemory*`) lands on catalog `memory_facts`; `index` is a no-op (local ingest already owns vectors). `brainAvailable` keeps FE `/brain/memory` alive. Hermetic `test:local-first:gbrain` green.

**Stage-7 F11 key-split Core inject (2026-08-04):** Core accepts desktop-injected `SHINRAI_CRED_ENC_KEY` (HKDF(WDK,`cred-enc-v1`) hex) for vault AES; `SHINRAI_MOAT_SECRET` remains signing-only when split is set. HKDF labels byte-match `desktop/stage7/src/keys.js`. Appliance without `CRED_ENC_KEY` keeps legacy `SHA256(MOAT_SECRET)`. Hermetic `test:local-first:keys` green (F11: moat cannot open cred ciphertext; moat rotate keeps vaults). Full Electron keychain broker / desktop-as-mint still deferred (Core still first-signs unsigned intents).

**Stage-7 keychain→Core env broker (2026-08-04):** `desktop/stage7/src/keyBroker.js` unwraps WDK via device key and returns Core child env (`MOAT_SECRET` + `CRED_ENC_KEY` + `LOCAL_FIRST` + `DATA_ROOT`) — never raw WDK. Hermetic `test:local-first:broker` + stage7 gate **30/30** (was 23). Desktop-owned mint (Core still first-signs unsigned ActionIntents) + full Electron main spawn of Core still deferred.

**Desktop-owned mint port (2026-08-04):** `SHINRAI_MOAT_MINT_EXTERNAL=1` → Core `signActionIntent` refuses; `mintActionIntent` uses a registered handler (`setMoatMintHandler` / `createDesktopMintHandler(wdk)`). KeyBroker sets the external-mint flag for local-first Core env. Hermetic `test:local-first:desktop-mint` + stage7 gate **33/33**. Full Electron main spawn of Core + in-process handler registration at boot still deferred.

**Core spawn + mint boot (2026-08-04):** `spawnCoreWithBrokeredEnv` (Node fork stand-in for utilityProcess) injects keyBroker env; child + `server.ts` call `installDesktopMintFromEnv`. Hermetic `test:local-first:spawn` + stage7 gate **36/36**. Real Electron `utilityProcess` shell packaging still deferred.

**Electron utilityProcess Core (2026-08-04):** `mode: "electron"` + `coreBeChildElectron.cjs` (MessagePort; no strip-types — Electron forbids it in NODE_OPTIONS). `seedWorkspaceForBroker` avoids better-sqlite3 ABI mismatch in Electron main. Live prove: `npm run gate:electron-core` → **5/5** (`stage7-electron-core-win32-2026-08-04.json`). Hermetic stage7 gate **38/38**. Full desktop shell product UI still deferred.

**Desktop shell wedge (2026-08-04):** `desktop/shell/` — filesystem workspace picker + `ui-session.json` restore (§24.1) + `openWorkspaceWithCore` (Stage-7 fork). No SQLite in main. Hermetic `npm run gate` → **13/13**. BrowserWindow chrome / DESIGN-LANGUAGE renderer still deferred.

**Electron BrowserWindow picker chrome (2026-08-04):** `desktop/shell` ships cream/ink/terracotta picker (`renderer/picker.*`) + preload IPC + `electronMain.cjs`. Default open does not attach Core (`SHINRAI_SHELL_ATTACH_CORE=1` opt-in). Hermetic gate **13/13**; `npm run gate:electron` → **9/9** (`shell-electron-win32-2026-08-04.json`). Richer DESIGN-LANGUAGE product chrome beyond picker + RSS governor attach to product Main still deferred.

**Electron BrowserWindow Core attach (2026-08-04):** `SHINRAI_SHELL_ATTACH_CORE=1` opens via utilityProcess (`mode: electron`; `SHINRAI_SHELL_CORE_MODE=fork` escape). Prove: `npm run gate:electron-attach` → **10/10** (ready/handler, UI “Core attached”, ping, sole-signer mint, close clears Core) — `shell-electron-attach-win32-2026-08-04.json`. Richer DESIGN-LANGUAGE product chrome + RSS→Main still deferred.

**Shell Main RSS governor attach (2026-08-04):** product `electronMain` loads Stage-12 `FleetRssGovernor` via `rssAttach.js` (interval + open/close tick; content-free `shell:rss` IPC). Prove: `npm run gate:electron-rss` → **10/10** (`shell-electron-rss-win32-2026-08-04.json`). Measured idle ~278 MB vs §1.5 **260 MB** target (`footprint_ok: false` idle; hard ceiling OK) — footprint tune still deferred. Richer DESIGN-LANGUAGE product chrome beyond picker still deferred.

**Idle RSS product-plane tune (2026-08-04):** Chromium `Utility` was misclassified as product `core`, inflating §1.5. Governor now name-gates `shinrai-core` / catalog only; `footprint_ok` uses **product_rss** (main·renderer·core·workers). Prove: stage12 gate **26/26**; shell `gate:electron-rss` **11/11** with `idle_footprint_ok_260` — product ≈174 MB / 260 MB (fleet `total_rss` still includes Chromium helpers). §1.5 + minimum-spec clarified. Richer DESIGN-LANGUAGE product chrome beyond picker still deferred.

**DESIGN-LANGUAGE product shell chrome (2026-08-05):** open workspace is no longer a blank status screen — fixed topbar (SHINRAI · product chip · workspace) + Corp/Edu nav rail + three-question briefing (mine / needs me / genius) + EN↔JA chrome locale. Picker stays brand-first. Prove: `gate:electron` **13/13** (rail, brief×3, locale); `gate:electron-rss` **11/11**. Page surfaces (email/meetings/…) and dock still deferred.

**Rail page surfaces (2026-08-05):** each Corp/Edu rail item navigates a page-scoped cockpit (title · lede · mine/needs/genius · honest empty body). Approvals explicitly has no dock. Prove: `gate:electron` **17/17** (email nav, approvals no-dock, edu grading). AssistantDock + live mailbox/calendar data still deferred.

**AssistantDock desktop (2026-08-05):** page-scoped dock with topbar hanko launcher, 2 verb chips, glass composer, side/wide + history stub; **no dock on Approvals or Assistant**. Composer records local turns only (honest deferred until Core agent SSE). Prove: `gate:electron` **22/22**. Live mailbox/calendar data + Core dock turns still deferred.

**Core dock turns (2026-08-05):** `dock_turn` IPC on Core child — fork persists via localFirst catalog; Electron utilityProcess replies + Main JSONL journal (no better-sqlite3 ABI). Dock composer routes to Core when attached. Prove: hermetic shell gate **14/14** (`core_dock_turn_persisted`); `gate:electron-attach` **12/12** (dock IPC + UI). Full Hermes `/v1/runs` SSE still deferred. Live mailbox/calendar data still deferred.

**Hermes dock SSE (2026-08-05):** Core `dock_turn` prefers Hermes `POST /v1/runs` + SSE (`dockHermesTurn.js`) when `SHINRAI_AGENT_RUNTIME_URL_*` + `KEY_*` are in launch env (forwarded by `defaultBaseEnv`); fail-soft to local stub. Electron Main returns `hermes`/`run_id` and journals them. Prove: hermetic shell gate **15/15** (`core_dock_turn_hermes`); `gate:electron-attach` **13/13** (mock Hermes + UI). Live mailbox/calendar data + streaming dock deltas still deferred.

**Live page data (2026-08-05):** Core `page_list` — fork reads local-first inbox/calendar mirrors and refreshes `page-cache/*.json`; Electron utilityProcess reads page-cache only (no better-sqlite3 ABI). Shell renderer fills Email/Calendar/Meetings lists when Core attached. Prove: hermetic **17/17** (`page_list_*_mirror`); `gate:electron-attach` **15/15** (cache IPC + email UI). Live Gmail/Graph sync into those mirrors + meetings catalog + dock streaming deltas still deferred.

**Dock streaming deltas (2026-08-05):** Hermes `message.delta` → Core `dock_delta` side-channel → Main `shell:dockDelta` → renderer assistant bubble (`onDockDelta`). Final `dock_turn` still returns full reply + `streamed`/`delta_count`. Prove: hermetic **18/18** (`core_dock_turn_streamed`); `gate:electron-attach` **16/16** (`ui_deltas≥2`). Live Gmail/Graph sync + meetings SoR still deferred.

**Meetings catalog SoR (2026-08-05):** local-first `meetings` table (catalog v8) + `upsertMeeting`/`listMeetings`; fork `page_list` meetings from mirror (writes page-cache); Electron still cache-backed. Prove: hermetic **19/19** (`page_list_meetings_mirror`); `gate:electron-attach` **17/17** (meetings UI). Live Gmail/Graph sync into mirrors + ASR→meetings row wiring still deferred.

**ASR/minutes → meetings catalog (2026-08-05):** `touchMeetingCatalog` fail-soft upsert — recording on audio upload, `transcribed`+`has_transcript` after ASR, `failed` on ASR fail, `minutes_ready`+`has_minutes` on moat writeback. Meetings file plane uses local-first catalog when `SHINRAI_LOCAL_FIRST=1`. Prove: `test:local-first:meetings` ALL GREEN; record-executors + shell gate **19/19** regression. Live Gmail/Graph sync into desktop mirrors still deferred.

**Laptop Hermes + Core chat (2026-08-05 evening):** Windows Git Bash `ops/laptop-hermes-cutover-up.sh` → Hermes `:8801` healthy; genius `model.api_key` + runtime_provider Spark-token fallback closed Hermes→`:8910` 401; Core rewired + turn prove → **CORE_HERMES_CHAT_OK**. Combined record: [era-b-cutover-status-2026-08-05](era-b-cutover-status-2026-08-05.md).

**Product WS → Spark/laptop cutover (2026-08-05):** No third GPU plane. Matrix [`product-ws-to-spark-local-matrix.md`](product-ws-to-spark-local-matrix.md). Genius Hermes/BE/Factory → H200 authenticated OpenAI proxy `:8910` (`ops/h200-genius-openai-proxy.sh`, Spark ABI untouched). Fast-lane collapsed (B1). Embed/rerank + OCR/ASR via existing Spark/H200 siblings. `docker-compose.spark-cutover.yml` retargets gbrain/core-be/factory. Cutover env + tunnel + bringup + `ws-runtime-resync` + `llm.ts` Bearer wired.

**Live start (2026-08-05):** H200 `h200-server-bringup` **OK** (Spark `:8900` · genius proxy `:8910`→engine `:8082` · OCR `:9010` · Paddle `:8829` · ASR `:8211` · ingest `:8209`). Laptop SSH tunnel up. Prove via tunnel: genius `chat/completions` → `CUTOVER_OK`; Spark embed **200**. Proxy discovery fixed (llama.cpp `models[]` + prefer gemma `:8082`). Cutover env at `%USERPROFILE%\.shinrai\spark-cutover.env`.

**Laptop product plane (2026-08-05 later):** GBrain `:8210` (Spark embed/rerank) + Core BE `:3001` (cutover `.env`) live. `npx tsx ops/h200-laptop-cutover-prove.ts` → **LAPTOP_CUTOVER_PROVE_OK** (Spark 401/200 · ingest · gbrain · core · `/agent/spark/binding` · `/agent/spark/status`). Hermes corporate later started via `ops/laptop-hermes-cutover-up.sh` → **CORE_HERMES_CHAT_OK** (see evening block above).

**Live ingest E2E (2026-08-05):** `npx tsx ops/h200-live-ingest-e2e-prove.ts` → **LIVE_INGEST_E2E_OK** — Core ingest 201 · GBrain search dense hits · evidence `docs/implementation/evidence/live-ingest-e2e-h200-2026-08-04.json`. Full Core→H200 sidecar→GBrain→Spark path green on laptop cutover.

**Desktop mirror sync (2026-08-05):** Core `page_sync` — `mode=fixture` upserts local-first mirrors (fork) / page-cache (Electron); `mode=live` calls Google `syncInboxOnce`/`syncCalendarOnce` when connected, fail-soft `no_account` otherwise, then refreshes page-cache. Shell Refresh button on Email/Calendar/Meetings. Prove: hermetic **22/22** (`page_sync_*`); `gate:electron-attach` **19/19** (fixture UI + refresh visible). Live OAuth-connected Google prove on a workstation still deferred.

**B4 SessionDB ephemeral wipe (2026-08-04):** After history-supplied `/v1/runs` turns, Hermes purges the session row; with `SHINRAI_SESSIONDB_EPHEMERAL=1` (`mk-home` under `SHINRAI_LOCAL_FIRST=1`) unlinks `$HERMES_HOME/state.db` when idle (VENDOR #11h). Multi-turn recall SoR = Core catalog `conversation_history`. Hermetic `local-first-sessiondb-ephemeral.smoke` + Python SessionDB wipe test green.

**B1 local-first inbox/calendar mirrors (2026-08-04):** Email/calendar read-plane tables (`email_accounts`, `inbox_threads`/`inbox_messages`, `calendar_cals`/`calendar_events`, `email_ai_cache`) land on workspace `catalog.db` when `SHINRAI_LOCAL_FIRST=1` (`openMirrorStore`). Wired: Gmail/IMAP sync · triage · inbox/calendar routes · internal-read · omnisearch. Factory stays Core. Hermetic `test:local-first:mirrors` green.

**B1 local-first files catalog (2026-08-04):** File metadata SoR moves to workspace `catalog.db` when `SHINRAI_LOCAL_FIRST=1` (ends Core `insertFile` dual-write). Wired: ingest local branch · `routes/files.ts` list/get/content/pages/preview/delete · omnisearch file hits · `documentText`/`deleteDocument` local index. Content serves from CA blobs via `blob_hash`+`blob_ext` in meta. Hermetic `test:local-first:files` green.

**B6 local-first credential vaults (2026-08-04):** Google / IMAP / GitHub encrypted account rows land on workspace `catalog.db` (`openCredentialStore`). OAuth/IMAP/connectors routes + token client + email executors + sync-loop namespace discovery wired. Inbox/calendar *mirror* tables remain Core for now. AES still keyed by Core `SHINRAI_MOAT_SECRET`. Hermetic `test:local-first:vaults` green.

