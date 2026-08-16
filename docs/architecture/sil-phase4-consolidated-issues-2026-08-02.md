---
title: SIL Phase 4 — consolidated review issues
description: >-
  Cross-comparison of SIL gap analysis, hostile ARB, and feasibility review, plus a single
  prioritized issue list (historical pre-build). Programme later closed under exit ARB Decision B.
  No redesign. No code.
date: 2026-08-02
last_updated: 2026-08-02
---

# SIL Phase 4 — consolidated review issues

!!! success "Superseded as programme gate (2026-08-02)"
    Pre-build consolidated verdict **NOT READY** is **historical**. Phase 4 closed under
    [exit ARB Decision B](sil-phase4-exit-arb-2026-08-02.md). Open residual themes map to
    [spark-future-roadmap-2026-08-02](../implementation/spark-future-roadmap-2026-08-02.md)
    (esp. P5-C1…C7). Keep this file for issue ID history.

| Field | Value |
|---|---|
| Date | 2026-08-02 |
| Sources | [Gap](sil-architecture-review-2026-08-02.md) · [ARB](sil-architecture-review-board-2026-08-02.md) · [Feasibility](sil-implementation-feasibility-review-2026-08-02.md) · [Readiness audit](../implementation/phase4_readiness_audit.md) |
| Historical verdict | **NOT READY** for implementation (pre-build) |
| Current programme status | **CLOSED — exit ARB Decision B** |
| Redesign SIL? | **No** |
| New subsystems? | **No** |

---

# 1. Compare findings across the three reviews

## 1.1 Questions each review asked

| Review | Question | Verdict |
|---|---|---|
| Gap analysis | What is missing before code? | No-go — 18 P0 gaps |
| Hostile ARB | What is wrong / what breaks in production? | **NOT APPROVED** — 8 Critical bugs |
| Feasibility | Can it execute as written without inventing architecture? | **NOT APPROVED TO BUILD** — 12 blockers · ~70% architecture survives |

## 1.2 Agreement (all three)

These appear in every review as blocking:

| Theme | Gap | ARB | Feasibility |
|---|---|---|---|
| No build brief / unratified OADs | SIL-G-01 | SIL-BUG-01 | SIL-B-01 |
| Core↔SIL auth | SIL-G-03 | SIL-BUG-05 | SIL-B-02 |
| Hermes dual orchestrator | SIL-G-04 | SIL-BUG-02 | SIL-B-05 |
| Missing Run/Node lifecycle SM | SIL-G-05 | SIL-BUG-04 (crash) | SIL-B-03 |
| Spark cancel/idempotency contract | SIL-G-07 | SIL-BUG-07 | SIL-B-04 |
| Phase 3 vs SIL “Phase 4” naming | SIL-G-02 | SIL-BUG-08 | SIL-B-11 |
| RunStore vs local-first | SIL-G-10 | SIL-BUG-03 | (covered under B-01/topology) |
| Response Builder late | SIL-G-08 | SIL-BUG-09 | SIL-B-06 |
| Retrieval honesty late | SIL-G-09 | SIL-BUG-10 | SIL-B-07 |
| Deploy/gate topology | SIL-G-11 | (implied) | SIL-B-09 |
| Design↔Spec contradictions | SIL-G-14 | SIL-BUG-12/13 | SIL-B-10 |
| Mint byte-identity | (readiness) | SIL-BUG-06 | SIL-B-12 |
| Event/FE protocol | SIL-G-06 | SIL-BUG-15 | SIL-B-08 |

## 1.3 Unique emphasis by review

| Review | Unique contribution |
|---|---|
| Gap | Ownership RACI (SIL-G-12), import graph clarity, traceability matrix, metrics-early, architecture test policy |
| ARB | Hostile scenarios: crash dual-write Spark↔RunStore, SessionContext forgery, unbounded tool loop, GBrain dual-embed cutover, FE union collision |
| Feasibility | “~70% survives”; withdraws false worries (SIL must not reimplement fusion / edit admission / replace Hermes day one); platform-executable minimum changes |

## 1.4 What survived all three (do not “fix”)

