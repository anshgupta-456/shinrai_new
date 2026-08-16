---
title: Phase 5 — Desktop-owns-state + SIL cutover (design)
description: >-
  Design of record for Phase 5. Migrates SIL durable state to local-first desktop
  ownership, fences Core↔SIL↔Hermes to one orchestrator per turn, and closes
  Phase 4 Decision B carry-forward (P5-C1…C7). No Spark scheduler/ABI redesign.
date: 2026-08-02
last_updated: 2026-08-03
status: programme_complete_awaiting_arb_b
---

# Phase 5 — Desktop-owns-state + SIL cutover

!!! success "Status: programme complete within Phase 5 scope (2026-08-03)"
    C1/C2 **live-proven** on H200; C3 **deferred** (no product OCR URL);
    C4–C7 **pass**. Exit ARB draft recommends Option **B** — founder signature
    still required ([sil-phase5-exit-arb-2026-08-02](../architecture/sil-phase5-exit-arb-2026-08-02.md)).
    Inherits Phase 4 exit **ARB Decision B**
    ([sil-phase4-exit-arb-2026-08-02](../architecture/sil-phase4-exit-arb-2026-08-02.md)).

| Field | Value |
|---|---|
| Inherits | Phase 3 Spark complete · Phase 4 SIL (`shinrai-sil` 0.10.1) **ARB-B** |
| Carry-forward | [sil-phase5-entry-conditions-2026-08-02](../architecture/sil-phase5-entry-conditions-2026-08-02.md) **P5-C1…C7** |
| Local-first law | [spark-stateless-compute](../architecture/spark-stateless-compute.md) · [desktop-runtime](../architecture/desktop-runtime.md) |
| Spark posture | **Black box** — public gateway only; no residency/admission/ABI edits |
| Moat | Land remains Core `POST /agent/approve`; SIL mint-only unchanged |

---

## 1. Thesis

Phase 4 proved SIL as a **recipe orchestrator** with hermetic + null-probe evidence.
It left durable RunStore / agent journal on the **product plane** (transitional exception
to local-first). Phase 5 removes that exception:

> **The desktop owns every byte of permanent SIL run/audit/memory state.
> Spark remains compute-only. Core remains auth + moat land. Hermes shrinks
> behind an explicit strangler fence.**

Phase 5 also **closes Decision B honesty**: real Gemma, embed/rerank, and product OCR
are first-class workstreams — not implied by null-probe greens.

---

## 2. Goals

| # | Goal | Maps to |
|---|---|---|
| G1 | SIL `RunStorePort` is desktop-local by default; server RunStore is transitional or gone | **P5-C6** |
| G2 | One user turn → one orchestrator (SIL **or** Hermes), never both | **P5-C7** |
| G3 | Crash between Spark success and journal commit is resumable via idempotency | SIL-BUG-04 |
| G4 | No raw prompt/completion bodies in durable SIL store by default | Privacy / auditor |
| G5 | Live product path uses real genius + embed + rerank (degrade only on true failure) | **P5-C1, C2** |
| G6 | Product OCR returns real text when Unlimited-OCR is configured | **P5-C3** |
| G7 | Keep Spark OCR ≠ product OCR; free-form DAGs remain off | **P5-C4, C5** |

---

## 3. Non-goals

- Spark scheduler / residency / ModelManager / admission / cost-model / ABI changes
- Replacing GBrain citation substrate
- Widening frozen `ApprovalActionKind`
- Full Desktop Stages 0–12 (Phase 5 **integrates** with desktop storage; does not replace the whole desktop programme)
- Enabling free-form LLM DAGs (OAD-P4-4 remains off unless separately ratified)
- Claiming Spark OCR ≡ product OCR

---

## 4. Authority order

1. Stateless Compute / GPU OS local-first law  
2. Desktop Runtime (ownership tables)  
3. Phase 4 design + as-built OADs (exit ARB §2)  
4. **This Phase 5 design**  
5. Phase 5 implementation spec · agent brief · progress  
6. Source  

Lower docs must not override higher ones.

---

## 5. Target topology

```text
┌─────────────────────────────────────────────────────────────┐
│ DESKTOP (permanent state)                                    │
│  catalog / workspace DBs · SIL RunStore · MemoryPort data    │
│  transcripts · blobs · approvals journal (pointers)          │
│                                                              │
│  Core local BE ──► SIL (library or local process)            │
│       │                 │                                    │
│       │ mint-only       │ SparkClient HTTP                   │
│       ▼                 ▼                                    │
│  moat approve ───────────────────────────────┐               │
└──────────────────────────────────────────────┼───────────────┘
                                               │
                    ┌──────────────────────────▼──────────────┐
                    │ GPU APPLIANCE — Spark (compute only)     │
                    │ /v1/generate|embed|rerank|ocr · health   │
                    └─────────────────────────────────────────┘
```

**Appliance-only (no desktop) transitional mode:** allowed only with an explicit
deploy flag and retention caps; must not be the GA default after P5 exit.

---

## 6. Ownership matrix (normative)

