---
title: Implementation Feasibility Review — Shinrai Intelligence Layer (SIL)
description: >-
  Pre-implementation feasibility of Phase 4 SIL. Asks whether the approved architecture
  can execute as written. Does not redesign SIL. Does not invent subsystems.
date: 2026-08-02
last_updated: 2026-08-02
---

# Implementation Feasibility Review — Shinrai Intelligence Layer (SIL)

!!! success "Superseded as programme gate (2026-08-02)"
    Pre-build feasibility verdict **NOT APPROVED TO BUILD** is **historical**.
    Phase 4 closed under [exit ARB Decision B](sil-phase4-exit-arb-2026-08-02.md).
    Forward plan: [spark-future-roadmap-2026-08-02](../implementation/spark-future-roadmap-2026-08-02.md).
    Keep SIL-B-* IDs for history.

!!! danger "Historical verdict: **NOT APPROVED TO BUILD** until blockers close"
    Roughly **70 % of the approved SIL architecture survives unchanged** (layering, Spark
    black box, moat-outside, static recipes, ports). What could not execute *as written*
    was concentrated in **undecided OADs**, **missing contracts**, and **a few mechanisms
    specified without an executable owner**. None required redesigning SIL. All were document /
    acceptance / ordering fixes inside the approved architecture.

    Hostile board:
    [sil-architecture-review-board-2026-08-02](sil-architecture-review-board-2026-08-02.md).
    Gap analysis:
    [sil-architecture-review-2026-08-02](sil-architecture-review-2026-08-02.md).

| Field | Value |
|---|---|
| Review date | **2026-08-02** |
| Review type | Pre-implementation feasibility — *Can a team build this without inventing architecture?* |
| Artifacts | Phase 4 design · Phase 4 implementation spec · Phase 3 complete · GPU OS · Stateless · gap + ARB reviews |
| Priorities | Correctness > Reliability > Maintainability > Privacy > Debuggability > Performance |
| Findings | **12 blockers (SIL-B-*)** · improvements (⚠) · approved subsystems (✅) |
| Preserved | Spark black box · SIL above Spark · static recipes v1 · mint≠land · port adapters · product OCR ≠ Spark OCR (as law) |

Blockers are the only items that must close before code is written.

---

## What this review does *not* reopen

Phase 3 Spark completions (scheduler, residency, ModelManager, cost models, hot-swap, plugin
registry, runner ABI, embed/rerank/ocr/generate producers, Spark metrics, transports, manifests)
are **out of scope to modify**. Feasibility assumes SIL consumes public gateway only.

GPU OS “thousands of users” assumptions are irrelevant here; SIL feasibility is about
**decidability and executability of the SIL programme**, not DGX capacity math.

---

## Part 1 — Overall architecture

### Is the separation correct?

**Yes.** “SIL plans; Spark executes; Core authenticates and lands moat” is the right split for a
post-Phase-3 world. It is falsifiable (Spark wipe loses no SIL plans if RunStore/ports hold;
Spark never stores intent).

### What survives

| Subsystem | Verdict | Why |
|---|---|---|
| L1 Analyzer | ✅ | Pure normalize; no Spark; buildable once SessionContext auth exists |
| L2 Intent taxonomy | ✅ | Data-only; hybrid classify is implementable |
| L3 Capability registry | ✅ | Declarative YAML + validator pattern proven elsewhere in SHINRAI |
| L4 Static recipes | ✅ | Compiler over YAML is standard; free-form DAGs correctly deferred |
| L5 Executor (concept) | ⚠ | Buildable only after state machine + idempotent node protocol |
| SparkClient | ⚠ | Buildable against public HTTP once consumer contract documented |
| ToolPort mint-only | ✅ | Aligns with existing moat; must not call approve |
| MemoryPort concept | ✅ | Adapters to existing stores; avoid SessionDB growth |
| RetrievalPort concept | ⚠ | Requires GBrain path before Spark cutover (OAD-P4-2) |
| Response Builder | ⚠ | Specified late; must move earlier for eval feasibility |
| Moat land in Core | ✅ | Must remain untouched |

### F1 — Nobody has ratified *which binary* is SIL

OAD-P4-5/6 undecided. Spec paths assume Python `projects/shinrai/intelligence`. That is a
recommendation, not a decision.

**Minimum change.** Build brief selects language + placement. No redesign.

### F2 — Three potential owners of “the turn”

Core chats, Hermes `/v1/runs`, SIL `/intel/v1/runs`. Without a strangler matrix, the turn is a
protocol with three writers (same class of bug as feasibility F1 on Spark session identity).

**Minimum change.** OAD-P4-1 + single-orchestrator-per-turn rule.

### F3 — Document set is not yet one spec

Design PROPOSED · Spec assumes frozen · Readiness says NO · Phase 3 §18 conflicts on “Phase 4”
meaning. An engineer starting Monday cannot tell which statement is current.

**Minimum change.** Ratify + supersession note; retire contradictions into archive pointers.

### Verdict on Part 1

Separation ✅ · Ownership ⚠ · Dec hygiene ❌ blocker · Maintainability ✅ once OADs close.

---

## Part 2 — Blockers (cannot execute as written)

### SIL-B-01 — No build brief / unratified OADs

**Severity: blocker.** Design §30 stop condition unmet.

**Why it cannot work.** Implementation choices fork immediately (language, topology, Hermes).

**Minimum change.** Publish ratified build brief answering OAD-P4-1…7 and D4–D6.

---

### SIL-B-02 — Core↔SIL auth undefined

**Severity: blocker (security).**

**Why it cannot work.** Fail-closed tenant/product across processes has no mechanism.

