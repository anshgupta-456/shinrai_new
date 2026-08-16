---
title: Era B cutover — combined status (what has been done)
description: >-
  Single combined record of the Spark/H200 + laptop product cutover (Era B):
  design law, artifacts built, live proves, programme M1–M6, bugs fixed,
  multi-LLM posture, and remaining work. Founder locked Era B 2026-08-05.
date: 2026-08-05
last_updated: 2026-08-06
status: living
---

# Era B cutover — combined status (what has been done)

| Field | Value |
|---|---|
| Design locked | **Era B** — Spark/H200 B1 (`max_llm_residents=1`) |
| Not this path | Era A Product-WS co-resident genius+Qwopus+Qwen on one GPU box |
| Programme milestones | **M1–M6 complete** (2026-08-05 → 2026-08-06) |
| Post-M6 audit | **STOP** — [matches architecture](post-m6-repository-consistency-audit-2026-08-06.md); founder decisions only |
| Era B completion audit | **COMPLETE 2026-08-06** — [era-b-complete-consistency-audit](era-b-complete-consistency-audit-2026-08-06.md); next = [SIL-X blueprint](sil-expansion-programme-blueprint-2026-08-06.md) (do **not** extend Era B) |
| Authority | [inference-topology-server-local](inference-topology-server-local.md) · [product-ws-to-spark-local-matrix](product-ws-to-spark-local-matrix.md) · [cursor-wiring-brief](cursor-wiring-brief.md) · Arch Rev §7 · `projects/spark/config/inference-topology.json` |
| Progress ledger | [platform-integration-progress](platform-integration-progress.md) |
| Parallel tracks | [spark-parallel-tracks-2026-08-03](spark-parallel-tracks-2026-08-03.md) |
| Gap audit | [multi-model-topology-audit-2026-08-05.md](multi-model-topology-audit-2026-08-05.md) |

This document is the single answer to **“what exactly has been made till now.”**
Updated through **2026-08-06** (programme M1–M6 landed after the Era B base cutover).

---

## 0. Done till now (executive ledger)

### Era B base cutover (locked 2026-08-05) — COMPLETE

| Area | Done |
|---|---|
| Spark B1 on H200 | `max_llm_residents=1`; aliases `genius` / `embed` / `rerank` on `:8900` |
| Genius OpenAI proxy | `:8910` → Spark genius engine (Hermes / BE / Factory) |
| Laptop tunnel | LocalForward `8900 / 8910 / 9010 / 8211 / 8209` (+ optional `8009`) |
| Core ↔ Spark | Embed/rerank via cutover env + compose override |
| Hermes ↔ genius | Corporate `:8801` → `:8910` with Bearer token (Windows path fixes) |
| OCR / ASR / ingest | H200 siblings via tunnel; product OCR ≠ Spark `/v1/ocr` |
| Fast-lane | **Collapsed** (`SHINRAI_FASTLANE_*` empty) → genius |
| Live proves | Bringup · cutover · ingest E2E · FE smoke · Hermes chat · Core→Hermes→genius |

### Programme milestones after Era B (2026-08-05 → 2026-08-06) — COMPLETE

| # | Milestone | Prove marker | Report |
|---|---|---|---|
| **M1** | Env hygiene — blank FastLane/Qwen; scrub/apply; no `llm-qwen9b` leak | hygiene **9/9** (was 8/8 + M6 row) | [m1-env-hygiene-report](m1-env-hygiene-report-2026-08-05.md) |
| **M2** | Factory CAD `:8420/:8421/:8422` on laptop product CPU | `LAPTOP_FACTORY_CAD_PROVE_OK` | [m2-factory-cad-report](m2-factory-cad-report-2026-08-05.md) |
| **M3** | Optional Qwen9B sidecar lifecycle + fail-soft | `LAPTOP_QWEN9B_FAILSOFT_OK` | [m3-qwen9b-sidecar-report](m3-qwen9b-sidecar-report-2026-08-06.md) |
| **M4** | Factory integration — sample IR→STEP; FastLane Path A kept | `LAPTOP_FACTORY_INTEGRATION_PROVE_OK` | [m4-factory-integration-report](m4-factory-integration-report-2026-08-06.md) |
| **M5** | Meetings — TranscriptIR blob, dual-read, GBrain `meeting_transcript`, omnisearch meetings, `committed_at` | `LAPTOP_MEETINGS_M5_PROVE_OK` | [m5-meetings-pipeline-report](m5-meetings-pipeline-report-2026-08-06.md) |
| **M6** | SIL cutover wiring — `SIL_SPARK_*` → `:8900`; strangler **opt-in**; no new recipes | `LAPTOP_SIL_M6_PROVE_OK` | [m6-sil-cutover-wiring-report](m6-sil-cutover-wiring-report-2026-08-06.md) |

