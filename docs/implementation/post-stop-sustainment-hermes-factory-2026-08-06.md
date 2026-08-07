---
title: Post-STOP sustainment — Hermes chat + Factory re-prove
description: >-
  Fifth start: HERMES_DIRECT_CHAT_OK, CORE_HERMES_CHAT_OK, Factory CAD + M4
  integration OK. Sample-job prove timeout bumped to 120s.
date: 2026-08-06
status: sustainment
---

# Post-STOP sustainment — Hermes chat + Factory (2026-08-06)

| Field | Value |
|---|---|
| Trigger | Operator **start** (5th) after ingest/FE smoke |
| Scope | Chat path + Factory CAD sustained green |
| Invent-work | Minor — M4 prove POST job timeout 12s→120s (false FAIL under load) |

## 1. Stack preflight

All cutover ports **UP** (`8900–8910`, `9010`, `8211`, `8209`, `8700`, `8420`, `3001`, `8801`, `8210`).

## 2. Proves

| Prove | Result |
|---|---|
| Hermes → genius `:8910` | **`HERMES_DIRECT_CHAT_OK`** (`HERMES_GENIUS_OK`) |
| Core → Hermes → genius | **`CORE_HERMES_CHAT_OK`** (SSE turn `200`, `CORE_HERMES_OK`) |
| Factory CAD M2 | **`LAPTOP_FACTORY_CAD_PROVE_OK`** |
| Factory integration M4 | **`LAPTOP_FACTORY_INTEGRATION_PROVE_OK`** — sample `ja_plate_t10` → `ready` / `quote_ready`, STEP + preview |

## 3. Fix landed this slice

`ops/laptop-factory-integration-prove.ts` — sample `POST /samples/.../job` can block until emit/compile; default 12s abort caused `status=0` false FAIL. Job create now uses **120s** timeout. Required probes green on retry.

Optional DEGRADED rows for genius/spark without Bearer are expected (prove hits unauthenticated `/models`/`/health`); Bearer paths remain live.

## 4. Explicitly NOT done

| Item | Why |
|---|---|
| `SIL_ORCHESTRATOR=1` | Opt-in |
| llm-stack teardown / mmproj / OAD | Founder-gated |

## Verdict

Chat spine and Factory CAD path are **sustained green** on the Era B cutover plane. Remaining work is founder decisions only.
