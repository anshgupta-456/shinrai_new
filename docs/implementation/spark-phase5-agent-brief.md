---
title: Phase 5 — coding-agent brief
description: >-
  Executable brief for Phase 5 desktop-owns-state + SIL cutover. One milestone
  at a time. Inherits Phase 4 ARB Decision B carry-forward (P5-C1…C7).
date: 2026-08-02
last_updated: 2026-08-02
---

# Phase 5 — coding-agent brief

| Field | Value |
|---|---|
| Design of record | [`spark-phase5-design.md`](spark-phase5-design.md) — **read completely before coding** |
| Spec | [`spark-phase5-implementation-spec.md`](spark-phase5-implementation-spec.md) |
| Progress | [`spark-phase5-progress.md`](spark-phase5-progress.md) |
| Entry conditions | [`sil-phase5-entry-conditions-2026-08-02.md`](../architecture/sil-phase5-entry-conditions-2026-08-02.md) |
| Milestones | **P5-M1 … P5-M10**. One at a time. No parallel “while we’re here” Spark edits |
| Inherits | Phase 4 SIL **ARB-B** · Spark Phase 3 frozen |
| Start | **P5-M1** |

---

## 1. Read first, in this order

1. [`sil-phase5-entry-conditions-2026-08-02.md`](../architecture/sil-phase5-entry-conditions-2026-08-02.md) — Decision B checklist  
2. [`spark-phase5-design.md`](spark-phase5-design.md) — whole document including OADs  
3. [`spark-phase5-implementation-spec.md`](spark-phase5-implementation-spec.md) — the milestone you are building  
4. [`spark-phase4-progress.md`](spark-phase4-progress.md) — what must not regress  
5. [`spark-stateless-compute.md`](../architecture/spark-stateless-compute.md) §1 thesis + ownership  
6. [`desktop-runtime.md`](../architecture/desktop-runtime.md) §3 ownership table + §29 stages (context only)

**Authority order:** Stateless / Desktop law → Phase 4 as-built OADs → Phase 5 design → spec → brief → code.

---

## 2. Gates before any work

| Gate | Rule |
|---|---|
| Phase 4 hermetic | Still green before claiming any P5 milestone done (`ci_phase4_exit_gate.sh`) |
| OAD-P5-1 / P5-2 | Required before **P5-M2** / **P5-M3** |
| OAD-P5-3 | Required before **P5-M4** cutover defaults |
| OAD-P5-5 | **Ruled (A)** — gemma digest required for C1; null-probe ≠ C1 |
| Spark freeze | **No** scheduler/residency/ABI/admission changes |

If an OAD is unresolved: implement only unblocked work, stop at the boundary, report.

---

## 3. Order of work

```text
P5-M1  Ports & privacy baseline          ← START HERE
P5-M2  Desktop RunStore                  (OAD-P5-1, P5-2)
P5-M3  Desktop SIL process mode
P5-M4  Core strangler matrix             (OAD-P5-3; can prep docs after M1)
P5-M5  Idempotent resume                 (after M2)
P5-M6  MemoryPort desktop / SessionDB shrink
P5-M7  Live genius + embed/rerank        (GPU; OAD-P5-5)
P5-M8  Live product OCR
P5-M9  Auditor & retention
P5-M10 Phase 5 exit gate
```

---

## 4. For every milestone

1. Restate the spec objective in your own words; if it conflicts with the design, **design wins** — stop and report.  
2. List modules you will touch; touch nothing else.  
3. Implement completely — no TODO milestones.  
4. Write the tests the spec names; mutation-prove fail-closed gates.  
5. Run: Phase 4 exit gate + milestone tests + ruff/mypy/import-linter as applicable.  
6. Update [`spark-phase5-progress.md`](spark-phase5-progress.md) with evidence.  
7. **Do not commit unless the user asks.**

---

## 5. Hard stop lines

- Do not enable free-form DAGs (P5-C5).  
- Do not route product OCR through Spark `/v1/ocr` (P5-C4).  
- Do not start Hermes and SIL for the same turn (P5-C7).  
- Do not claim C1–C3 done with null-probe filler alone.  
- Do not put raw prompts in durable store under default mode (OAD-P5-4).  
- Do not “fix” Spark internals to make SIL easier.

---

## 6. Decision B reminder

Phase 4 closed **within scope**. These remain **open until evidenced**:

| ID | Meaning |
|---|---|
| P5-C1 | Real Gemma answers |
| P5-C2 | Resident embed/rerank |
| P5-C3 | Real product OCR |
| P5-C4 | Policy: Spark OCR ≠ product OCR |
| P5-C5 | Free-form DAGs off |
| P5-C6 | Desktop-owns-state |
| P5-C7 | Hermes strangler fence |

---

## 7. First action

Open **P5-M1** from the implementation spec. Implement privacy/retention defaults. Update progress. Stop and wait for review before M2 (needs OAD-P5-1/2).
