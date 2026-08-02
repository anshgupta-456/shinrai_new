---
title: SIL architecture review — production readiness gap analysis
description: >-
  Pre-implementation gap analysis of the Shinrai Intelligence Layer (Phase 4 SIL).
  Asks what is missing before code. Does not redesign SIL. Does not invent subsystems.
date: 2026-08-02
last_updated: 2026-08-02
---

# SIL architecture review — production readiness gap analysis

!!! success "Superseded as programme gate (2026-08-02)"
    Pre-build gap analysis. Phase 4 later closed under
    [exit ARB Decision B](sil-phase4-exit-arb-2026-08-02.md).
    Residual themes → [spark-future-roadmap-2026-08-02](../implementation/spark-future-roadmap-2026-08-02.md).
    Keep SIL-G-* IDs for history.

!!! abstract "What this document is"
    A **gap analysis**, not a redesign and not a summary. It reviews the approved SIL
    architecture ([Phase 4 design](../implementation/spark-phase4-inference-orchestration-design.md)
    + [implementation specification](../implementation/spark-phase4-implementation-spec.md))
    as if implementation started tomorrow, and asks of every subsystem: is it complete enough
    to build, what is missing, what breaks if missing, and **what specifically must be added
    inside the approved architecture** (amendments, OADs, contracts — not new planes).

    Methodology mirrors [Spark architecture review 2026-07-25](spark-architecture-review-2026-07-25.md):
    ownership, artifact ownership, lifecycle, dual writers, replay, crash consistency, interface
    completeness. Prior readiness findings in
    [`phase4_readiness_audit.md`](../implementation/phase4_readiness_audit.md) are inputs, not authority.

!!! warning "Follow-up reviews"
    This review asks *"what is missing?"*. The hostile board asks *"what is wrong?"*
    ([SIL ARB 2026-08-02](sil-architecture-review-board-2026-08-02.md)). Feasibility asks
    *"can this execute as written?"*
    ([SIL Feasibility 2026-08-02](sil-implementation-feasibility-review-2026-08-02.md)).
    Consolidated issues:
    [sil-phase4-consolidated-issues-2026-08-02.md](sil-phase4-consolidated-issues-2026-08-02.md).

| Review metadata | |
|---|---|
| **Review date** | 2026-08-02 |
| **Review type** | Pre-implementation production architecture gap analysis |
| **Artifacts reviewed** | Phase 4 design · Phase 4 implementation spec · Phase 3 design/progress · GPU OS · Stateless Compute · Phase 4 readiness audit |
| **Subject** | Shinrai Intelligence Layer (SIL) above Spark black box |
| **Non-goals** | No SIL redesign · no new subsystems · no Spark edits · no code |
| **Verdict** | **No-go for implementation.** Core SIL layering is sound; **18 P0 gaps** must close (documents/OADs/contracts) before M1 code |

---

## 0. Blocking premise: the programme is not yet a buildable spec

The design itself states it is **PROPOSED**, that implementation requires ARB ratification of
§28.5–§28.6 **and an explicit build brief** (design §30). The implementation specification
states it does **not** authorize implementation alone. **No Phase 4 Build Brief exists** in the
document set.

**Gap ID: SIL-G-01 (P0).** Without a build brief, language (OAD-P4-5), placement (OAD-P4-6),
Hermes strangler (OAD-P4-1), and transport (OAD-P4-7) remain recommendations. Engineers will
resolve them differently.

**Remediation (inside approved architecture):** Author and ratify a build brief that selects one
option per OAD and freezes D4–D6. Do not invent a new control plane.

---

## 1. Architecture strengths (survived gap analysis)

Stated precisely — gaps only mean something against what is genuinely solid.

**Spark black-box law.** SIL must not modify scheduler, residency, ModelManager, admission, cost
models, ABI, or transports. Consume `/v1/generate|embed|rerank|ocr` only. This correctly protects
Phase 3 completions and is falsifiable (`git diff projects/spark` at exit gate).

**Layering L0→L6.** Analyzer → Intent → Capabilities → Planner → Executor → Response is a real
separation of planning from execution. Spark never sees intent or product policy (design law).

**Moat outside SIL.** Mint-only tools; land remains Core `POST /agent/approve`. Matches sacred
SHINRAI invariant; SIL cannot become a second sender.

**Static recipes in v1.** Named DAGs (`chat.simple`, `rag.hybrid_v1`, …) before free-form LLM DAGs
(OAD-P4-4) is the right conservatism for a first intelligence layer.

**OCR vocabulary split (as design intent).** Product OCR ≠ Spark OCR kind is correctly warned;
prevents TRUST regressions if enforced.