| Surviving claim | Why reviews agree it stands |
|---|---|
| Spark is a black box | Protects Phase 3; falsifiable; no SIL law requires internals |
| Moat land outside SIL | Sacred; ToolPort mint-only is correct shape |
| Static recipes before free-form DAGs | Right risk posture; OAD-P4-4 |
| Intent must not select digests | Alias ModelRouter is sufficient |
| Ports (Spark/Retrieval/Memory/Tools/RunStore) | Right strangler seams; desktop-movable later |
| Product OCR ≠ Spark OCR **as a law** | Correct; only ratification/enforcement is missing |
| Layering L1→L6 | Separation of planning vs execution is sound |

## 1.5 Severity roll-up (consolidated unique issues)

| Severity | Count (consolidated IDs below) |
|---|---|
| Critical | 12 |
| High | 14 |
| Medium | 10 |
| Low | 4 |

---

# 2. Consolidated issue list

Stable IDs: `SIL-ISSUE-###`. Cross-refs to gap/ARB/feasibility IDs included in Category.

---

## Critical

### SIL-ISSUE-001

| | |
|---|---|
| **ID** | SIL-ISSUE-001 |
| **Severity** | Critical |
| **Category** | Process authority / Gap SIL-G-01 / ARB SIL-BUG-01 / Feas SIL-B-01 |
| **Problem** | Phase 4 design is PROPOSED; no Build Brief; OADs unratified; spec over-claims freeze. |
| **Production scenario** | Parallel implementations of Python SIL vs TS-in-Core diverge; M5 never integrates. |
| **Impact** | Programme thrash; no exit gate. |
| **Root cause** | Design §30 gate not executed. |
| **Recommended architectural fix** | Ratify OAD-P4-1…7 + D4–D6; publish build brief; then flip design status. |
| **Breaking change?** | No |
| **Milestone affected** | All (blocks M1) |

### SIL-ISSUE-002

| | |
|---|---|
| **ID** | SIL-ISSUE-002 |
| **Severity** | Critical |
| **Category** | Ownership / ARB SIL-BUG-02 / Feas SIL-B-05 / Gap SIL-G-04 |
| **Problem** | Hermes and SIL can both orchestrate the same user turn. |
| **Production scenario** | Dual SSE journals; double mint; split SessionDB vs MemoryPort. |
| **Impact** | Data corruption class; moat ambiguity; TRUST split. |
| **Root cause** | OAD-P4-1 undecided; no strangler matrix. |
| **Recommended architectural fix** | One orchestrator per turn; recipe/route ownership table; feature flags. |
| **Breaking change?** | Behavioural vs Hermes-only (intentional strangler) |
| **Milestone affected** | M5, M7, M8, M10 |

### SIL-ISSUE-003

| | |
|---|---|
| **ID** | SIL-ISSUE-003 |
| **Severity** | Critical |
| **Category** | Security / ARB SIL-BUG-05 / Feas SIL-B-02 / Gap SIL-G-03 |
| **Problem** | Core→SIL SessionContext authN/Z unspecified. |
| **Production scenario** | Forged tenant/product on `/intel/v1/runs`. |
| **Impact** | Cross-tenant retrieval/mint — Edu⊥Corp breach class. |
| **Root cause** | Trust boundary underspecified at L0→L1. |
| **Recommended architectural fix** | Service auth; claim-bound SessionContext; reject body≠token. |
| **Breaking change?** | No |
| **Milestone affected** | M1, M5, M10 |

### SIL-ISSUE-004

| | |
|---|---|
| **ID** | SIL-ISSUE-004 |
| **Severity** | Critical |
| **Category** | Lifecycle / Gap SIL-G-05 / Feas SIL-B-03 / ARB SIL-BUG-04 |
| **Problem** | No Run/Node/Cancel/Retry/Tool-mint state machines; crash between Spark success and RunStore commit undefined. |
| **Production scenario** | Kill -9 after embed; retry duplicates GPU work or skips retrieval silently. |
| **Impact** | Non-reproducible RAG; admission storms; stuck runs. |
| **Root cause** | Lifecycle analysis never written into design. |
| **Recommended architectural fix** | Normative SM appendix + durable idempotency_key before Spark call + ordered commit. |
| **Breaking change?** | No (additive semantics) |
| **Milestone affected** | M5, M10 |

### SIL-ISSUE-005