### Explicitly not done (by law or still open)

| Item | Status |
|---|---|
| Spark co-resident Qwopus / `max_llm_residents>1` | **Forbidden** without new OAD |
| Genius mmproj / spark-vision | **Blocked** — needs Spark manifest/argv exception |
| Default `SIL_ORCHESTRATOR=1` | **Opt-in only** (Core up; strangler still off until explicit export) |
| Warm-live SIL under `SIL_ORCHESTRATOR=1` | Optional — Core+SIL live; flag not set this session |
| Product WS `llm-stack` teardown | After sustained green + operator go |
| Full meetings orchestrator / ADRs 0010–0020 kernel | Deferred (M5 was additive only) |
| Audit-track “M6 Conductor complexity” | Different track — not this programme |

---

## 1. Era A vs Era B (do not mix)

| | Era A — Product WS (historical) | Era B — Spark/H200 + laptop (binding) |
|---|---|---|
| LLM residency | Genius `:8003` + Qwopus `:8004` + Qwen `:8009` co-resident | **One** Spark LLM alias `genius` |
| Chat OpenAI surface | llama-server `:8003` | Authenticated product proxy **`:8910`** → Spark genius engine |
| Fast-lane | Live Qwopus; Conductor Worker on `:8004` | **Collapsed → genius** (`SHINRAI_FASTLANE_URL` unset) |
| Qwen vision | Required Factory/PixelRAG worker | **Optional H200 sidecar**; else Pipeline A / Unlimited-OCR fail-soft |
| Embed / rerank | `:8220` / `:8221` on WS GPU | Spark `:8900` aliases `embed` / `rerank` |
| Product GPU plane | `deploy/llm-stack` | **Retired** — no third GPU plane |
| OCR | Unlimited-OCR on WS | H200 Unlimited-OCR sibling (≠ Spark `/v1/ocr`, P5-C4) |
| SIL | Phase 4–6 package; not on Era B laptop env | Optional `:8700`; `SIL_SPARK_*` in cutover (M6); Core strangler opt-in |

Binding quotes:

- Topology: *“`max_llm_residents=1`. Co-resident 4B+12B is **superseded**. Fast-lane collapses to genius under cutover.”* ([inference-topology-server-local](inference-topology-server-local.md))
- Matrix: Fast-lane Qwopus → **Collapsed → genius**; Qwen9B → **H200 sidecar when warm** ([product-ws-to-spark-local-matrix](product-ws-to-spark-local-matrix.md))
- Arch Rev §7: **one LLM engine**; 4B fast lane removed from GPU; second co-resident LLM requires a new OAD

**Founder decision (2026-08-05):** wire and operate **Era B**, not Era A.

---

## 2. Target topology (Era B)

```text
LAPTOP (product / state)
  Core BE :3001
  Hermes corporate :8801  →  genius OpenAI proxy :8910
  GBrain :8210            →  Spark embed/rerank :8900
  Factory CAD :8420–8422  →  product CPU (M2/M4)
  SIL :8700 (optional)    →  Spark :8900 + product OCR; Core only if SIL_ORCHESTRATOR=1 (M6)
  FE (optional) :3137
  moat / catalog / vaults / local-first / meetings (M5)

H200 (stateless compute) — reached via SSH tunnel from laptop
  Spark gateway :8900          (aliases: genius, embed, rerank)
  Genius OpenAI proxy :8910    → loopback llama-server (usually :8082 gemma)
  Unlimited-OCR :9010
  Paddle :8829
  Ingest :8209
  ASR :8211
  Qwen :8009                   (optional sidecar — M3; not Spark-resident)
```