**Port architecture.** SparkClient, RetrievalPort, MemoryPort, ToolPort, RunStore, MetricsPort
are the right seams for strangler and future desktop-local adapters (design §21, §26).

**Why these survived:** each is specified as an invariant with a clear owner boundary and does not
require a missing mechanism to be true on day one (unlike unenforceable claims). Gaps below are
about *completeness of contracts*, not wrong layering.

---

## 2. Critical missing components (P0)

The items that stop sign-off on implementation start. Remediations stay inside SIL + docs.

### 2.1 Build brief + OAD ratification `SIL-G-01` `P0`

**Missing.** Ratified choices for OAD-P4-1…7; Accepted status for D4/D5/D6; design status still PROPOSED.

**Breaks.** Package layout, deploy plane, Hermes dual-loop, SSE vs gRPC, OCR defaults.

**Remediation.** Build brief + ARB minutes. Flip design to ratified only after decisions.

### 2.2 Programme name collision with Phase 3 “Phase 4” `SIL-G-02` `P0`

**Missing.** Explicit supersession of Phase 3 design §18 (Phase 4 = retrieval/doc/speech/MCP/agent **and desktop**).

**Breaks.** False claim that “Phase 4 is done” when desktop/MCP/speech remain.

**Remediation.** Rename SIL programme (e.g. Phase 4-SIL) or amend Phase 3 §18. No new subsystem.

### 2.3 Core↔SIL authentication / session binding `SIL-G-03` `P0`

**Missing.** How `SessionContext` is authenticated (mTLS service identity, forwarded JWT, signed
session). Rate-limit mechanism at SIL ingress.

**Breaks.** Tenant/product fail-closed is unenforceable across process boundary.

**Remediation.** Normative auth appendix in build brief / design amendment. Still L0 Core owns auth.

### 2.4 Hermes strangler matrix `SIL-G-04` `P0`

**Missing.** Per-surface owner table (recipe/path → SIL | Hermes | both-forbidden).

**Breaks.** Dual writers on conversation memory; double tool loops; moat draft races.

**Remediation.** OAD-P4-1 decision + strangler matrix. ToolPort remains the only SIL tool seam.

### 2.5 Lifecycle state machines `SIL-G-05` `P0`

**Missing.** Enumerated states/transitions for Run, Node, Cancel, Retry, Tool mint, Approval-as-seen-by-SIL.

**Breaks.** Illegal resume, double-mint, stuck runs, untestable recovery.

**Remediation.** Normative state-machine appendix (same methodology as Spark residency SM). No new service.

### 2.6 External event / DTO envelope `SIL-G-06` `P0`

**Missing.** `schema_version`, `trace_id`/`request_id`, normative timestamps; mapping to existing
product event union (or explicit `/intel` namespace).

**Breaks.** FE protocol collision; undebuggable distributed runs; silent schema drift.

**Remediation.** Envelope schema in design amendment; Response Builder owns emission.

### 2.7 Spark consumer contract (cancel / idempotency / stream) `SIL-G-07` `P0`

**Missing.** Phase-4-facing documentation of public gateway cancel and idempotency behaviour SIL may rely on.

**Breaks.** M5 DoD “cancel stops work” cannot be specified; temptation to edit Spark.

**Remediation.** Consumer contract note referencing Phase 3 public surfaces only. Spark code changes
only via separate ticket if API insufficient — **outside SIL milestones**.

### 2.8 Response Builder not milestone-owned before eval `SIL-G-08` `P0`

**Missing.** First-class milestone for L6 Response Builder + citation ladder before M9.

**Breaks.** M9 cannot score grounded answers; M5–M8 event churn; M10 becomes a dump.

**Remediation.** Re-scope M5/M6 or add acceptance in M5: freeze SilEvent + citation path. No new subsystem — move work earlier inside approved L6.

### 2.9 RetrievalPort production completeness before M10 `SIL-G-09` `P0`

**Missing.** Milestone ownership for Retrieval Adapter with degrade flags (`dense_used`, `rerank_used`); OAD-P4-2 still open.

**Breaks.** `rag.hybrid_v1` honesty and M9 RAG baselines impossible.

**Remediation.** M5 acceptance: GBrain-backed RetrievalPort with honesty flags; Spark peer cutover remains OAD-gated. Still design §10.

### 2.10 Durable RunStore vs Stateless / GPU OS ownership `SIL-G-10` `P0`

**Missing.** Explicit transitional exception: product-local RunStore vs “desktop owns permanent state.”

**Breaks.** Re-creates server-side agent memory; Phase 5 migration cost.

