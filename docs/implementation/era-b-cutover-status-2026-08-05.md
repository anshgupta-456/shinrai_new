---
title: Era B cutover — combined status (what has been done)
description: >-
  Single combined record of the Spark/H200 + laptop product cutover (Era B):
  design law, artifacts built, live proves, bugs fixed, multi-LLM posture, and
  remaining work. Founder locked Era B 2026-08-05.
date: 2026-08-05
last_updated: 2026-08-05
status: living
---

# Era B cutover — combined status (what has been done)

| Field | Value |
|---|---|
| Design locked | **Era B** — Spark/H200 B1 (`max_llm_residents=1`) |
| Not this path | Era A Product-WS co-resident genius+Qwopus+Qwen on one GPU box |
| Authority | [inference-topology-server-local](inference-topology-server-local.md) · [product-ws-to-spark-local-matrix](product-ws-to-spark-local-matrix.md) · [cursor-wiring-brief](cursor-wiring-brief.md) · Arch Rev §7 · `projects/spark/config/inference-topology.json` |
| Progress ledger | [platform-integration-progress](platform-integration-progress.md) |
| Parallel tracks | [spark-parallel-tracks-2026-08-03](spark-parallel-tracks-2026-08-03.md) |

This document **combines** design law + build inventory + live prove results through
2026-08-05 so one file answers “what exactly has been made till now.”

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
  FE (optional) :3137
  moat / catalog / vaults / local-first wedges

H200 (stateless compute) — reached via SSH tunnel from laptop
  Spark gateway :8900          (aliases: genius, embed, rerank)
  Genius OpenAI proxy :8910    → loopback llama-server (usually :8082 gemma)
  Unlimited-OCR :9010
  Paddle :8829
  Ingest :8209
  ASR :8211
  Qwen :8009                   (optional sidecar — not Spark-resident)
```

Tunnel LocalForwards: `8900 / 8910 / 9010 / 8211 / 8209` (+ `8009` only if Qwen sidecar is warm).

```mermaid
flowchart LR
  subgraph laptop [Laptop_product_plane]
    Core[Core_BE_3001]
    Hermes[Hermes_8801]
    GBrain[GBrain_8210]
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
  Core -.-> QwenOpt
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
| [`ops/h200-spark-product-cutover-env.sh`](../../ops/h200-spark-product-cutover-env.sh) | Env fragment: genius, Spark retrieval, OCR/ASR, Factory→genius; fast-lane collapsed |
| [`ops/h200-laptop-cutover-prove.ts`](../../ops/h200-laptop-cutover-prove.ts) | Spark auth + Core binding/status |
| [`ops/h200-live-ingest-e2e-prove.ts`](../../ops/h200-live-ingest-e2e-prove.ts) | Core→ingest→GBrain→Spark |
| [`ops/h200-fe-cutover-smoke.ts`](../../ops/h200-fe-cutover-smoke.ts) | FE-facing Core API smoke (no Next required) |
| [`deploy/product/docker-compose.spark-cutover.yml`](../../deploy/product/docker-compose.spark-cutover.yml) | Opt-in retarget gbrain / core-be / factory |
| [`ops/ws-product-spark-cutover.sh`](../../ops/ws-product-spark-cutover.sh) | validate / `--up` / `--down` |

### 3.3 Product / Hermes wiring

