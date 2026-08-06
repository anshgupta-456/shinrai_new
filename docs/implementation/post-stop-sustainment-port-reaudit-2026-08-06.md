---
title: Post-STOP sustainment — live port re-audit
description: >-
  First remaining item after post-M6 STOP: re-audit laptop ports *now*.
  No invent-work; no founder-blocked flips.
date: 2026-08-06
status: sustainment
---

# Post-STOP sustainment — live port re-audit (2026-08-06)

| Field | Value |
|---|---|
| Trigger | Operator **start** after [post-m6 STOP](post-m6-repository-consistency-audit-2026-08-06.md) |
| Scope | Era B remaining #1 — re-audit ports *now* |
| Invent-work | **None** |
| Founder flips | **Not performed** (`SIL_ORCHESTRATOR`, llm-stack teardown, mmproj, OAD) |

## 1. Port snapshot (laptop loopback)

| Port | Role | State |
|---|---|---|
| 8420 | Factory API | **UP** |
| 8421 | Factory render | **UP** |
| 8422 | Factory compile | **UP** |
| 8900 | Spark gateway | DOWN |
| 8910 | Genius OpenAI proxy | DOWN |
| 9010 | Unlimited-OCR | DOWN |
| 8211 | ASR | DOWN |
| 8209 | Ingest | DOWN |
| 8700 | SIL sidecar | DOWN |
| 3001 | Core BE | DOWN |
| 8801 | Hermes corporate | DOWN |
| 8210 | GBrain | DOWN |
| 8009 | Qwen optional | DOWN |

**Read:** Laptop product CAD plane is warm. H200 tunnel / Core / Hermes / SIL compute plane are cold this session.

## 2. Proves run

| Gate | Result |
|---|---|
| `npx tsx ops/laptop-factory-cutover-prove.ts` | **`LAPTOP_FACTORY_CAD_PROVE_OK`** (`/samples` count=14) |
| `npx tsx ops/laptop-sil-m6-prove.ts` | **`LAPTOP_SIL_M6_PROVE_OK`** (hermetic); live SIL/Spark/OCR **DEGRADED** |
| `node --test ops/tests/spark-cutover-env-hygiene.test.mjs` | **9/9** |

## 3. Warm-live SIL (remaining #2) — blocked on environment

Cannot enable or prove `SIL_ORCHESTRATOR=1` until:

```text
:8900 Spark UP  AND  :8700 SIL UP  (and typically tunnel from H200)
```

**Intentionally left off.** Matches M6 / STOP doctrine.

## 4. Operator resume (to complete live sustainment)

```bash
# H200
bash ops/h200-server-bringup.sh
bash ops/h200-genius-openai-proxy.sh --background

# Laptop
bash ops/h200-laptop-cutover-up.sh
bash ops/laptop-hermes-cutover-up.sh
# start Core :3001 + GBrain :8210 with cutover env

npx tsx ops/h200-laptop-cutover-prove.ts
# Optional SIL lab (only when :8700 warm):
#   bash ops/ws-sil-ga-env.sh --apply
#   export SIL_ORCHESTRATOR=1 SIL_BASE_URL=http://127.0.0.1:8700 …
```

## 5. Still founder-gated (do not start without decision)

| Item | Status |
|---|---|
| Default `SIL_ORCHESTRATOR=1` | Opt-in only |
| Delete `deploy/llm-stack` | Deferred |
| mmproj / Spark vision | Spark exception required |
| New OAD for co-resident Qwopus | Forbidden |

## STOP (this slice)

Sustainment #1 (port re-audit) **done**. Live H200/Core/SIL plane cold — no further implementation without bringup or founder go.