**Remediation.** Build brief: RunStore must remain behind port; retention + “movable to desktop without recipe change” as acceptance. Align with OAD-P4-6.

### 2.11 Deployment + hardware gate topology `SIL-G-11` `P0`

**Missing.** SIL service ports, health, metrics scrape, startup order vs Core/GBrain/Spark, H200 gate wiring (CPU SIL + GPU Spark).

**Breaks.** M5/M10 improvisation; Phase 3-style gate discipline lost.

**Remediation.** Deployment appendix in build brief. No new plane — product compose additive.

### 2.12 Ownership RACI across repos `SIL-G-12` `P0`

**Missing.** Own/Call/Forbid matrix for Spark, Brain, BE, Intelligence, Desktop, Ingest, Factory, Agents, Hermes, Memory.

**Breaks.** Factory/SIL collision; ingest/product.ocr ambiguity; orphan `/intel` APIs.

**Remediation.** RACI in build brief. Factory remains out of SIL scope unless listed.

---

## 3. High gaps (P1 — block beta / exit integrity)

| ID | Missing | Remediation |
|---|---|---|
| SIL-G-13 | Transport decision SSE vs gRPC (OAD-P4-7) vs GPU OS native gRPC | Ratify; if SSE transitional, cancel SLA + gRPC date |
| SIL-G-14 | Design↔Spec M2/M3 order + M5 stub vs real SparkClient | Single dependency graph + one M5 SparkClient statement |
| SIL-G-15 | Capability conflict rules (`product_ocr` vs `spark_ocr`) | Normative conflict predicates in M3 schema |
| SIL-G-16 | Recipe schema: cycle detection, budgets on tool-loop wrapper, version evolution | Validator checklist in M4 |
| SIL-G-17 | Error type catalogue (retryable, user-visible, honesty) | Error appendix before M5 |
| SIL-G-18 | Architecture test policy (import-linter for `sil` layers) | Mandate in spec like Spark Phase 1 |
| SIL-G-19 | Threat model: prompt/tool/retrieval trust boundaries | Security appendix; still §24 |
| SIL-G-20 | First production caller + feature flag for `/intel` | Build brief strangler entry point |
| SIL-G-21 | MetricsPort only at M10 | Minimal metrics in M5 |
| SIL-G-22 | Traceability: design § → acceptance test IDs | Matrix like Phase 3 Appendix A |

---

## 4. Medium / Low gaps (P2)

| ID | Gap | Notes |
|---|---|---|
| SIL-G-23 | Performance memoization acceptance tests | Design §25 lists goals; no test ownership |
| SIL-G-24 | WorkflowEngine naming | Planner∘Executor façade optional |
| SIL-G-25 | Script path ambiguity for exit gate | Spec lists intelligence/ and repo scripts/ |
| SIL-G-26 | Progress ledger template | Spec references progress doc not yet authoritative |

---

## 5. Categories that survived (explicit)

| Category | Survived? | Why |
|---|---|---|
| Spark black-box boundary | **Yes** | Hard constraint + M10 no-diff gate; no SIL claim requires Spark internals |
| Moat mint≠land | **Yes** | ToolPort mint-only; land named as Core-only |
| Static recipe v1 | **Yes** | Named recipes + OAD-P4-4 gate before free-form DAGs |
| Intent≠digest selection | **Yes** | Classifier anti-goal explicit; ModelRouter alias-only |
| Product OCR ≠ Spark OCR (intent) | **Yes as design law** | Enforcement incomplete until D5/OAD-P4-3 ratified (gap, not wrong law) |
| Port-based extensibility | **Yes** | Desktop-local adapters are design §26 without new kinds |
| Phase 3 kind producers (embed/rerank/ocr/generate) | **Yes** | SIL consumes; does not re-implement |

---

## 6. Sequencing implication (not a redesign)

```text
P0 document/OAD/contract close
  → then P4-M1 code
M5 must include: SparkClient (real), SilEvent freeze, RetrievalPort (GBrain), Metrics skeleton, auth
M9 after Response Builder + Retrieval honesty
M10 hardware gate with deploy runbook
```

This reorders **acceptance ownership** inside approved milestones; it does not add subsystems.

---

## 7. Verdict

**Conditional architecture direction: sound. Implementation readiness: no-go.**

Close **SIL-G-01…SIL-G-12** (and ratify related OADs) before any SIL code. Then proceed under the
hostile board and feasibility blockers.

Related: [ARB](sil-architecture-review-board-2026-08-02.md) ·
[Feasibility](sil-implementation-feasibility-review-2026-08-02.md) ·
[Consolidated issues](sil-phase4-consolidated-issues-2026-08-02.md).