Tunnel LocalForwards: `8900 / 8910 / 9010 / 8211 / 8209` (+ `8009` only if Qwen sidecar is warm).

```mermaid
flowchart LR
  subgraph laptop [Laptop_product_plane]
    Core[Core_BE_3001]
    Hermes[Hermes_8801]
    GBrain[GBrain_8210]
    Factory[Factory_CAD_8420]
    SIL[SIL_8700_optional]
  end
  subgraph h200 [H200_compute]
    Proxy[Genius_proxy_8910]
    Spark[Spark_8900]
    OCR[Unlimited_OCR]
    ASR[ASR]
    QwenOpt[Qwen_sidecar_optional]
  end
  Core --> Hermes
  Hermes --> Proxy
  Core --> Proxy
  GBrain --> Spark
  Core --> OCR
  Core --> ASR
  Core --> Factory
  Core -.-> QwenOpt
  Core -.->|SIL_ORCHESTRATOR=1| SIL
  SIL --> Spark
  SIL --> OCR
  Factory --> Proxy
  Proxy --> Spark
```

---

## 3. Artifacts built (code / ops / docs)

### 3.1 H200 compute plane

| Artifact | Role |
|---|---|
| [`ops/h200-server-bringup.sh`](../../ops/h200-server-bringup.sh) | ONE bringup: Spark B1 + OCR + Paddle + ingest + ASR + genius proxy |
| [`ops/h200-server-teardown.sh`](../../ops/h200-server-teardown.sh) | Park GPU; `--all` stops CPU sidecars |
| [`ops/h200-server-port-audit.sh`](../../ops/h200-server-port-audit.sh) | Port health incl. `:8910` |
| [`ops/h200-spark-b1-bringup.sh`](../../ops/h200-spark-b1-bringup.sh) | Spark B1: `max_llm_residents=1`, token identity, enable genius/embed/rerank |
| [`ops/h200-genius-openai-proxy.py`](../../ops/h200-genius-openai-proxy.py) + `.sh` | Bearer OpenAI `/v1/*` → Spark genius engine (Phase 3 ABI untouched) |

### 3.2 Laptop cutover

| Artifact | Role |
|---|---|
| [`ops/h200-spark-laptop-tunnel.sh`](../../ops/h200-spark-laptop-tunnel.sh) | SSH LocalForward (incl. **8910**) |
| [`ops/h200-laptop-cutover-up.sh`](../../ops/h200-laptop-cutover-up.sh) | Tunnel + cutover env recipe / `--prove` |
| [`ops/h200-spark-product-cutover-env.sh`](../../ops/h200-spark-product-cutover-env.sh) | Env fragment: genius, Spark, OCR/ASR, Factory, **M1 hygiene empties**, **M6 `SIL_SPARK_*`** |
| [`ops/h200-laptop-cutover-prove.ts`](../../ops/h200-laptop-cutover-prove.ts) | Spark auth + Core binding/status |
| [`ops/h200-live-ingest-e2e-prove.ts`](../../ops/h200-live-ingest-e2e-prove.ts) | Core→ingest→GBrain→Spark |
| [`ops/h200-fe-cutover-smoke.ts`](../../ops/h200-fe-cutover-smoke.ts) | FE-facing Core API smoke (no Next required) |
| [`deploy/product/docker-compose.spark-cutover.yml`](../../deploy/product/docker-compose.spark-cutover.yml) | Opt-in retarget gbrain / core-be / factory (M1 blanks) |
| [`ops/ws-product-spark-cutover.sh`](../../ops/ws-product-spark-cutover.sh) | validate / `--up` / `--down` |

### 3.3 Programme M1–M6 ops (additive)

| Milestone | Key artifacts |
|---|---|
| M1 | `ops/tests/spark-cutover-env-hygiene.test.mjs` · cutover `--scrub`/`--apply` |
| M2 | `deploy/product/docker-compose.factory-cad.yml` · `ops/laptop-factory-cutover-up.sh` · `ops/laptop-factory-cutover-prove.ts` |
| M3 | `ops/laptop-qwen9b-sidecar.sh` · `ops/laptop-qwen9b-sidecar-prove.ts` |
| M4 | `ops/laptop-factory-integration-up.sh` · `ops/laptop-factory-integration-prove.ts` |
| M5 | `BE/src/lib/meetingTranscript.ts` · meetings dual-read · omnisearch `meetings[]` · `ops/laptop-meetings-m5-prove.ts` |
| M6 | cutover `SIL_SPARK_*` · `ops/ws-sil-ga-env.sh` (doc fix) · `ops/laptop-sil-m6-prove.ts` |