| Artifact | Role |
|---|---|
| [`projects/shinrai/BE/src/lib/llm.ts`](../../projects/shinrai/BE/src/lib/llm.ts) | Genius from Spark/proxy; Bearer; fast-lane falls back to genius |
| [`ops/ws-runtime-resync.sh`](../../ops/ws-runtime-resync.sh) | Derive genius from Spark; skip fast-lane if unset |
| [`ops/laptop-hermes-cutover-up.sh`](../../ops/laptop-hermes-cutover-up.sh) | Windows Git Bash: mint corporate Hermes home + start `:8801` |
| [`projects/shinrai/agents/runtime/mk-home.sh`](../../projects/shinrai/agents/runtime/mk-home.sh) | Windows path normalize; write genius `api_key` into config; `.env` keys |
| [`projects/shinrai/agents/runtime/home-template/config.yaml`](../../projects/shinrai/agents/runtime/home-template/config.yaml) | `model.api_key: __GENIUS_API_KEY__` (required for `:8910` under Hermes #28660) |
| [`hermes_cli/runtime_provider.py`](../../projects/shinrai/agents/hermes/hermes_cli/runtime_provider.py) | SHINRAI vendor: `SHINRAI_GENIUS_API_KEY` / `SHINRAI_SPARK_TOKEN` on custom endpoints |
| [`ops/lib/ws-product-env.sh`](../../ops/lib/ws-product-env.sh) | Preserve Windows `USERPROFILE`/`LOCALAPPDATA` through clean launcher |

### 3.4 Design / contract docs (authored or updated for cutover)

- [product-ws-to-spark-local-matrix.md](product-ws-to-spark-local-matrix.md)
- [inference-topology-server-local.md](inference-topology-server-local.md)
- [cursor-wiring-brief.md](cursor-wiring-brief.md)
- [platform-integration-progress.md](platform-integration-progress.md)
- [spark-parallel-tracks-2026-08-03.md](spark-parallel-tracks-2026-08-03.md)
- `projects/spark/config/inference-topology.json` (B1 machine-readable)

### 3.5 Local-only state (never commit)

| Path | Contents |
|---|---|
| `%USERPROFILE%\.shinrai\spark-cutover.env` | Cutover env (token, Spark/genius/OCR URLs) |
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

| Role | Design mandate | Status as of 2026-08-05 |
|---|---|---|
| Genius (Hermes, chat, BE utility, Factory QA/designer) | `:8910` → Spark genius | **Wired & proven** |
| Fast-lane Qwopus | Collapsed; unset `SHINRAI_FASTLANE_*` | **Correctly unset** |
| Conductor | Software role; falls back to genius | Code present; uses genius when fast-lane unset |
| Embed / rerank | Spark `:8900` | Cutover env + ingest/FE proves when GBrain up |
| Unlimited-OCR / ASR / ingest | H200 siblings via tunnel | Bringup + tunnel proven |
| Qwen9B Factory VLM / PixelRAG | Optional sidecar `:8009` | **Not warm** — env commented; fail-soft |
| Genius mmproj / `spark-vision` | When projector wired | Declared in topology JSON; careful wire still noted |

**Not wiring (by law):** co-resident Qwopus or second Spark LLM without a new OAD; Product WS `llm-stack` as a third plane; Spark `/v1/ocr` as product OCR.

---

## 7. Local-first / desktop (parallel — not the same as Era B GPU cutover)

Large local-first programme landed hermetically (chats, runs, SessionDB suppress/ephemeral, approvals, vaults, files, mirrors, meetings, Electron shell gates). See [inference-topology-server-local](inference-topology-server-local.md) status table and [platform-integration-progress](platform-integration-progress.md).

Still deferred for live workstation: OAuth-connected Gmail/Graph sync prove; tearing down Product WS `llm-stack` after sustained green.

---

## 8. Remaining Era B work (next)

Full gap analysis + milestone plan: [multi-model-topology-audit-2026-08-05.md](multi-model-topology-audit-2026-08-05.md) (§§1–12).

**M1 Environment Hygiene (2026-08-05):** [m1-env-hygiene-report-2026-08-05.md](m1-env-hygiene-report-2026-08-05.md) — cutover blanks FastLane/Qwen; `--scrub`/`--apply`; compose override clears `llm-qwen9b` leak. Awaiting review before M2.

1. Re-audit laptop + H200 that all Era B ports are healthy *now* (tunnel/Core/GBrain may drift).
2. ~~Ensure full cutover env is applied… keep fast-lane unset~~ → **M1 done** (keep applying fragment on each session).
3. Optional Qwen sidecar only if GGUF exists on H200 — outside Spark residency; tunnel `:8009`; set `FACTORY_QWEN9B_*` / `SHINRAI_QWEN9B_DOC_URL` + `SHINRAI_CUTOVER_ENABLE_QWEN=1` (**M3**).
4. Bring Factory CAD `:8420–8422` on the laptop product plane (not H200-tunneled) (**M2**).
5. Tear down Product WS `llm-stack` only after sustained green proves.
6. Do **not** start a new OAD to restore Era A co-residency unless the founder explicitly reopens B1.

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
4. This file (combined done-state)
5. [multi-model-topology-audit-2026-08-05.md](multi-model-topology-audit-2026-08-05.md) (read-only multi-model gap audit)
6. [platform-integration-progress.md](platform-integration-progress.md) (dated prove log)
7. `projects/spark/config/inference-topology.json`

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
