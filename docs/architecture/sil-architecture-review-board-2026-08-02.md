---
title: Architecture Review Board — Shinrai Intelligence Layer (SIL)
description: >-
  Hostile pre-implementation review of Phase 4 SIL. Assumes crash, dual writers,
  schema skew, admission shed, and moat races. Does not redesign SIL.
date: 2026-08-02
last_updated: 2026-08-02
---

# Architecture Review Board — Shinrai Intelligence Layer (SIL)

!!! success "Superseded as programme gate (2026-08-02)"
    This document is the **hostile pre-build** board. Its **NOT APPROVED** verdict
    blocked *start of implementation* until OADs and build conditions closed.
    Phase 4 later **shipped** and closed under
    [exit ARB Decision B](sil-phase4-exit-arb-2026-08-02.md).
    Forward plan: [spark-future-roadmap-2026-08-02](../implementation/spark-future-roadmap-2026-08-02.md).
    Keep this file for BUG-* history; do **not** treat it as the current Phase 4 exit status.

!!! danger "Historical verdict: **NOT APPROVED** for implementation in then-current form"
    Critical bugs were concentrated in **process authority**, **dual control planes**,
    **missing state machines**, **unbound trust boundaries**, and **conflict with
    higher-authority local-first documents**. The SIL layering idea was not rejected;
    the programme was not buildable until P0 bugs closed as **document/OAD decisions**,
    not as new subsystems.

!!! abstract "Method"
    Adversarial. Correctness of the design is **not** assumed. Hostile production:
    process kill mid-node, dual Core+SIL writers, Spark 429 storms, GBrain degrade,
    post-mint approve races, schema skew between FE and `/intel` events, power loss
    after Spark success before RunStore commit.

    Gap analysis ([sil-architecture-review-2026-08-02](sil-architecture-review-2026-08-02.md))
    asked *what is missing*. This board asks *what is wrong and what breaks*.

| Field | Value |
|---|---|
| Review date | **2026-08-02** |
| Documents under review | Phase 4 design · Phase 4 implementation spec · Phase 3 design/progress · GPU OS · Stateless · readiness audit · SIL gap review |
| Stance | Hostile production |
| Findings | See sections below (BUG-*) |
| Relationship to gap review | Gaps not re-listed unless severity/scenario changes |

Priorities: **P0** blocks implementation · **P1** blocks exit/beta · **P2** post-GA polish.

---

## Robust (explicit)

Where the architecture resists breakage under hostile assumptions:

| Area | Why it resists |
|---|---|
| Spark black box | SIL cannot “helpfully” patch residency/admission; M10 forbids Spark diffs — blast radius contained |
| Moat land path | Approve remains Core; SIL mint-only removes SIL as a send authority if ToolPort is enforced |
| Alias routing | Digests stay Spark-side; SIL cannot hardcode GGUF paths if `test_no_digests` holds |
| Static recipes | Bounded graphs beat unbounded LLM planners for crash recovery (replay a known DAG) |
| Degraded honesty flags (as law) | Design requires surfacing `dense_used`/`rerank_used` — correct TRUST posture if implemented |

---

## Critical architectural bugs

---

### SIL-BUG-01 — Unratified PROPOSED design used as build authority

**Severity:** Critical · **Priority:** P0 · **Breaking change?** No (process)

**Problem.** Design is PROPOSED; §30 forbids code without OAD ratification + build brief. Spec freezes recommendations as “Global frozen assumptions.” No build brief exists.

**Production scenario.** Two engineers implement OAD-P4-5 differently (Python service vs TS-in-Core). Three months later neither package is complete; integration fails at M5.

**Impact.** Wasted implementation; irreversible layout thrash; exit gate impossible.

**Root cause.** Process gate in design never executed; spec over-claimed authority.

**Recommended architectural fix.** Ratify OADs + publish build brief; only then treat design as authoritative. No SIL redesign.

**Milestone affected:** All (blocks M1)

---

### SIL-BUG-02 — Dual orchestrators without fencing (Hermes + SIL)

**Severity:** Critical · **Priority:** P0 · **Breaking change?** Behavioural vs today’s Hermes-only turns (intentional strangler)

**Problem.** OAD-P4-1 unresolved. Spec forbids Hermes imports but does not fence which turns execute where. Design allows Hermes as tool-loop backend.

**Production scenario.** User sends RAG+email turn; Core still starts Hermes run while SIL also starts `rag.hybrid_v1` + later tool recipe → two SessionDB/MemoryPort writers; two mint attempts; FE shows interleaved SSE from two journals.