### 3.4 Product / Hermes wiring

| Artifact | Role |
|---|---|
| [`projects/shinrai/BE/src/lib/llm.ts`](../../projects/shinrai/BE/src/lib/llm.ts) | Genius from Spark/proxy; Bearer; fast-lane falls back to genius |
| [`projects/shinrai/BE/src/lib/silClient.ts`](../../projects/shinrai/BE/src/lib/silClient.ts) / [`silStrangler.ts`](../../projects/shinrai/BE/src/lib/silStrangler.ts) | Core→SIL seam; matrix incl. `agent.tool_loop_v1` → `sil` when flag on |
| [`ops/ws-runtime-resync.sh`](../../ops/ws-runtime-resync.sh) | Derive genius from Spark; skip fast-lane if unset |
| [`ops/laptop-hermes-cutover-up.sh`](../../ops/laptop-hermes-cutover-up.sh) | Windows Git Bash: mint corporate Hermes home + start `:8801` |
| [`projects/shinrai/agents/runtime/mk-home.sh`](../../projects/shinrai/agents/runtime/mk-home.sh) | Windows path normalize; write genius `api_key` into config; `.env` keys |
| [`projects/shinrai/agents/runtime/home-template/config.yaml`](../../projects/shinrai/agents/runtime/home-template/config.yaml) | `model.api_key: __GENIUS_API_KEY__` (required for `:8910` under Hermes #28660) |
| [`hermes_cli/runtime_provider.py`](../../projects/shinrai/agents/hermes/hermes_cli/runtime_provider.py) | SHINRAI vendor: `SHINRAI_GENIUS_API_KEY` / `SHINRAI_SPARK_TOKEN` on custom endpoints |
| [`ops/lib/ws-product-env.sh`](../../ops/lib/ws-product-env.sh) | Preserve Windows `USERPROFILE`/`LOCALAPPDATA` through clean launcher |

### 3.5 Design / contract docs (authored or updated for cutover)

- [product-ws-to-spark-local-matrix.md](product-ws-to-spark-local-matrix.md)
- [inference-topology-server-local.md](inference-topology-server-local.md)
- [cursor-wiring-brief.md](cursor-wiring-brief.md)
- [platform-integration-progress.md](platform-integration-progress.md)
- [spark-parallel-tracks-2026-08-03.md](spark-parallel-tracks-2026-08-03.md)
- [multi-model-topology-audit-2026-08-05.md](multi-model-topology-audit-2026-08-05.md)
- Programme reports: [m1](m1-env-hygiene-report-2026-08-05.md) · [m2](m2-factory-cad-report-2026-08-05.md) · [m3](m3-qwen9b-sidecar-report-2026-08-06.md) · [m4](m4-factory-integration-report-2026-08-06.md) · [m5](m5-meetings-pipeline-report-2026-08-06.md) · [m6](m6-sil-cutover-wiring-report-2026-08-06.md)
- `projects/spark/config/inference-topology.json` (B1 machine-readable)

### 3.6 Local-only state (never commit)

| Path | Contents |
|---|---|
| `%USERPROFILE%\.shinrai\spark-cutover.env` | Cutover env (token, Spark/genius/OCR/`SIL_SPARK_*`) |
| `%USERPROFILE%\.shinrai\sil.env` | Optional SIL GA desktop store fragment (`ws-sil-ga-env.sh`) |
| `projects/shinrai/BE/.env` | Local Core cutover + prove JWT/moat + runtime URL/key |
| `.shinrai-runtime/corporate/` | Hermes home (config, `.env`, skills) — gitignored |
| `%USERPROFILE%\.shinrai\runtime-key-corporate.txt` | Hermes `API_SERVER_KEY` (64 hex) |
| H200 `~/.shinrai/spark-dev-tokens.txt` | Lab Bearer token (never print/commit) |

---

## 4. Live proves (chronological)

| Prove | Marker | Date / note |
|---|---|---|
| H200 server bringup | `H200 SERVER BRINGUP OK` | Spark `:8900` · proxy `:8910`→`:8082` · OCR `:9010` · Paddle `:8829` · ASR `:8211` · ingest `:8209` |
| Genius chat via tunnel | `CUTOVER_OK` | `:8910` `/v1/chat/completions` |
| Spark embed via tunnel | HTTP 200 | Bearer required under token identity |
| Laptop cutover prove | `LAPTOP_CUTOVER_PROVE_OK` | Spark 401/200 · binding · status · Core/GBrain/ingest health |
| Live ingest E2E | `LIVE_INGEST_E2E_OK` | Core ingest 201 → GBrain dense hits |
| FE cutover smoke | `FE_CUTOVER_SMOKE_OK` | health / binding / status / chats / brain dense |
| Hermes corporate up (Windows) | `LAPTOP_HERMES_CUTOVER_UP_OK` | `:8801` health |
| Hermes → genius | `HERMES_DIRECT_CHAT_OK` | Reply `HERMES_GENIUS_OK` |
| Core → Hermes → genius | `CORE_HERMES_CHAT_OK` | Reply `CORE_HERMES_OK` |
| M1 env hygiene | `ops/tests/spark-cutover-env-hygiene.test.mjs` | **9/9** (2026-08-06 incl. M6 SIL row) |
| M2 Factory CAD | `LAPTOP_FACTORY_CAD_PROVE_OK` | `:8420/:8421/:8422` |
| M3 Qwen fail-soft | `LAPTOP_QWEN9B_FAILSOFT_OK` | `:8009` down OK |
| M4 Factory integration | `LAPTOP_FACTORY_INTEGRATION_PROVE_OK` | sample IR→STEP |
| M5 Meetings | `LAPTOP_MEETINGS_M5_PROVE_OK` | hermetic TranscriptIR + ASR doctrine |
| M6 SIL wiring | `LAPTOP_SIL_M6_PROVE_OK` | fragment + matrix + recipes; live SIL soft |

Evidence pointers: [platform-integration-progress](platform-integration-progress.md) · [evidence/](evidence/).

---

## 5. Bugs fixed during cutover (load-bearing)

1. **Genius proxy discovered embed engine** — llama.cpp lists `models[]` not OpenAI `data[]`; prefer gemma / higher ports; override `H200_GENIUS_ENGINE_URL=http://127.0.0.1:8082/v1`.
2. **Windows Hermes `Path.home()` crash** — `shinrai_reexec_clean_launcher` dropped `USERPROFILE`/`LOCALAPPDATA`; allowlist + Hermes defensive fallbacks.
3. **mk-home stdout contaminated API key** — `validate_home_path` printed normalized path to stdout; stdout reserved for key only; key reminted to clean 64-hex.
4. **Hermes → genius HTTP 401** — Hermes #28660 refuses `OPENAI_API_KEY` for non-openai.com hosts → sent `Bearer no-key-required`. Fix: write `model.api_key` from Spark token + honor `SHINRAI_GENIUS_API_KEY` / `SHINRAI_SPARK_TOKEN` in `runtime_provider.py`.
5. **CRLF on scripts copied to H200** — strip `\r` after SCP (`sed -i 's/\r$//'`).

---

## 6. Multi-LLM / vision posture (Era B — current)

| Role | Design mandate | Status as of 2026-08-06 |
|---|---|---|
| Genius (Hermes, chat, BE utility, Factory QA/designer) | `:8910` → Spark genius | **Wired & proven** |
| Fast-lane Qwopus | Collapsed; unset `SHINRAI_FASTLANE_*` | **Correctly unset** (M1 + M4 Path A) |
| Conductor | Software role; falls back to genius | Code present; uses genius when fast-lane unset |
| Embed / rerank | Spark `:8900` | Cutover env + ingest/FE proves when GBrain up |
| Unlimited-OCR / ASR / ingest | H200 siblings via tunnel | Bringup + tunnel proven; ASR kept for Meetings (M5) |
| Factory CAD | Laptop `:8420–8422` | **M2/M4 proven** (sample IR→STEP) |
| Qwen9B Factory VLM / PixelRAG | Optional sidecar `:8009` | **M3 lifecycle + fail-soft**; warm via tunnel when needed |
| Meetings | ASR `:8211` + genius minutes | **M5 additive** (TranscriptIR blob / omnisearch / writeback) |
| SIL | Optional `:8700` → Spark `:8900` | **M6 env wired**; strangler opt-in (not default on) |
| Genius mmproj / `spark-vision` | When projector wired | Declared in topology JSON; **Spark-blocked** until founder exception |

**Not wiring (by law):** co-resident Qwopus or second Spark LLM without a new OAD; Product WS `llm-stack` as a third plane; Spark `/v1/ocr` as product OCR; SIL generate via Genius OpenAI `:8910` (wrong protocol).

---

## 7. Local-first / desktop (parallel — not the same as Era B GPU cutover)

Large local-first programme landed hermetically (chats, runs, SessionDB suppress/ephemeral, approvals, vaults, files, mirrors, meetings, Electron shell gates). See [inference-topology-server-local](inference-topology-server-local.md) status table and [platform-integration-progress](platform-integration-progress.md).

SIL Phases 4–6 (package + desktop RunStore + tool-loop matrix) were already signed before Era B; M6 only closed the **laptop cutover env/prove** gap.

Still deferred for live workstation: OAuth-connected Gmail/Graph sync prove; tearing down Product WS `llm-stack` after sustained green; warm-live `SIL_ORCHESTRATOR=1` (Core+SIL are up; flag still opt-in).

---

## 8. Remaining work (after M1–M6)

Programme M1–M6 are **done**. Post-M6 consistency audit (2026-08-06):
**[Repository matches architecture. Remaining work requires founder decisions.](post-m6-repository-consistency-audit-2026-08-06.md)** — **STOP**; no invent-work.

| # | Remaining | Notes |
|---|---|---|
| 1 | ~~Re-audit laptop + H200 ports *now*~~ | **Done** — [port re-audit](post-stop-sustainment-port-reaudit-2026-08-06.md) |
| 2 | ~~Optional warm-live SIL↔Spark~~ | **Done 2026-08-06** — [warm-live SIL](post-stop-sustainment-warm-live-sil-2026-08-06.md): Spark/OCR/tunnel up; SIL `chat.simple` completed; genius `GENIUS_TUNNEL_OK`. **`SIL_ORCHESTRATOR=1` still opt-in** |
| 3 | Tear down Product WS `llm-stack` | After sustained green — **founder go**; base compose Era A defaults stay until then |
| 4 | Do **not** open a new OAD for Era A co-residency | Unless founder explicitly reopens B1 |
| 5 | mmproj / spark-vision | Requires narrow Spark exception (out of programme) |
| 6 | Audit Conductor-complexity polish | Optional UX/logging only — separate from programme M6 |
| 7 | ~~Core/Hermes/GBrain live cutover prove~~ | **Done 2026-08-06** — [core cutover prove](post-stop-sustainment-core-cutover-prove-2026-08-06.md): `:3001`/`:8801`/`:8210` up; **`LAPTOP_CUTOVER_PROVE_OK`**. Strangler still opt-in |
| 8 | ~~Ingest E2E + FE cutover smoke~~ | **Done 2026-08-06** — [ingest+FE smoke](post-stop-sustainment-ingest-fe-smoke-2026-08-06.md): **`LIVE_INGEST_E2E_OK`** · **`FE_CUTOVER_SMOKE_OK`** |
| 9 | ~~Hermes chat + Factory re-prove~~ | **Done 2026-08-06** — [hermes+factory](post-stop-sustainment-hermes-factory-2026-08-06.md): **`HERMES_DIRECT_CHAT_OK`** · **`CORE_HERMES_CHAT_OK`** · **`LAPTOP_FACTORY_CAD_PROVE_OK`** · **`LAPTOP_FACTORY_INTEGRATION_PROVE_OK`** |
| 10 | ~~Full consistency audit (Era B complete)~~ | **Done 2026-08-06** — [completion audit](era-b-complete-consistency-audit-2026-08-06.md): **Era B COMPLETE**; multi-LLM scripts hard-stopped; next = [SIL-X blueprint](sil-expansion-programme-blueprint-2026-08-06.md) |
| 11 | ~~SIL-X.0 warm-live strangler~~ | **Done 2026-08-06** — [SIL-X.0](sil-x0-warm-live-2026-08-06.md): **`SIL_X0_WARM_LIVE_OK`** · Core `owner=sil flag=true` · cutover fragment still opt-in |
| 12 | SIL-X.1 Workspace Agent Runtime (requested) | **STOP** — [OAD gate](sil-x1-stop-oad-gate-2026-08-06.md): exceeds blueprint SIL-X.1; needs Founder Path A/B/C |

Full historical gap analysis: [multi-model-topology-audit-2026-08-05.md](multi-model-topology-audit-2026-08-05.md) (§§1–12).
Post-M6 STOP audit: [post-m6-repository-consistency-audit-2026-08-06.md](post-m6-repository-consistency-audit-2026-08-06.md).
Era B completion audit: [era-b-complete-consistency-audit-2026-08-06.md](era-b-complete-consistency-audit-2026-08-06.md).
SIL-X blueprint: [sil-expansion-programme-blueprint-2026-08-06.md](sil-expansion-programme-blueprint-2026-08-06.md).
SIL-X.0 warm-live: [sil-x0-warm-live-2026-08-06.md](sil-x0-warm-live-2026-08-06.md).
Port re-audit: [post-stop-sustainment-port-reaudit-2026-08-06.md](post-stop-sustainment-port-reaudit-2026-08-06.md).
Warm-live SIL: [post-stop-sustainment-warm-live-sil-2026-08-06.md](post-stop-sustainment-warm-live-sil-2026-08-06.md).
Core cutover prove: [post-stop-sustainment-core-cutover-prove-2026-08-06.md](post-stop-sustainment-core-cutover-prove-2026-08-06.md).
Ingest+FE smoke: [post-stop-sustainment-ingest-fe-smoke-2026-08-06.md](post-stop-sustainment-ingest-fe-smoke-2026-08-06.md).
Hermes+Factory: [post-stop-sustainment-hermes-factory-2026-08-06.md](post-stop-sustainment-hermes-factory-2026-08-06.md).

---

## 9. Resume commands

```bash
# H200
bash ops/h200-server-bringup.sh

# Laptop (Git Bash)
bash ops/h200-laptop-cutover-up.sh
bash ops/laptop-hermes-cutover-up.sh
# Start Core :3001 with projects/shinrai/BE/.env (cutover + SHINRAI_AGENT_RUNTIME_URL/KEY_CORPORATE)
# Start GBrain :8210 with Spark embed/rerank env

npx tsx ops/h200-laptop-cutover-prove.ts
npx tsx ops/h200-live-ingest-e2e-prove.ts
npx tsx ops/h200-fe-cutover-smoke.ts

# Programme proves (M2–M6)
bash ops/laptop-factory-cutover-up.sh --up
npx tsx ops/laptop-factory-cutover-prove.ts
npx tsx ops/laptop-factory-integration-prove.ts
npx tsx ops/laptop-meetings-m5-prove.ts
npx tsx ops/laptop-sil-m6-prove.ts
```

Park GPU when idle:

```bash
bash ops/h200-server-teardown.sh          # Spark + OCR
bash ops/h200-server-teardown.sh --all    # + CPU sidecars
```

---

## 10. Read-next (authority order for implementers)

1. [product-ws-to-spark-local-matrix.md](product-ws-to-spark-local-matrix.md)
2. [inference-topology-server-local.md](inference-topology-server-local.md)
3. [cursor-wiring-brief.md](cursor-wiring-brief.md)
4. **This file** (combined done-state — §0 ledger first)
5. [multi-model-topology-audit-2026-08-05.md](multi-model-topology-audit-2026-08-05.md) (gap audit; programme M1–M6 supersede “remaining wiring” rows)
6. [platform-integration-progress.md](platform-integration-progress.md) (dated prove log)
7. `projects/spark/config/inference-topology.json`

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