| | |
|---|---|
| **ID** | SIL-ISSUE-005 |
| **Severity** | Critical |
| **Category** | Interface / Gap SIL-G-07 / ARB SIL-BUG-07 / Feas SIL-B-04 |
| **Problem** | Spark cancel/idempotency/stream consumer contract not in Phase 4 docs. |
| **Production scenario** | Tab close; SSE dies; generate continues on H200. |
| **Impact** | GPU leak; M5 cancel DoD unverifiable without Spark source diving. |
| **Root cause** | Assumed Phase 3 ABI CancelToken equals documented public client API. |
| **Recommended architectural fix** | Consumer contract note; separate Spark ticket only if API gap. |
| **Breaking change?** | No for SIL; Spark only if API change needed |
| **Milestone affected** | M5, M10 |

### SIL-ISSUE-006

| | |
|---|---|
| **ID** | SIL-ISSUE-006 |
| **Severity** | Critical |
| **Category** | Privacy / Stateless / ARB SIL-BUG-03 / Gap SIL-G-10 |
| **Problem** | Durable product-local RunStore conflicts with desktop-owns-state without explicit exception. |
| **Production scenario** | SIL accumulates run/prompt residue on appliance disk outside Phase 3 auditor scope. |
| **Impact** | Privacy regression; third history store. |
| **Root cause** | Transitional topology without documented exception + portability gate. |
| **Recommended architectural fix** | Build brief exception; RunStore behind port; no prompt bodies by default; desktop-movable acceptance. |
| **Breaking change?** | No |
| **Milestone affected** | M5, M8, M10 |

### SIL-ISSUE-007

| | |
|---|---|
| **ID** | SIL-ISSUE-007 |
| **Severity** | Critical |
| **Category** | Moat / ARB SIL-BUG-06 / Feas SIL-B-12 |
| **Problem** | ToolPort mint lacks byte-identity to RunState draft artifact. |
| **Production scenario** | Model drifts email body between display and mint; moat seals wrong bytes. |
| **Impact** | Audit/TRUST failure. |
| **Root cause** | Mint-from-model-args without hash compare (known class). |
| **Recommended architectural fix** | Mint only registered draft hash via ToolPort; no ApprovalActionKind widen. |
| **Breaking change?** | Yes vs loose mint paths (intentional) |
| **Milestone affected** | M7, M10 |

### SIL-ISSUE-008

| | |
|---|---|
| **ID** | SIL-ISSUE-008 |
| **Severity** | Critical |
| **Category** | Governance / Gap SIL-G-02 / ARB SIL-BUG-08 / Feas SIL-B-11 |
| **Problem** | Phase 3 §18 “Phase 4” ≠ SIL Phase 4; no supersession. |
| **Production scenario** | “Phase 4 complete” declared while desktop/MCP/speech remain. |
| **Impact** | Abandoned deferred architecture; false programme status. |
| **Root cause** | Programme naming collision. |
| **Recommended architectural fix** | Rename SIL (Phase 4-SIL) or amend Phase 3 §18. |
| **Breaking change?** | Documentation |
| **Milestone affected** | Programme / M10 |

### SIL-ISSUE-009

| | |
|---|---|
| **ID** | SIL-ISSUE-009 |
| **Severity** | Critical |
| **Category** | Packaging / Gap SIL-G-08 / ARB SIL-BUG-09 / Feas SIL-B-06 |
| **Problem** | Response Builder + citation ladder deferred to M10; M9 needs them. |
| **Production scenario** | Eval “passes” ungrounded answers. |
| **Impact** | False TRUST; API churn. |
| **Root cause** | L6 not milestone-owned early. |
| **Recommended architectural fix** | Freeze L6 acceptance in M5/M6 (repackaging only). |
| **Breaking change?** | No |
| **Milestone affected** | M5, M6, M9, M10 |

### SIL-ISSUE-010

| | |
|---|---|
| **ID** | SIL-ISSUE-010 |
| **Severity** | Critical |
| **Category** | Retrieval / Gap SIL-G-09 / ARB SIL-BUG-10 / Feas SIL-B-07 |
| **Problem** | RetrievalPort with honesty flags not required until M10. |
| **Production scenario** | Dense down; confident answer without `dense_used=false`. |
| **Impact** | Honesty doctrine break. |
| **Root cause** | Late retrieval ownership. |
| **Recommended architectural fix** | M5: GBrain RetrievalPort + flags; OAD-P4-2 cutover later. |
| **Breaking change?** | No |
| **Milestone affected** | M5, M9, M10 |