**Impact.** Split memory; double drafts; moat confusion; TRUST citations from one path, answer from another.

**Root cause.** Missing strangler matrix / single-writer rule for a turn.

**Recommended architectural fix.** Decide OAD-P4-1; normative: one turn → one orchestrator; recipe allowlist for SIL; Hermes paths explicitly excluded when SIL flag ON.

**Milestone affected:** M5, M7, M8, M10

---

### SIL-BUG-03 — RunStore durable on product plane vs local-first law

**Severity:** Critical · **Priority:** P0 · **Breaking change?** No if transitional + ported

**Problem.** GPU OS / Stateless: desktop owns permanent state. SIL RunStore is product-local durable. Phase 4 non-goals defer desktop migration. No retention/fencing of “server memory of the agent loop.”

**Production scenario.** Appliance wipe of product DB loses SIL run audit while Spark (correctly) has nothing; or SIL retains prompts/node outputs longer than privacy policy allows; auditor (Phase 3) does not cover SIL disk.

**Impact.** Privacy architecture regression; crash recovery invents a third history (chat_turns, SessionDB, SIL RunStore).

**Root cause.** Transitional topology without explicit exception and portability gate.

**Recommended architectural fix.** Build brief exception to GPU OS §11 with: RunStore behind port; no prompt bodies in durable store by default; movable to desktop without recipe change (design §26 already intends ports).

**Milestone affected:** M5, M8, M10

---

### SIL-BUG-04 — Crash between Spark success and RunStore commit

**Severity:** Critical · **Priority:** P0 · **Breaking change?** No (additive semantics)

**Problem.** No write-ahead / outbox / node idempotent replay contract for “Spark returned tokens/embeddings → SIL crashed before node_finished.”

**Production scenario.** `spark.embed` succeeds; process kill; retry without same idempotency key → duplicate embed under admission pressure; or mark node failed and skip → generate without retrieval (silent quality hole).

**Impact.** GPU waste; wrong RAG; non-reproducible runs.

**Root cause.** Missing lifecycle + dual-write ordering (Spark side effect vs SIL journal) — classic dual-writer bug.

**Recommended architectural fix.** Normative: node starts with durable `idempotency_key` + `running`; Spark calls reuse key; commit `node_finished` before dependents schedule; on crash resume from RunStore. Stay within Executor/RunStore — no new bus required if SQLite WAL + ordered writes specified.

**Milestone affected:** M5, M10

---

### SIL-BUG-05 — SessionContext forgeable across Core→SIL hop

**Severity:** Critical · **Priority:** P0 · **Breaking change?** No

**Problem.** Auth between Core and SIL unspecified. Tenant/product must not come from model; documents never say they cannot come from an unauthenticated HTTP body to SIL.

**Production scenario.** Attacker on product network posts `/intel/v1/runs` with victim `tenant_id`/`product` if SIL trusts body SessionContext.

**Impact.** Cross-tenant retrieval / mint drafts — Edu⊥Corp breach class.

**Root cause.** Trust boundary underspecified at L0→L1.

**Recommended architectural fix.** SIL authenticates service caller; SessionContext bound to verified token claims; reject body tenant≠token tenant. Still Core owns user auth.

**Milestone affected:** M1, M5, M10

---

### SIL-BUG-06 — Mint draft without artifact/byte identity to recipe output

**Severity:** Critical · **Priority:** P0 · **Breaking change?** Possibly vs loose mint paths

**Problem.** Tool sequence: generate proposes tool → ToolPort mint. Design does not require mint args byte-identity to a SIL-held draft artifact (Meetings ARB taught this class of bug).

**Production scenario.** Model paraphrases email body between plan and mint; moat seals non-reviewed bytes; SIL RunState still shows earlier text.

**Impact.** Moat seals wrong content; audit failure.

**Root cause.** Missing byte-identity invariant at ToolPort mint boundary.

**Recommended architectural fix.** Within approved ToolPort: mint only from RunState-registered draft hash; reject drift. Do not widen ApprovalActionKind. Align with existing moat byte-parity doctrine.

**Milestone affected:** M7, M10

---

### SIL-BUG-07 — Cancel does not free GPU within one decode step (contract gap)

**Severity:** Critical · **Priority:** P0 · **Breaking change?** No if Spark already supports; else separate Spark ticket

