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
| Status | **Stage 0 IN PROGRESS** — win32 Q1–Q4 **GO**; darwin/linux pending |
| Authority | [desktop-runtime §29](../architecture/desktop-runtime.md) |
| Brief | [spark-phase6-agent-brief](spark-phase6-agent-brief.md) |
| Stage 0 | [desktop-stage0-spike](../architecture/desktop-stage0-spike.md) |
| Phase 5 | **ARB Decision B SIGNED** — [sil-phase5-exit-arb](../architecture/sil-phase5-exit-arb-2026-08-02.md) |
| Code root | `projects/shinrai/desktop/` |
| Next | Measure Stage 0 on **linux** (WS) and **darwin**; then Stage 1 or founder OS-waive |

---

## Inheritance (Phase 5 Decision B)

| Carry | Status |
|---|---|
| Tool-loop mint on Hermes until Stage 8 | Binding |
| Core SQLite / blobs / GBrain not claimed migrated | Binding |
| P5-C4 product OCR ≠ Spark OCR | Held |
| P5-C5 free-form DAGs off | Held |
| Moat / Edu⟂Corp / frozen action kinds | Held |

---

## Stage board

| Stage | Deliverable | Status |
|---|---|---|
| **0** | Platform spike | 🟡 win32 GO · linux/darwin open |
| **1** | Storage + migration + backup/restore | ⬜ blocked on Stage 0 exit |
| **2** | Workspace runtime | ⬜ |
| **3** | Process model + arbiter half (F9) | ⬜ |
| **4** | Documents + ingest + watcher | ⬜ |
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

### 2026-08-03 — Programme open

- Phase 5 exit ARB **Option B signed** (founder-directed).
- P5-C3 closed via `scripts/ci_phase5_c3_product_ocr.py`.
- Created `projects/shinrai/desktop/` Stage 0 spike tree + docs.

### 2026-08-03 — Stage 0 win32 measurements

Evidence: `projects/shinrai/desktop/stage0/results/stage0-win32-2026-08-03.json`

| ID | Result | Detail |
|---|---|---|
| Q1 | **pass** | `better-sqlite3-multiple-ciphers` · WAL · mmap · wrong-key sealed |
| Q2 | **pass** | Sudachi mode-C Python golden · 3 fixtures · 0 mismatches |
| Q3 | **pass** | Electron 33.4.11 utilityProcess · 2000 rtt · **16791 msg/s** |
| Q4 | **pass** | Windows DPAPI round-trip |

Go/no-go on win32: **all GO** (Q2 native binding deferred to Stage 5 against this golden).