### SIL-ISSUE-011

| | |
|---|---|
| **ID** | SIL-ISSUE-011 |
| **Severity** | Critical |
| **Category** | DTO/Events / Gap SIL-G-06 / ARB SIL-BUG-15 / Feas SIL-B-08 |
| **Problem** | No schema_version/trace envelope; SilEvents vs product FE union undefined. |
| **Production scenario** | FE ignores intel events; resume broken; schema drift silent. |
| **Impact** | Dead UI; undebuggable runs. |
| **Root cause** | “Illustrative” events never normalized. |
| **Recommended architectural fix** | Versioned `/intel` envelope + FE mapping before M5 public API. |
| **Breaking change?** | Possibly vs ad-hoc event guesses |
| **Milestone affected** | M5, M10 |

### SIL-ISSUE-012

| | |
|---|---|
| **ID** | SIL-ISSUE-012 |
| **Severity** | Critical |
| **Category** | Deployment / Gap SIL-G-11 / Feas SIL-B-09 |
| **Problem** | SIL ports/health/startup/H200 dual-plane gate topology missing. |
| **Production scenario** | Exit gate improvised; wrong process plane; flaky hardware proof. |
| **Impact** | Cannot close M10 credibly. |
| **Root cause** | Deploy appendix never written. |
| **Recommended architectural fix** | Build brief deployment + gate runbook. |
| **Breaking change?** | No |
| **Milestone affected** | M5, M10 |

---

## High

### SIL-ISSUE-013

| | |
|---|---|
| **ID** | SIL-ISSUE-013 |
| **Severity** | High |
| **Category** | Transport / Gap SIL-G-13 / OAD-P4-7 |
| **Problem** | SSE transitional vs GPU OS native gRPC unresolved. |
| **Production scenario** | Cancel unreliable on SSE; GPU leak under tab close. |
| **Impact** | Same class as SIL-ISSUE-005 under wrong transport. |
| **Root cause** | OAD-P4-7 open. |
| **Recommended architectural fix** | Ratify; if SSE-first, document cancel SLA + gRPC deadline. |
| **Breaking change?** | API if dual support added later |
| **Milestone affected** | M5, M10 |

### SIL-ISSUE-014

| | |
|---|---|
| **ID** | SIL-ISSUE-014 |
| **Severity** | High |
| **Category** | Doc consistency / Gap SIL-G-14 / ARB SIL-BUG-12 / Feas SIL-B-10 |
| **Problem** | Design M5 “SparkClient stub” vs Spec “real SparkClient”. |
| **Production scenario** | M5 green with mocks only; first live call at M10 fails. |
| **Impact** | Late integration shock. |
| **Root cause** | Design/spec drift. |
| **Recommended architectural fix** | One normative M5 statement (real client + CI mocks). |
| **Breaking change?** | Doc only |
| **Milestone affected** | M5 |

### SIL-ISSUE-015

| | |
|---|---|
| **ID** | SIL-ISSUE-015 |
| **Severity** | High |
| **Category** | Doc consistency / ARB SIL-BUG-13 / Feas SIL-B-10 |
| **Problem** | Design M3-before-M2 vs Spec M2→M3. |
| **Production scenario** | Capability maps rewritten when Intent enum moves. |
| **Impact** | Rework; unstable recipes. |
| **Root cause** | Inconsistent dependency graphs. |
| **Recommended architectural fix** | Single DAG: Intent freeze → Capability planner. |
| **Breaking change?** | Doc only |
| **Milestone affected** | M2, M3 |

### SIL-ISSUE-016

| | |
|---|---|
| **ID** | SIL-ISSUE-016 |
| **Severity** | High |
| **Category** | OCR / ARB SIL-BUG-11 / D5 / OAD-P4-3 |
| **Problem** | D5 Proposed; Spark OCR can leak into product recipes. |
| **Production scenario** | Scan path uses encoder OCR; bad text; weak citations. |
| **Impact** | Product quality / TRUST. |
| **Root cause** | Unratified OCR policy. |
| **Recommended architectural fix** | Ratify D5; forbid `spark.ocr` in product recipes until real OCR manifest. |
| **Breaking change?** | No if defaults already product.ocr |
| **Milestone affected** | M3, M4, M10 |