**Problem.** Design goals match GPU OS cancel law; Phase 4 docs lack consumer cancel contract; OAD-P4-7 may leave SSE without real cancel propagation.

**Production scenario.** User closes tab; SIL SSE drops; Spark generate continues until completion; H200 admission starved.

**Impact.** Exact GPU leak GPU OS warned about.

**Root cause.** Transport + cancel contract incomplete.

**Recommended architectural fix.** Ratify transport; specify SIL cancel → Spark cancel API; test under disconnect. If Spark public API insufficient, **separate** Spark change — not silent SIL milestone scope creep.

**Milestone affected:** M5, M10

---

### SIL-BUG-08 — Phase 3 “Phase 4” scope silently replaced

**Severity:** Critical · **Priority:** P0 · **Breaking change?** Documentation

**Problem.** Phase 3 §18 Phase 4 includes desktop-blocked MCP/agent/speech/retrieval-quality. SIL Phase 4 redefines the name without supersession.

**Production scenario.** Programme reports “Phase 4 complete” after SIL M10; desktop/MCP still absent; architecture revision tracking breaks.

**Impact.** Governance failure; deferred work abandoned.

**Root cause.** Programme naming collision.

**Recommended architectural fix.** Explicit rename or Phase 3 §18 amendment. No SIL redesign.

**Milestone affected:** Programme / M10 messaging

---

## High bugs

---

### SIL-BUG-09 — Response Builder late → citation lies at eval time

**Severity:** High · **P1** · **Breaking?** No

**Problem.** L6 complete only at M10; M9 baselines need grounded scoring.

**Scenario.** Eval marks RAG “pass” on raw generate text without citation ladder.

**Impact.** False TRUST confidence.

**Root cause.** Milestone packaging gap (also SIL-G-08).

**Fix.** Freeze Response Builder + citation ladder before M9 inside approved L6.

**Milestones:** M5–M6, M9, M10

---

### SIL-BUG-10 — Retrieval honesty flags optional until M10

**Severity:** High · **P1**

**Problem.** Degrade mode law exists; RetrievalPort production at M10; stub OK at M5.

**Scenario.** Embed down; recipe continues; FE shows confident answer without `dense_used=false`.

**Impact.** TRUST honesty regression (GBrain doctrine).

**Fix.** M5 RetrievalPort must emit degrade flags; M9 asserts them.

**Milestones:** M5, M9, M10

---

### SIL-BUG-11 — `spark_ocr` can enter product recipes while D5 Proposed

**Severity:** High · **P1**

**Problem.** D5/OAD-P4-3 unratified; encoder OCR ≠ product OCR.

**Scenario.** Misconfigured recipe uses Spark OCR for scans; citations invent bbox-less text.

**Impact.** Product quality / TRUST failure.

**Fix.** Ratify D5; product recipes forbid `spark.ocr` until real OCR manifest (design recommendation).

**Milestones:** M3, M4, M10

---

### SIL-BUG-12 — Design↔Spec contradiction on M5 SparkClient

**Severity:** High · **P1** · **Breaking?** Doc only

**Problem.** Design “stub” vs Spec “real.”

**Scenario.** M5 merged with mocks only; M10 first live Spark call fails under load.

**Fix.** One normative M5 statement: real client + CI mocks + optional live profile.

**Milestones:** M5

---

### SIL-BUG-13 — M2/M3 ordering contradiction

**Severity:** High · **P1**

**Problem.** Design M3-before-M2 vs Spec M2→M3.

**Scenario.** Capability planner ships against unstable Intent enum → recipe maps rewrite.

**Fix.** Single graph: Intent taxonomy freeze → Capability planner; YAML parallel after enum freeze.

**Milestones:** M2, M3

---

### SIL-BUG-14 — GBrain peer cutover without fencing (OAD-P4-2)

**Severity:** High · **P1**

**Problem.** Dual backend recommended; cutover timing open; risk of silent half-cutover.

**Scenario.** GBrain still hits `:8220` while SIL also Sparks embed for same query → duplicate GPU + divergent vectors if models differ.

**Fix.** RetrievalPort single backend per run; cutover flag global; parity gate before flip.

**Milestones:** M5, M9, M10

---

### SIL-BUG-15 — FE event union collision

**Severity:** High · **P1**

**Problem.** Illustrative SilEvents vs frozen product SSE protocol undocumented.

**Scenario.** FE reducer ignores `plan`/`node_*` or mis-handles unknown types; reconnect breaks.

**Fix.** Versioned `/intel` event namespace or additive protocol RFC before M5 public API.

