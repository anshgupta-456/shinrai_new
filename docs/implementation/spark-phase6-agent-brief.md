---
title: Phase 6 — coding-agent brief (Desktop Stages 0–12)
description: >-
  Executable brief for Phase 6 desktop product programme. Starts at Stage 0
  platform spike per desktop-runtime §29. Inherits Phase 5 ARB Decision B.
date: 2026-08-03
last_updated: 2026-08-03
---

# Phase 6 — coding-agent brief

| Field | Value |
|---|---|
| Authority | [`desktop-runtime.md`](../architecture/desktop-runtime.md) **§29** |
| Roadmap | [`spark-future-roadmap-2026-08-02.md`](spark-future-roadmap-2026-08-02.md) §3 |
| Stage 0 spike | [`desktop-stage0-spike.md`](../architecture/desktop-stage0-spike.md) |
| Progress | [`spark-phase6-progress.md`](spark-phase6-progress.md) |
| Phase 5 exit | **ARB Decision B** — [`sil-phase5-exit-arb-2026-08-02`](../architecture/sil-phase5-exit-arb-2026-08-02.md) |
| Start | **Stage 0** — platform spike (do not skip) |
| Code root | `projects/shinrai/desktop/` |

---

## 1. Read first, in this order

1. Phase 5 exit ARB **B** — conditions (tool-loop Hermes until Stage 8; Core DB not claimed migrated)
2. [`desktop-runtime.md`](../architecture/desktop-runtime.md) §1–§5 + **§29**
3. [`desktop-stage0-spike.md`](../architecture/desktop-stage0-spike.md)
4. [`spark-stateless-compute.md`](../architecture/spark-stateless-compute.md) §1 ownership (desktop owns durable product state)
5. [`spark-future-roadmap-2026-08-02.md`](spark-future-roadmap-2026-08-02.md) §3–§5

**Authority order:** Desktop-runtime law → Phase 5 ARB-B conditions → Stage spike/design → brief → code.

---

## 2. What Phase 6 must deliver (enterprise)

Stages **0–12** per desktop-runtime §29. Phase 5 already owns **SIL** journal on desktop mode; Phase 6 moves the **Core product plane** (SQLite · blobs · GBrain index · moat signer · Hermes SessionDB parity) onto the desktop runtime without breaking Edu⟂Corp, HMAC byte-parity, or on-prem invariants.

Carry from Phase 5 Decision B (binding):

| Carry | Stage owner |
|---|---|
| `agent.tool_loop_v1` mint stays Hermes | **Stage 8** parity → **cut over to SIL** at Phase 6 exit |
| Core SQLite / blobs / GBrain → desktop | **Stages 1–5** |
| MOAT_SECRET → desktop signer | **Stage 7** |
| Product OCR ≠ Spark OCR | Held for life of programme |
| Free-form DAGs off | Held |
| Moat union frozen | Held |

---

## 3. Order of work

```text
Stage 0  Platform spike …                                    ✅
Stage 1  Storage + migration + backup/restore                ✅
Stage 2  Workspace runtime                                   ✅
Stage 3  Process model + desktop arbiter half (F9)           ✅
Stage 4  Documents + ingest + watcher + job leases           ✅
Stage 5  Index + retrieval (local; Spark embed/rerank compute) ✅
Stage 6  Context + conversation offline                      ✅
Stage 7  MOAT desktop signer + OAuth desktop                 ✅
Stage 8  Agent orchestrator flag + Hermes mint parity (closes P5-C7 carry) ✅
Stage 9  MCP broker + local servers                          ✅
Stage 10 Plugins                                             ✅
Stage 11 Offline / sync / update / telemetry                 ✅
Stage 12 Hardening soak + chaos                              ✅  PHASE 6 COMPLETE
```

**One stage at a time.** Stage 0 is a falsifier spike — if SQLCipher+WAL fails on any OS, encryption design changes **now**, not in Stage 12.

---

## 4. For every stage

1. Restate the §29 gate in your own words; if it conflicts with desktop-runtime, **desktop-runtime wins** — stop and report.
2. List modules under `projects/shinrai/desktop/`; touch nothing outside without an OAD.
3. Implement completely for that stage’s gate — no TODO stages.
4. Mutation-prove fail-closed isolation / restore / kill-recovery as named.
5. Update [`spark-phase6-progress.md`](spark-phase6-progress.md) with evidence.
6. **Do not commit unless the user asks.**

---

## 5. Hard stop lines

- Do **not** claim Core product DB migrated until Stage 1–3 gates pass on a real restore.
- Do **not** cut mint/approve to SIL until Stage 8 transcript parity is green.
- Do **not** widen `ApprovalActionKind` or weaken Edu⟂Corp.
- Do **not** route tenant OCR through Spark `/v1/ocr` (P5-C4).
- Do **not** enable free-form DAGs.
- Do **not** ship cloud LLM/ASR/embed/OCR on tenant data.
- Do **not** skip Stage 0 because “we already know SQLite works.”

---

## 6. Stage 0 exit → Stage 1 entry

Stage 0 green when all four falsifiers are measured and recorded in the spike results table (see spike doc). Then open Stage 1 storage foundation only.