### SIL-ISSUE-017

| | |
|---|---|
| **ID** | SIL-ISSUE-017 |
| **Severity** | High |
| **Category** | Retrieval cutover / ARB SIL-BUG-14 / OAD-P4-2 |
| **Problem** | Dual embed paths without per-run single backend fencing. |
| **Production scenario** | GBrain `:8220` + SIL Spark embed same query; divergent vectors. |
| **Impact** | Wasted GPU; irreproducible retrieval. |
| **Root cause** | Cutover underspecified. |
| **Recommended architectural fix** | One backend per run; global flag; parity gate. |
| **Breaking change?** | No |
| **Milestone affected** | M5, M9, M10 |

### SIL-ISSUE-018

| | |
|---|---|
| **ID** | SIL-ISSUE-018 |
| **Severity** | High |
| **Category** | Budgets / ARB SIL-BUG-16 / Gap SIL-G-16 |
| **Problem** | `agent.tool_loop_v1` ceilings not mandatory in recipe schema. |
| **Production scenario** | Infinite tool loop pins genius. |
| **Impact** | Availability loss. |
| **Root cause** | Budget intent without schema enforcement. |
| **Recommended architectural fix** | Required max steps/tokens/wall-clock in recipe schema; Executor enforces. |
| **Breaking change?** | No |
| **Milestone affected** | M4, M5, M7 |

### SIL-ISSUE-019

| | |
|---|---|
| **ID** | SIL-ISSUE-019 |
| **Severity** | High |
| **Category** | Layering / ARB SIL-BUG-17 / Gap SIL-G import |
| **Problem** | Import rule wording contradicts multi-port reality. |
| **Production scenario** | Illegal Spark imports or blocked legitimate ports. |
| **Impact** | Boundary erosion or false CI. |
| **Root cause** | Ambiguous normative sentence. |
| **Recommended architectural fix** | Explicit allowlist import graph + import-linter. |
| **Breaking change?** | No |
| **Milestone affected** | All code milestones |

### SIL-ISSUE-020

| | |
|---|---|
| **ID** | SIL-ISSUE-020 |
| **Severity** | High |
| **Category** | Ownership / Gap SIL-G-12 |
| **Problem** | No RACI across Spark/Brain/BE/Intelligence/Desktop/Ingest/Factory/Agents/Hermes/Memory. |
| **Production scenario** | Factory orch and SIL both claim workflows; ingest OCR timeouts unclear. |
| **Impact** | Duplicate ownership; orphan modules. |
| **Root cause** | Partial §0.3 table. |
| **Recommended architectural fix** | Build brief Own/Call/Forbid matrix. |
| **Breaking change?** | No |
| **Milestone affected** | All |

### SIL-ISSUE-021

| | |
|---|---|
| **ID** | SIL-ISSUE-021 |
| **Severity** | High |
| **Category** | Integration / Gap SIL-G-20 / ARB SIL-BUG-23 |
| **Problem** | No first production caller for `/intel`. |
| **Production scenario** | SIL ships unused; product remains Hermes-only. |
| **Impact** | Dead programme slice. |
| **Root cause** | Strangler entry unspecified. |
| **Recommended architectural fix** | Feature-flagged Core caller (e.g. RAG-only) in build brief. |
| **Breaking change?** | No |
| **Milestone affected** | M5, M10 |

### SIL-ISSUE-022

| | |
|---|---|
| **ID** | SIL-ISSUE-022 |
| **Severity** | High |
| **Category** | Security / Gap SIL-G-19 |
| **Problem** | Threat model for prompt/tool/retrieval isolation thin beyond fences. |
| **Production scenario** | Recipe params override product; retrieved text jailbreaks tool allowlist. |
| **Impact** | Policy bypass. |
| **Root cause** | §24 lists principles without SIL-specific threat model. |
| **Recommended architectural fix** | Threat-model appendix; forbid recipe override of tenant/product. |
| **Breaking change?** | No |
| **Milestone affected** | M4, M6, M7 |

