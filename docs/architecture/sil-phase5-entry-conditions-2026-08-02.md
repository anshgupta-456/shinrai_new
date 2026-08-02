---
title: Phase 5 entry conditions — carry-forward from Phase 4 ARB Decision B
description: >-
  Mandatory responsibilities inherited from Phase 4 exit ARB Option B.
  Phase 4 non-claims must not be treated as complete; they are Phase 5+ work.
date: 2026-08-02
last_updated: 2026-08-02
---

# Phase 5 entry conditions (ARB Decision B carry-forward)

!!! info "Authority"
    Phase 4 exit ARB signed **B — APPROVE with conditions**
    ([sil-phase4-exit-arb-2026-08-02](sil-phase4-exit-arb-2026-08-02.md)).
    Phase 4 is **closed within scope**. Items below are **not** Phase 4 complete.

## Rule

Any Phase 5 brief, progress ledger, or demo claim **must** keep these as open
workstreams (or explicitly defer with founder note). Closing them requires
measured evidence — not null-probe filler alone.

## Checklist (from P4 §4 non-claims)

| ID | Responsibility | Done when |
|---|---|---|
| **P5-C1** | Real Gemma / remote-engine product answers | Live SIL generate uses gemma (or product genius) digest; answers are not null-probe filler |
| **P5-C2** | Resident Spark embed + rerank | Product aliases resolve to real encoder/cross-encoder; SIL degrade path only on true failure |
| **P5-C3** | Real product OCR | `SIL_PRODUCT_OCR_URL` wired; OCR runs return extracted text (not empty stub-only demos as “done”) |
| **P5-C4** | Spark OCR ≠ product OCR (policy) | Remains **true** unless a new OAD revises OAD-P4-3 |
| **P5-C5** | Free-form DAG planner | Stays **off** until OAD-P4-4 eval gate + explicit enable |
| **P5-C6** | Desktop-owns-state | RunStore / agent memory migration per local-first law (Phase 5 core) |
| **P5-C7** | Hermes strangler fencing | One turn → one orchestrator matrix in Core; no dual writers |

## Phase 5 docs (opened under Decision B)

| Doc | Role |
|---|---|
| [spark-future-roadmap-2026-08-02](../implementation/spark-future-roadmap-2026-08-02.md) | **Forward plan (all open work → phases)** |
| [spark-phase5-design](../implementation/spark-phase5-design.md) | Design of record |
| [spark-phase5-implementation-spec](../implementation/spark-phase5-implementation-spec.md) | Milestones P5-M1…M10 |
| [spark-phase5-agent-brief](../implementation/spark-phase5-agent-brief.md) | Coding-agent brief |
| [spark-phase5-progress](../implementation/spark-phase5-progress.md) | Progress ledger |

## Phase 5 may start when

1. This checklist is linked from the Phase 5 brief (**done**), **and**
2. Founder/PM opens Phase 5 work explicitly (start **P5-M1**).

Phase 4 hermetic + H200 null-probe evidence remains the P4 bar only.