**Milestones:** M5, M10

---

### SIL-BUG-16 — Unbounded tool-loop wrapper

**Severity:** High · **P1**

**Problem.** `agent.tool_loop_v1` budgets mentioned; recipe schema lacks mandatory max steps/tokens/wall-clock fields.

**Scenario.** Model loops tool calls; SIL respects weak defaults; genius residency pinned for hours.

**Fix.** Recipe schema requires ceilings; Executor enforces (design §8.2 / §14 already intend budgets).

**Milestones:** M4, M5, M7

---

### SIL-BUG-17 — Import rule misread → illegal coupling or false violations

**Severity:** High · **P1**

**Problem.** “sil → spark_client only” vs need for retrieval/tools/memory ports.

**Scenario.** Either Spark internals imported “just once,” or necessary ports blocked by confused lint.

**Fix.** Normative import graph in design amendment (gap SIL-G / readiness F-016).

**Milestones:** All code milestones

---

## Medium bugs

---

### SIL-BUG-18 — Metrics absent until exit gate

**Severity:** Medium · **P2→P1 recommended**

**Problem.** `sil_*` metrics specified; implemented M10.

**Scenario.** M5–M9 debugging blind on H200 contention.

**Fix.** MetricsPort skeleton at M5.

**Milestones:** M5, M10

---

### SIL-BUG-19 — No error catalogue → fail-soft/fail-closed drift

**Severity:** Medium · **P1**

**Problem.** Behaviour tables exist; typed errors do not.

**Scenario.** One handler fails soft on auth error (leak) while another fails closed.

**Fix.** Error catalogue with retryable + fail-closed class.

**Milestones:** M1, M5

---

### SIL-BUG-20 — Capability degrade graph without conflict predicates

**Severity:** Medium · **P1**

**Problem.** `degrade_to` validated for existence; mutual exclusion unspecified.

**Scenario.** Plan contains both OCR capabilities; executor nondeterministic.

**Fix.** Conflict rules in registry (M3).

**Milestones:** M3, M4

---

### SIL-BUG-21 — Duplicate embed/context under parallel map

**Severity:** Medium · **P2**

**Problem.** Design wants memoization; no ownership/tests.

**Scenario.** Multi-doc map embeds same query N times → admission shed.

**Fix.** Per-run memo table in Executor (approved component).

**Milestones:** M5, M6

---

### SIL-BUG-22 — Memory lane mix (semantic vs doc RAG)

**Severity:** Medium · **P1**

**Problem.** Design forbids mix without explicit nodes; no validator.

**Scenario.** Recipe author injects semantic facts into evidence blocks unmarked → false citations.

**Fix.** Context Builder rejects unlabeled semantic-as-evidence; recipes audited.

**Milestones:** M6, M8, M4

---

### SIL-BUG-23 — Orphan `/intel` with no product caller

**Severity:** Medium · **P1**

**Problem.** APIs defined; first caller unspecified.

**Scenario.** SIL “done” in isolation; production still Hermes-only.

**Fix.** Feature-flagged Core caller in build brief.

**Milestones:** M5, M10

---

## Low bugs

---

### SIL-BUG-24 — WorkflowEngine name drift

**Severity:** Low · **P2**

**Problem.** External checklists expect WorkflowEngine; design has Planner+Executor.

**Fix.** Document façade alias. No new subsystem.

**Milestones:** Docs / M4–M5

---

### SIL-BUG-25 — Exit script path ambiguity

**Severity:** Low · **P2**

**Fix.** Single canonical `scripts/ci_phase4_exit_gate.sh`.

**Milestones:** M10

---

### SIL-BUG-26 — Progress ledger not yet a gate artifact

**Severity:** Low · **P2**

**Fix.** Create progress template when build brief ships.

**Milestones:** M10

---

## Final verdict

| | |
|---|---|
| **Disposition** | **NOT APPROVED** for implementation |
| **Critical bugs** | SIL-BUG-01 … SIL-BUG-08 |
| **Must close before M1 code** | All Critical + auth/strangler/state machine/contracts from High that are P0-adjacent (09–11, 15–17 as doc gates) |
| **SIL redesign required?** | **No** |
| **New subsystems required?** | **No** — amendments, OADs, contracts, earlier acceptance ownership |

Next: [Feasibility](sil-implementation-feasibility-review-2026-08-02.md) ·
[Consolidated issues](sil-phase4-consolidated-issues-2026-08-02.md).