### SIL-ISSUE-023

| | |
|---|---|
| **ID** | SIL-ISSUE-023 |
| **Severity** | High |
| **Category** | Testing / Gap SIL-G-18 |
| **Problem** | No architecture/import/mutation/race test policy for SIL. |
| **Production scenario** | Layering regressions land unnoticed until M10. |
| **Impact** | Boundary rot. |
| **Root cause** | Spec unit-test bias vs Spark Phase 1 discipline. |
| **Recommended architectural fix** | Mandate import-linter + moat mutation + cancel race tests. |
| **Breaking change?** | No |
| **Milestone affected** | M1+ |

### SIL-ISSUE-024

| | |
|---|---|
| **ID** | SIL-ISSUE-024 |
| **Severity** | High |
| **Category** | Traceability / Gap SIL-G-22 |
| **Problem** | No design-section → acceptance-test ID matrix. |
| **Production scenario** | Milestone “DoD” green while design laws untested. |
| **Impact** | False completion. |
| **Root cause** | Spec lists tests without traceability. |
| **Recommended architectural fix** | Phase-3-style traceability appendix. |
| **Breaking change?** | No |
| **Milestone affected** | All |

### SIL-ISSUE-025

| | |
|---|---|
| **ID** | SIL-ISSUE-025 |
| **Severity** | High |
| **Category** | Phase 3 compatibility / consumer checklist |
| **Problem** | No inventory proving Phase 3 public `/v1/*` suffices for SIL assumptions. |
| **Production scenario** | Mid-M5 discovery that cancel API shape differs → pressure to edit Spark. |
| **Impact** | Frozen boundary violation risk. |
| **Root cause** | Compatibility assumed, not checked. |
| **Recommended architectural fix** | Consumer checklist before M5; gaps → separate Spark ticket. |
| **Breaking change?** | No |
| **Milestone affected** | M5 |

### SIL-ISSUE-026

| | |
|---|---|
| **ID** | SIL-ISSUE-026 |
| **Severity** | High |
| **Category** | Errors / Gap SIL-G-17 / ARB SIL-BUG-19 |
| **Problem** | No normative error catalogue (retryable vs fail-closed). |
| **Production scenario** | Auth error fail-soft → cross-tenant attempt continues. |
| **Impact** | Security/UX inconsistency. |
| **Root cause** | Behaviour tables without typed errors. |
| **Recommended architectural fix** | Error appendix before M5. |
| **Breaking change?** | No |
| **Milestone affected** | M1, M5 |

---

## Medium

### SIL-ISSUE-027

| | |
|---|---|
| **ID** | SIL-ISSUE-027 |
| **Severity** | Medium |
| **Category** | Observability / Gap SIL-G-21 / ARB SIL-BUG-18 |
| **Problem** | MetricsPort only at M10. |
| **Production scenario** | Blind M5–M9 on H200. |
| **Impact** | Slow debug; weak exit evidence. |
| **Root cause** | Observability packaging. |
| **Recommended architectural fix** | Metrics skeleton at M5. |
| **Breaking change?** | No |
| **Milestone affected** | M5, M10 |

### SIL-ISSUE-028

| | |
|---|---|
| **ID** | SIL-ISSUE-028 |
| **Severity** | Medium |
| **Category** | Capabilities / Gap SIL-G-15 / ARB SIL-BUG-20 |
| **Problem** | No conflict predicates for mutually exclusive capabilities. |
| **Production scenario** | Both OCR caps in one plan. |
| **Impact** | Nondeterministic execution. |
| **Root cause** | degrade_to without conflicts. |
| **Recommended architectural fix** | Registry conflict rules. |
| **Breaking change?** | No |
| **Milestone affected** | M3, M4 |

### SIL-ISSUE-029

| | |
|---|---|
| **ID** | SIL-ISSUE-029 |
| **Severity** | Medium |
| **Category** | Performance / ARB SIL-BUG-21 / Gap SIL-G-23 |
| **Problem** | Embed/context memoization unowned. |
| **Production scenario** | Multi-doc map re-embeds same query N times. |
| **Impact** | Admission shed; latency. |
| **Root cause** | §25 goals without acceptance. |
| **Recommended architectural fix** | Per-run memo in Executor + tests. |
| **Breaking change?** | No |
| **Milestone affected** | M5, M6 |

