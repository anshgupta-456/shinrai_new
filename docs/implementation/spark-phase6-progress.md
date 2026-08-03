---
title: Phase 6 progress — Desktop Stages 0–12
description: Progress ledger for Phase 6 desktop product programme.
date: 2026-08-03
last_updated: 2026-08-03
---

# Phase 6 progress — Desktop Stages 0–12

| Field | Value |
|---|---|
| Date | 2026-08-03 |
| Status | **Stage 3 COMPLETE (win32 laptop)** — cold start + kill recovery gate **17/17** |
| Authority | [desktop-runtime §29](../architecture/desktop-runtime.md) |
| Brief | [spark-phase6-agent-brief](spark-phase6-agent-brief.md) |
| Stage 0 | [desktop-stage0-spike](../architecture/desktop-stage0-spike.md) ✅ |
| Stage 1 | [spark-phase6-stage1-brief](spark-phase6-stage1-brief.md) ✅ |
| Stage 2 | [spark-phase6-stage2-brief](spark-phase6-stage2-brief.md) ✅ |
| Stage 3 | [spark-phase6-stage3-brief](spark-phase6-stage3-brief.md) ✅ |
| Phase 5 | **ARB Decision B SIGNED** |
| Code root | `projects/shinrai/desktop/` |
| Next | **Stage 4** — documents + ingest + watcher + job leases |

---

## Inheritance (Phase 5 Decision B)

| Carry | Status |
|---|---|
| Tool-loop mint on Hermes until Stage 8 | Binding |
| Core SQLite / blobs / GBrain not claimed migrated | Binding — Stages 1–3 are desktop-native only |
| P5-C4 product OCR ≠ Spark OCR | Held |
| P5-C5 free-form DAGs off | Held |
| Moat / Edu⟂Corp / frozen action kinds | Held |
| F9 server GPU admission = final authority | Held — desktop arbiter is local-only |

---

## Stage board

| Stage | Deliverable | Status |
|---|---|---|
| **0** | Platform spike | ✅ win32 laptop Q1–Q4 GO |
| **1** | Storage + migration + backup/restore | ✅ win32 gate 14/14 |
| **2** | Workspace runtime | ✅ win32 gate 18/18 |
| **3** | Process model + arbiter half (F9) | ✅ win32 gate 17/17 |
| **4** | Documents + ingest + watcher | ⬜ next |
| **5** | Index + retrieval (+ native Sudachi vs golden) | ⬜ |
| **6** | Context + conversation offline | ⬜ |
| **7** | MOAT desktop signer + OAuth | ⬜ |
| **8** | Agent orchestrator + Hermes mint parity | ⬜ |
| **9** | MCP broker + local servers | ⬜ |
| **10** | Plugins | ⬜ |
| **11** | Offline / sync / update / telemetry | ⬜ |
| **12** | Hardening soak + chaos | ⬜ |

---

## Evidence log

### 2026-08-03 — Stage 0 win32 (laptop authority)

Evidence: `stage0/results/stage0-win32-2026-08-03.json` — Q1–Q4 GO. H200 is Spark-only, not Stage 0 venue.

### 2026-08-03 — Stage 1 win32 gate

Evidence: `stage1/results/stage1-gate-win32-2026-08-03.json` — **14/14**.

### 2026-08-03 — Stage 2 win32 isolation gate

Evidence: `stage2/results/stage2-gate-win32-2026-08-03.json` — **18/18**.

**Fix carried into Stage 1:** `Buffer.from(crypto.hkdfSync(...))` — Node 22 ArrayBuffer `.toString("hex")` collapsed all catalog keys.

### 2026-08-03 — Stage 3 win32 cold-start / kill-recovery gate

Evidence: `stage3/results/stage3-gate-win32-2026-08-03.json` — **17/17**

| Check | Result |
|---|---|
| Typed IPC version/method validation | PASS |
| Single-instance lock | PASS |
| Cold interactive start (picker path) | PASS (~245 ms / &lt;500) |
| Forced-kill → unclean recover | PASS (~417 ms / &lt;800) |
| F9 denies spark/gpu; admits local P0 | PASS |
| F9 P4 blocked on battery | PASS |

```bash
cd projects/shinrai/desktop/stage3 && npm run gate
```
