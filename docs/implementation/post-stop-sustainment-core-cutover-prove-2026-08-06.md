---
title: Post-STOP sustainment — Core + Hermes + GBrain cutover prove
description: >-
  Third start: brought GBrain :8210, Hermes :8801, Core :3001 with cutover env;
  LAPTOP_CUTOVER_PROVE_OK. SIL_ORCHESTRATOR left opt-in.
date: 2026-08-06
status: sustainment
---

# Post-STOP sustainment — Core / Hermes / GBrain cutover prove (2026-08-06)

| Field | Value |
|---|---|
| Trigger | Operator **start** (3rd) after warm-live SIL |
| Scope | Era B remaining #7 — live Core↔Spark cutover prove |
| Invent-work | **None** (no OAD, no mmproj, no llm-stack delete, no default `SIL_ORCHESTRATOR=1`) |

## 1. What was started

| Action | Host | Result |
|---|---|---|
| Tunnel / H200 plane | Laptop | Already warm — Spark `:8900` Bearer **200**, genius `:8910` **200** |
| GBrain `uvicorn` Spark backends | Laptop `:8210` | **`LAPTOP_GBRAIN_UP_OK`** |
| `ops/laptop-hermes-cutover-up.sh` | Laptop `:8801` | **`LAPTOP_HERMES_CUTOVER_UP_OK`** (genius `:8910`) |
| Core BE + cutover env + Hermes key | Laptop `:3001` | **`LAPTOP_CORE_UP_OK`** |
| `ops/h200-laptop-cutover-prove.ts` | Laptop | **`LAPTOP_CUTOVER_PROVE_OK`** |

## 2. Port snapshot (after bringup)

| Port | Role | Status |
|---|---|---|
| 8900 | Spark | **UP** |
| 8910 | Genius OpenAI proxy | **UP** |
| 9010 | Unlimited-OCR | **UP** |
| 8211 | ASR | **UP** |
| 8209 | Ingest | **UP** |
| 8700 | SIL | **UP** (tunneled; strangler **off**) |
| 8420 | Factory CAD | **UP** |
| 3001 | Core BE | **UP** |
| 8801 | Hermes corporate | **UP** |
| 8210 | GBrain | **UP** |

## 3. Prove detail

```
spark no-auth http=401
spark bearer  http=200
ingest / gbrain / core http=200
GET /agent/spark/binding → ok, token_present=true, no token leak
GET /agent/spark/status → configured=true, reachable=true, live=true
LAPTOP_CUTOVER_PROVE_OK
```

JWT for prove matched BE `.env` (`<redacted: rotate and supply via environment>`).
Hermes runtime key wired via process env (`SHINRAI_AGENT_RUNTIME_*_CORPORATE`); not committed.

## 4. Explicitly NOT done (still correct)

| Item | Why |
|---|---|
| `SIL_ORCHESTRATOR=1` | Strangler stays **opt-in**; Core can route Hermes without SIL |
| Tear down `deploy/llm-stack` / flip base compose | Founder go |
| mmproj / spark-vision / new OAD | Founder / Spark exception |
| Full ingest E2E / FE smoke this slice | Optional next; cutover binding prove was the gate |

## 5. Operator next (optional)

```bash
# Opt-in SIL strangler (founder/operator explicit):
# export SIL_ORCHESTRATOR=1 SIL_BASE_URL=http://127.0.0.1:8700 SIL_INTEL_TOKEN=shinrai-h200-sil-lab
# restart Core, then re-prove chat path

npx tsx ops/h200-live-ingest-e2e-prove.ts
npx tsx ops/h200-fe-cutover-smoke.ts

# Park when idle (H200):
# bash ops/h200-server-teardown.sh --all
```

## Verdict

Product plane **Core + Hermes + GBrain** are live on the laptop cutover path with H200 Spark/genius. Binding prove green. Architecture preserved; default SIL strangler remains off.