### SIL-ISSUE-030

| | |
|---|---|
| **ID** | SIL-ISSUE-030 |
| **Severity** | Medium |
| **Category** | Memory / ARB SIL-BUG-22 |
| **Problem** | Semantic memory can be mixed into citation evidence unmarked. |
| **Production scenario** | False `[n]` citations. |
| **Impact** | TRUST lie. |
| **Root cause** | Lane separation law without validator. |
| **Recommended architectural fix** | Context Builder rejects unlabeled semantic-as-evidence. |
| **Breaking change?** | No |
| **Milestone affected** | M6, M8 |

### SIL-ISSUE-031

| | |
|---|---|
| **ID** | SIL-ISSUE-031 |
| **Severity** | Medium |
| **Category** | Recipes / Gap SIL-G-16 |
| **Problem** | Recipe versioning/cycle/unreachable validation under-specified. |
| **Production scenario** | Cyclic recipe ships; executor hangs. |
| **Impact** | Availability. |
| **Root cause** | Schema incomplete. |
| **Recommended architectural fix** | Validator checklist at compile time. |
| **Breaking change?** | No |
| **Milestone affected** | M4 |

### SIL-ISSUE-032

| | |
|---|---|
| **ID** | SIL-ISSUE-032 |
| **Severity** | Medium |
| **Category** | DTO |
| **Problem** | Immutability stated for AnalyzedRequest; no schema_version on internal DTOs beyond events. |
| **Production scenario** | Rolling upgrade SIL instances disagree on CapabilityPlan shape. |
| **Impact** | Partial-fleet skew. |
| **Root cause** | Versioning not end-to-end. |
| **Recommended architectural fix** | schema_version on cross-process DTOs. |
| **Breaking change?** | Additive |
| **Milestone affected** | M1+ |

### SIL-ISSUE-033

| | |
|---|---|
| **ID** | SIL-ISSUE-033 |
| **Severity** | Medium |
| **Category** | Replay safety |
| **Problem** | Mid-stream generate retry policy (no auto-retry) lacks client resume protocol detail. |
| **Production scenario** | Stream dies mid-token; user retries whole RAG DAG expensively. |
| **Impact** | Cost/latency. |
| **Root cause** | §14 table without resume API. |
| **Recommended architectural fix** | Document resume/replan rules in SM appendix. |
| **Breaking change?** | No |
| **Milestone affected** | M5, M10 |

### SIL-ISSUE-034

| | |
|---|---|
| **ID** | SIL-ISSUE-034 |
| **Severity** | Medium |
| **Category** | Factory boundary |
| **Problem** | Factory orchestration vs SIL recipes ownership unspecified. |
| **Production scenario** | Two planners for manufacturing turns. |
| **Impact** | Duplicate control planes. |
| **Root cause** | RACI gap. |
| **Recommended architectural fix** | Explicit “Factory out of SIL v1 scope” in build brief (unless ARB expands). |
| **Breaking change?** | No |
| **Milestone affected** | Programme |

### SIL-ISSUE-035

| | |
|---|---|
| **ID** | SIL-ISSUE-035 |
| **Severity** | Medium |
| **Category** | Ingest / product.ocr |
| **Problem** | product.ocr node timeouts/cancel vs Unlimited-OCR not specified. |
| **Production scenario** | Hung OCR holds SIL run forever. |
| **Impact** | Stuck runs. |
| **Root cause** | Node timeout policy incomplete for non-Spark ops. |
| **Recommended architectural fix** | Per-op timeout in recipe/handler policy (design §13 class). |
| **Breaking change?** | No |
| **Milestone affected** | M5, M10 |

### SIL-ISSUE-036

| | |
|---|---|
| **ID** | SIL-ISSUE-036 |
| **Severity** | Medium |
| **Category** | Classifier cache |
| **Problem** | Optional classifier cache lacks tenant non-bleed test requirement. |
| **Production scenario** | Cache key omits tenant → cross-tenant intent leak. |
| **Impact** | Isolation bug. |
| **Root cause** | §22 mention without acceptance. |
| **Recommended architectural fix** | Forbid shared cache across tenant/product or key by ns. |
| **Breaking change?** | No |
| **Milestone affected** | M2 |

