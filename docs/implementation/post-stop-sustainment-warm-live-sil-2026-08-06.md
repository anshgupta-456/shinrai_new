---
title: Post-STOP sustainment — warm-live cutover + SIL
description: >-
  Brought H200 Spark/OCR up, laptop tunnel green, SIL chat.simple warm-live,
  genius proxy chat OK. SIL_ORCHESTRATOR left opt-in (Core down).
date: 2026-08-06
status: sustainment
---

# Post-STOP sustainment — warm-live cutover + SIL (2026-08-06)

| Field | Value |
|---|---|
| Trigger | Operator **start** (2nd) after port re-audit |
| Scope | Era B remaining #2 — warm-live SIL / cutover plane |
| Invent-work | **None** (no OAD, no mmproj, no llm-stack delete, no default `SIL_ORCHESTRATOR=1`) |

## 1. What was started

| Action | Host | Result |
|---|---|---|
| `ops/h200-spark-b1-bringup.sh` | H200 | **`B1 BRINGUP OK`** (embed/rerank/genius) |
| `ops/h200-unlimited-ocr-bringup.sh` | H200 | OCR `:9010` `model_loaded=true` |
| `ops/h200-laptop-cutover-up.sh` | Laptop | Tunnel Spark/genius/ASR/ingest **OK**; OCR warn cleared after OCR bringup |
| `python -m sil.main` (desktop mode) | H200 `:8700` | Health OK · `spark_configured=true` |
| SSH `-L 8700` | Laptop | SIL health **200** |

## 2. Port snapshot (after bringup)

| Port | Role | Laptop (via tunnel unless noted) |
|---|---|---|
| 8900 | Spark | **UP** (Bearer ready) |
| 8910 | Genius OpenAI proxy | **UP** |
| 9010 | Unlimited-OCR | **UP** |
| 8211 | ASR | **UP** |
| 8209 | Ingest | **UP** |
| 8700 | SIL | **UP** (tunneled) |
| 8420–8422 | Factory CAD | **UP** (laptop local) |
| 3001 | Core BE | **DOWN** (not started this slice) |
| 8801 | Hermes | **DOWN** |
| 8210 | GBrain | **DOWN** |

## 3. Warm-live proves

| Prove | Result |
|---|---|
| Genius proxy chat | **`content=GENIUS_TUNNEL_OK`** (`max_tokens=256`) |
| SIL `POST /intel/v1/runs` | **`chat.simple` completed** — assemble/generate/respond green (`run_id=cc3d229b-…`) |
| Earlier ambiguous prompt | Classified `agent.tool_loop_v1` (also completed) — intent routing OK |
| `laptop-sil-m6-prove.ts` | **`LAPTOP_SIL_M6_PROVE_OK`** — live sil/ocr **200**; spark health **401** without Bearer (expected) |
| `laptop-factory-cutover-prove.ts` | **`LAPTOP_FACTORY_CAD_PROVE_OK`** |

## 4. Explicitly NOT done (still correct)

| Item | Why |
|---|---|
| `SIL_ORCHESTRATOR=1` in Core | Core `:3001` down; strangler stays **opt-in** until operator starts Core + sets flag |
| Full `h200-laptop-cutover-prove.ts` | Requires Core JWT path |
| Hermes `:8801` / GBrain `:8210` | Separate terminals; not required for SIL↔Spark warm-live |
| llm-stack teardown / mmproj / OAD | Founder-gated |

## 5. Operator next (optional)

```bash
# Laptop — Core + GBrain with cutover env, then:
# export SIL_ORCHESTRATOR=1 SIL_BASE_URL=http://127.0.0.1:8700 SIL_INTEL_TOKEN=shinrai-h200-sil-lab
# npx tsx ops/h200-laptop-cutover-prove.ts

# Park when idle (H200):
# bash ops/h200-server-teardown.sh --all
# pkill -f 'python -m sil.main'
```

## Verdict

Warm-live **SIL ↔ Spark** and **genius tunnel** are proven this session. Architecture preserved; default strangler remains off.