**Minimum change.** Specify service auth + claim-bound SessionContext (design amendment).

---

### SIL-B-03 — Run/Node state machine absent

**Severity: blocker.**

**Why it cannot work.** Resume, cancel, retry, and idempotency cannot be coded without illegal
guesses; crash consistency undefined (ARB SIL-BUG-04).

**Minimum change.** Normative state-machine appendix for Run/Node/Cancel/Retry/Tool-mint.

---

### SIL-B-04 — Spark cancel/idempotency consumer contract absent

**Severity: blocker for M5 DoD.**

**Why it cannot work.** “Cancel stops work” and “reuse idempotency key” are not implementable
against an unspecified public API without reading Spark source (frozen-boundary pressure).

**Minimum change.** Consumer-facing contract note; Spark code only if API gap via separate ticket.

---

### SIL-B-05 — Hermes strangler matrix absent

**Severity: blocker.**

**Why it cannot work.** Dual loops are a production certainty under partial rollout.

**Minimum change.** Per-route orchestrator ownership table; feature flags.

---

### SIL-B-06 — Response Builder / citation ladder not buildable before M9 as packaged

**Severity: blocker for M9 feasibility.**

**Why it cannot work.** Eval baselines for RAG/tool require L6 behaviour that milestones defer to M10.

**Minimum change.** Move L6 acceptance into M5/M6 (repackaging, not redesign).

---

### SIL-B-07 — RetrievalPort honesty not required at M5

**Severity: blocker for RAG recipes.**

**Why it cannot work.** `rag.hybrid_v1` without degrade flags violates design §15 as soon as peers fail.

**Minimum change.** M5 acceptance: GBrain RetrievalPort + honesty flags; OAD-P4-2 cutover later.

---

### SIL-B-08 — Event schema vs product FE protocol unspecified

**Severity: blocker for M5 public API.**

**Why it cannot work.** Shipping `/intel` events without FE contract produces dead UI or broken resume.

**Minimum change.** Versioned event envelope + FE mapping RFC (still Response Builder owned).

---

### SIL-B-09 — Deploy/gate topology unspecified

**Severity: blocker for M5 service and M10.**

**Why it cannot work.** “CPU product plane” without ports/health/order cannot be composed or gated.

**Minimum change.** Deployment appendix in build brief.

---

### SIL-B-10 — Design↔Spec contradictions (M2/M3 order, M5 stub vs real)

**Severity: blocker (process).**

**Why it cannot work.** Two “Definitions of Done” for the same milestone.

**Minimum change.** Align documents; single dependency DAG.

---

### SIL-B-11 — Programme name collision (Phase 3 §18 vs SIL Phase 4)

**Severity: blocker (governance).**

**Why it cannot work.** Completion reporting and dependency tracking become false.

**Minimum change.** Rename or formal supersession.

---

### SIL-B-12 — Mint byte-identity not specified for ToolPort

**Severity: blocker (moat correctness).**

**Why it cannot work.** Mint-from-model-args without hash check is a known SHINRAI failure class.

**Minimum change.** ToolPort mints only RunState-registered draft hashes (within approved ToolPort).

---

## Part 3 — Needs improvement (⚠), not blockers

| ID | Issue | Minimum change |
|---|---|---|
| SIL-W-01 | Metrics only at M10 | Skeleton at M5 |
| SIL-W-02 | Capability conflict predicates | M3 schema rules |
| SIL-W-03 | Recipe tool-loop mandatory ceilings in schema | M4 schema fields |
| SIL-W-04 | Import-linter contracts for `sil` | Add to spec test policy |
| SIL-W-05 | Performance memoization tests | Executor acceptance |
| SIL-W-06 | Threat-model appendix depth | Expand §24 into checklist |
| SIL-W-07 | First product caller unnamed | Build brief flag |
| SIL-W-08 | Traceability matrix design→tests | Phase 3 style appendix |

---

## Part 4 — Approved as specified (✅)

| Item | Note |
|---|---|
| Spark black-box constraint | Executable as policy + M10 diff gate |
| Intent anti-digest rule | Enforceable in code review + tests |
| Static recipe catalogue approach | Feasible |
| Capability YAML registry approach | Feasible |
| Alias ModelRouter (no GGUF paths) | Feasible |
| Moat land remains Core | Feasible and required |
| Product OCR vs Spark OCR separation (law) | Feasible once D5 ratified |
| Port-based Memory/Retrieval/Tools | Feasible adapters |
| Parallel M6/M7/M8 after M5 interfaces | Feasible |
| Free-form DAG deferral until post-M9 | Feasible and correct |

---

## Part 5 — Platform facts that do *not* block SIL (withdrawn worries)

| Worry | Disposition |
|---|---|
| SIL must reimplement GBrain fusion | **Withdrawn** — design keeps fusion in GBrain |
| SIL must edit Spark admission | **Withdrawn** — forbidden; honour 429 |
| SIL must replace Hermes on day one | **Withdrawn** — strangler is the design recommendation |
| Unlimited-OCR must move into Spark OCR kind | **Withdrawn** — explicitly separated |

---

## Part 6 — Final verdict

| | |
|---|---|
| Architecture direction | **Sound (~70 % unchanged)** |
| Ready to write M1 code? | **No** |
| Blockers to close | **SIL-B-01 … SIL-B-12** |
| Redesign SIL? | **No** |
| Invent subsystems? | **No** |
| After blockers | Proceed M1→M10 per aligned spec; hostile bugs SIL-BUG-* tracked to closure |

Consolidated tracking:
[sil-phase4-consolidated-issues-2026-08-02.md](sil-phase4-consolidated-issues-2026-08-02.md).