---

## Low

### SIL-ISSUE-037

| | |
|---|---|
| **ID** | SIL-ISSUE-037 |
| **Severity** | Low |
| **Category** | Naming / ARB SIL-BUG-24 |
| **Problem** | WorkflowEngine name absent; Planner+Executor only. |
| **Production scenario** | Checklist confusion. |
| **Impact** | Doc drift. |
| **Root cause** | Naming. |
| **Recommended architectural fix** | Document façade alias. |
| **Breaking change?** | No |
| **Milestone affected** | Docs / M4–M5 |

### SIL-ISSUE-038

| | |
|---|---|
| **ID** | SIL-ISSUE-038 |
| **Severity** | Low |
| **Category** | Docs / ARB SIL-BUG-25 |
| **Problem** | Exit script path listed in two places. |
| **Production scenario** | Wrong script run. |
| **Impact** | Gate confusion. |
| **Root cause** | Spec ambiguity. |
| **Recommended architectural fix** | Single canonical path. |
| **Breaking change?** | No |
| **Milestone affected** | M10 |

### SIL-ISSUE-039

| | |
|---|---|
| **ID** | SIL-ISSUE-039 |
| **Severity** | Low |
| **Category** | Docs / ARB SIL-BUG-26 |
| **Problem** | Progress ledger not created. |
| **Production scenario** | No place for H200 evidence. |
| **Impact** | Weak audit trail. |
| **Root cause** | Template deferred. |
| **Recommended architectural fix** | Create with build brief. |
| **Breaking change?** | No |
| **Milestone affected** | M10 |

### SIL-ISSUE-040

| | |
|---|---|
| **ID** | SIL-ISSUE-040 |
| **Severity** | Low |
| **Category** | Docs |
| **Problem** | Stale “illustrative” wording after ratification. |
| **Production scenario** | Implementers treat optional events as optional forever. |
| **Impact** | Incomplete FE. |
| **Root cause** | Design status language. |
| **Recommended architectural fix** | After ratification, mark event set normative. |
| **Breaking change?** | No |
| **Milestone affected** | Docs |

---

# 3. Implementation readiness determination

| Question | Answer |
|---|---|
| Is SIL architecture direction sound? | **Yes** (~70% survives unchanged) |
| Is SIL ready for implementation *exactly as Spark was gated before Phase 3*? | **No** |
| Must SIL be redesigned? | **No** |
| Must new subsystems be invented? | **No** |
| What must happen first? | Close **all Critical issues (001–012)** via ratified docs/OADs/contracts; then High doc gates **013–026** as listed; then M1 code |

## Required before M1 code (minimum set)

1. SIL-ISSUE-001 Build brief + OAD ratification  
2. SIL-ISSUE-002 Hermes strangler matrix  
3. SIL-ISSUE-003 Core↔SIL auth  
4. SIL-ISSUE-004 Lifecycle state machines + crash commit order  
5. SIL-ISSUE-005 Spark consumer cancel/idempotency contract  
6. SIL-ISSUE-006 RunStore transitional exception + portability  
7. SIL-ISSUE-007 Mint byte-identity rule  
8. SIL-ISSUE-008 Phase 3 / SIL naming supersession  
9. SIL-ISSUE-009 / 010 L6 + RetrievalPort acceptance pulled before M9  
10. SIL-ISSUE-011 Event envelope + FE mapping  
11. SIL-ISSUE-012 Deploy/gate topology  
12. SIL-ISSUE-014 / 015 Design↔Spec alignment  

---

# 4. Document index (Spark methodology parity)

| Spark precedent | SIL equivalent |
|---|---|
| `spark-architecture-review-2026-07-25.md` | `sil-architecture-review-2026-08-02.md` |
| `spark-desktop-review-board-2026-07-26.md` | `sil-architecture-review-board-2026-08-02.md` |
| `implementation-feasibility-review-2026-07-26.md` | `sil-implementation-feasibility-review-2026-08-02.md` |
| Consolidated tracking (this file) | `sil-phase4-consolidated-issues-2026-08-02.md` |

**STOP.** Reviews complete. No code. No SIL redesign. No new subsystems.
