---
title: Spark GPU Runtime — Hardening Validation (B2–B8)
description: >-
  Phase 0 implementation matrix and short-form validation authority for Spark
  compute-plane hardening. Distinguishes IMPLEMENTED / PARTIAL / ENGINE-LIMITED / FUTURE.
date: 2026-08-08
status: GO — hardening complete
authority: >-
  spark-gpu-runtime-audit.md · spark-b2-residency-observability.md ·
  Laptop↔H200 topology correction · Product WS forbidden
---

# Spark GPU Runtime — Hardening Validation (B2–B8)

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Topology:** Laptop client/control → SSH tunnel → H200 Spark/SIL/Genius  
> **Product WS / Plugin Runtime / Marketplace:** out of scope  
> **Verdict:** **GO** (2026-08-08) — STOP; no next product milestone

Companion docs: `spark-gpu-runtime-b2-model-residency.md` … `b8-observability.md`.

---

## Phase 0 — Implementation matrix

| Area | Status | Notes |
|------|--------|-------|
| B2 request-path residency (`ensure_ready`) | **IMPLEMENTED** | Bound aliases only; fail-closed unknown |
| B2 `/v1/status` + `/metrics` render | **IMPLEMENTED** | GPU fields `ledger_only` honest nulls |
| Alias resolve / no silent remap | **IMPLEMENTED** | |
| `autoload_aliases` | **WAS INACTIVE → wired** | Boot promote for **bound** aliases only |
| Alias allowlist | **EFFECTIVE = bound aliases** | No invent-on-request |
| Residency state machine (9 states) | **IMPLEMENTED** | Not GPU-OS COLD/ACTIVE labels |
| Warm/cold policy (PINNED/WARM/COLD) | **IMPLEMENTED** | Policy + eviction loop |
| InflightTracker → eviction | **WAS GAP → FIXED** | Scheduler enter/leave |
| Watermarks 75/85/93/97 | **FUTURE / DESIGNED ONLY** | Not implemented; do not claim |
| KV ledger reserve/release | **IMPLEMENTED** | Admission + stream finally |
| Paged KV / page reclaim | **ENGINE-LIMITED** | llama-server owns pages |
| Queue + admission | **IMPLEMENTED** | Not continuous batching |
| Continuous batching (Spark) | **ENGINE-LIMITED** | llama `-np` only |
| Cancel → engine IPC | **IMPLEMENTED** | |
| HTTP disconnect → CancelToken | **WAS MISSING → FIXED** | `CLIENT_GONE` |
| Engine crash detect/restart | **IMPLEMENTED** | Supervisor bounded restart |
| Reload residents after crash | **WAS MANUAL → FIXED** | Flag `reload_on_engine_recover` |
| GPU NVML util/temp in control plane | **ENGINE-LIMITED** | Keep `ledger_only` nulls |
| Auto-resume interrupted inference | **NOT IMPLEMENTED** | WR sticky law; by design |

---

## Topology law

| Service | PROCESS LOCATION | ACCESS LOCATION |
|---------|------------------|-----------------|
| Spark | H200 `:8900` | Laptop tunnel `127.0.0.1:8900` |
| Genius | H200 `:8910`/`:8082` | Laptop tunnels |
| SIL | H200 `:8700` | Laptop tunnel |
| Hermes / OCR / GBrain / ASR / ingest | H200 | Laptop tunnels |

Laptop must not run duplicate AI processes.

---

## Final GO evidence (2026-08-08)

| Gate | Result |
|------|--------|
| Spark `tests/unit` + `tests/integration` | **966 passed**, 2 deselected |
| Deselected note | `test_no_signature_is_committed` fails on local `.minisig` files present under shipped manifests (pre-existing workspace state, not introduced by B2–B8); plus pytest marker deselect |
| Focused `test_b3_b7_hardening.py` | **8 passed** |
| Integration empty-registry / exit-gate | Assert B2 **404** unknown-alias honesty |
| BE `npm run test:workspace` `SHINRAI_WORKSPACE_RUNTIME=0` | **pass** (exit 0) |
| BE `npm run test:workspace` `SHINRAI_WORKSPACE_RUNTIME=1` | **pass** (exit 0; unit aggregate **180 pass / 0 fail** + smokes OK) |
| Architecture fence | No WR imports of Spark internals |
| Topology (laptop AI ports) | No listeners on `8900,8910,8082,8700,8801,9010,8210,8211,8209` at validate time (no local AI process owners) |

### Rollback

1. `SPARK_MODELS__RELOAD_ON_ENGINE_RECOVER=0`
2. Redeploy prior Spark binary / revert commit
3. Manual: `ops/h200-spark-reenable-aliases.sh`

---

## Explicit non-goals (stop conditions)

- WR / SIL redesign
- Second scheduler or inference engine
- Fake watermark ladder or Spark continuous batcher
- Plugin Runtime / Marketplace / Product WS