| Artifact | Owner after Phase 5 | Must not live on |
|---|---|---|
| SIL run / node journal | Desktop workspace store | Spark; optional short-lived appliance cache only |
| Chat transcript | Desktop (already law) | Spark |
| Hermes SessionDB | **Do not grow**; migrate reads to product/desktop | New SIL recipes must not depend on it |
| Model weights / KV | Spark | Desktop |
| Moat approve execution | Core | SIL / Spark |
| GBrain citation geometry | GBrain / desktop index | Spark OCR path |

---

## 7. Strangler fence (P5-C7)

| Turn class | Orchestrator | Notes |
|---|---|---|
| `chat.simple` / RAG / OCR / search recipes | **SIL** | Already proven P4 |
| Tool-heavy email/calendar mint loops not yet in SIL recipes | **Hermes** | Until mint parity matrix green |
| Mixed | **Forbidden** | Core must pick one; feature-flag matrix is the deliverable |

Normative rule: `SIL_ORCHESTRATOR=1` for a route ⇒ Core **must not** also start Hermes for that turn.

---

## 8. Open Architectural Decisions (Phase 5)

| ID | Question | Options | Recommendation | Gates |
|---|---|---|---|---|
| **OAD-P5-1** | SIL on desktop: in-process library vs local sidecar process | (A) library in Core · (B) `sil.main` localhost · (C) dual | **Ruled (B)** — local sidecar `python -m sil.main`; same HTTP contract as P4 | M2–M3 |
| **OAD-P5-2** | Migrate existing appliance RunStore rows | (A) one-shot export · (B) leave/expire · (C) dual-read | **Ruled (B)** — expire with retention; new runs desktop-only; **no dual-write** | M2 |
| **OAD-P5-3** | Cutover date for RAG/OCR/search off Hermes | (A) flag matrix per recipe · (B) big-bang | **Ruled (A)** — per-recipe matrix; `SIL_ORCHESTRATOR=1` enables cutover rows | M4 |
| **OAD-P5-4** | Durable SIL payloads | (A) metadata-only · (B) capped redacted · (C) full text | **Ruled (A)** — default `SIL_DURABLE_PAYLOAD_MODE=metadata`; `redacted`/`full` explicit env only | M1, M9 |
| **OAD-P5-5** | Live genius on H200 for P5 exit | (A) gemma digest required · (B) null-probe still OK for partial | **Ruled (A)** — C1 exit requires resident gemma (REMOTE engine); null-probe only for hermetic/unit | M7, M10 |

---

## 9. Milestone map (summary)

| ID | Name | Primary goal |
|---|---|---|
| **P5-M1** | Ports & privacy baseline | RunStore/Memory ports; no prompt bodies by default; retention knobs |
| **P5-M2** | Desktop RunStore | Local SQLite schema + migration framework hook |
| **P5-M3** | Desktop SIL process mode | SIL talks to desktop store; appliance mode flagged transitional |
| **P5-M4** | Core strangler matrix | One-turn-one-orchestrator; mutation tests |
| **P5-M5** | Idempotent resume | Crash between Spark OK and journal commit | 
| **P5-M6** | Memory / SessionDB shrink | SIL MemoryPort desktop-backed; Hermes SessionDB not grown |
| **P5-M7** | Live genius + embed/rerank | P5-C1, C2 measured |
| **P5-M8** | Live product OCR | P5-C3; keep C4 |
| **P5-M9** | Auditor & retention | Zero-persistence-adjacent checks for SIL disk |
| **P5-M10** | Phase 5 exit gate | All C1–C7 disposition + hermetic regression |

Detailed modules/tests: [spark-phase5-implementation-spec](spark-phase5-implementation-spec.md).

---

## 10. Relationship to Desktop Stages 0–12

Phase 5 **does not** re-implement Desktop Stage 0–12. It:

- **Consumes** Stage 1–2 storage/workspace primitives when present  
- **Supplies** SIL-specific run journal + orchestrator fence  
- **Defers** MCP/plugins/offline fleet items to the desktop programme  

If desktop Stage 1 is not ready, P5-M2 may ship a **minimal** encrypted/local SQLite under an explicit `SIL_DESKTOP_STORE` path — must remain portable to desktop catalog later (port boundary).

---

## 11. Exit criteria (programme)

| Gate | Bar |
|---|---|
| Hermetic SIL | Phase 4 gate still green (no regression) |
| P5-C6 | New SIL runs durable only on desktop (or flagged transitional path documented) |
| P5-C7 | Matrix + mutation tests: dual orchestrator impossible for cut-over routes |
| P5-C1…C3 | Live evidence with real models/OCR — not null-probe-only |
| P5-C4, C5 | Policy still held |
| ARB | Phase 5 exit packet signed |

---

## 12. Stop condition

This document is the Phase 5 **design deliverable**. It does not authorize code by itself.
Build via [spark-phase5-agent-brief](spark-phase5-agent-brief.md) after OADs that gate the
current milestone are ruled.

**Related:** [spark-phase5-progress](spark-phase5-progress.md) · [sil-phase5-entry-conditions](../architecture/sil-phase5-entry-conditions-2026-08-02.md)
