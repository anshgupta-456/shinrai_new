---
title: Phase 5 progress — P5-M1 … P5-M10
description: Progress ledger for Phase 5 desktop-owns-state + SIL cutover. Starts not-started.
date: 2026-08-02
last_updated: 2026-08-02
---

# Phase 5 progress — P5-M1 … P5-M10

| Field | Value |
|---|---|
| Date | 2026-08-02 |
| Status | **IN PROGRESS** — P5-M1 implementing |
| Design | [spark-phase5-design](spark-phase5-design.md) (P5-M1 authorized; OAD-P5-4 Ruled A) |
| Spec | [spark-phase5-implementation-spec](spark-phase5-implementation-spec.md) |
| Brief | [spark-phase5-agent-brief](spark-phase5-agent-brief.md) |
| Entry conditions | [sil-phase5-entry-conditions-2026-08-02](../architecture/sil-phase5-entry-conditions-2026-08-02.md) |
| Phase 4 | **ARB Decision B** — [sil-phase4-exit-arb-2026-08-02](../architecture/sil-phase4-exit-arb-2026-08-02.md) |
| Next | Finish **P5-M1** · then rule OAD-P5-1/2 before **P5-M2** |

---

## Carry-forward checklist (Decision B)

| ID | Status | Notes |
|---|---|---|
| **P5-C1** Real Gemma | ⬜ | Null-probe ≠ done |
| **P5-C2** Embed/rerank resident | ⬜ | Soft-degrade path exists; live models not claimed |
| **P5-C3** Real product OCR | ⬜ | Stub path honest; URL not product-proven |
| **P5-C4** Spark OCR ≠ product OCR | ✅ policy held | Must remain true |
| **P5-C5** Free-form DAGs off | ✅ held | Exit case still blocks |
| **P5-C6** Desktop-owns-state | ⬜ | Programme core |
| **P5-C7** Hermes fence | ⬜ | Matrix not in Core yet |

---

## Milestone board

| ID | Milestone | Status |
|---|---|---|
| P5-M1 | Ports & privacy baseline | ⬜ |
| P5-M2 | Desktop RunStore | ⬜ (OAD-P5-1, P5-2) |
| P5-M3 | Desktop SIL process mode | ⬜ |
| P5-M4 | Core strangler matrix | ⬜ (OAD-P5-3) |
| P5-M5 | Idempotent resume | ⬜ |
| P5-M6 | MemoryPort desktop / SessionDB shrink | ⬜ |
| P5-M7 | Live genius + embed/rerank | ⬜ (OAD-P5-5) |
| P5-M8 | Live product OCR | ⬜ |
| P5-M9 | Auditor & retention | ⬜ |
| P5-M10 | Phase 5 exit gate | ⬜ |

---

## OADs

| ID | Status |
|---|---|
| OAD-P5-1 SIL desktop placement | ⬜ unresolved |
| OAD-P5-2 Appliance RunStore migration | ⬜ unresolved |
| OAD-P5-3 Cutover matrix style | ⬜ unresolved |
| OAD-P5-4 Durable payload mode | ✅ **Ruled (A)** — metadata default; redacted/full explicit env |
| OAD-P5-5 Gemma required for C1 | ⬜ unresolved |

---

## Evidence log

_None yet — programme not started._

---

## Explicit non-goals (unchanged)

- Spark internals redesign  
- Free-form DAG enablement  
- Spark OCR ≡ product OCR  
- Full Desktop Stages 0–12 in this programme alone  
