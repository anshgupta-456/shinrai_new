---
title: Phase 4 Readiness Audit (ARB Engineering Review)
description: Pre-implementation Architecture Review Board audit. No code. No design rewrite. Readiness verdict only.
date: 2026-08-02
status: audit
authorities:
  - docs/implementation/spark-phase4-inference-orchestration-design.md
  - docs/implementation/spark-phase4-implementation-spec.md
  - docs/implementation/spark-runtime-phase3-design.md
  - docs/implementation/spark-phase3-progress.md
  - docs/architecture/spark-gpu-os.md
  - docs/architecture/spark-stateless-compute.md
---

# Phase 4 Readiness Audit

!!! success "Superseded as programme gate (2026-08-02)"
    This audit’s verdict **NO — do not begin Phase 4** is **historical** (pre-build).
    Phase 4 later shipped and closed under
    [exit ARB Decision B](../architecture/sil-phase4-exit-arb-2026-08-02.md).
    The missing **Build Brief** was **waived / replaced** by that exit ARB §2
    (as-built OADs) plus [spark-phase4-progress](spark-phase4-progress.md).
    Forward plan: [spark-future-roadmap-2026-08-02](spark-future-roadmap-2026-08-02.md).

| Field | Value |
|---|---|
| Review type | Architecture Review Board — engineering readiness only |
| Date | 2026-08-02 |
| Historical verdict | **NO — do not begin Phase 4 implementation** |
| Current programme status | **CLOSED — exit ARB Decision B** |
| Code / patches / design edits | **None** (this report only) |

## Authority check

| Document | Present? | Status in document |
|---|---|---|
| Phase 4 Design | Yes | **PROPOSED — for design review. Not authoritative until ratified** |
| Phase 4 Implementation Specification | Yes | **SPECIFICATION — for build brief. Not code**; does not authorize implementation alone |
| Phase 4 Build Brief | **No** | **Missing** — not found anywhere under `docs/` |
| Phase 3 Design | Yes | Present; defines a **different** “Phase 4” programme shape |
| Phase 3 Progress / completion evidence | Yes | S3-M1…S3-M12 hardware-closed on H200 (2026-08-02) |
| GPU OS | Yes | Desktop-owns-state; gRPC native; agent loop on desktop |
| Stateless Architecture | Yes | Desktop owns permanent state; Spark stateless |
| Architecture Review / Revision docs | Referenced by Phase 3/4 | Used only where Phase 4 cites them |

**Rule applied:** If a point cannot be verified from these documents, it is marked  
**“Not supported by the current architecture documents.”**  
No invented architecture.

---

## Executive finding

Phase 4 as currently written is a **proposed intelligence-layer programme** sitting on top of a **completed Spark Phase 3 execution runtime**. The design itself forbids implementation until:

1. ARB/founder ratification of §28.5–§28.6 (OADs), and  
2. An **explicit build brief** (design §30).

Neither ratification record nor build brief exists in the repository documents reviewed.

Independently of process gates, the documents contain **programme-name collisions** with Phase 3’s deferred Phase 4, **unresolved OADs that change ownership and topology**, **missing lifecycle/DTO contracts**, **late-bound Response Builder / Retrieval Adapter**, and **contradictions with GPU OS / Stateless Compute** on where orchestration lives and which transport is native.

**Assumption “there are architectural mistakes unless proven otherwise” holds:** several mistakes and gaps are proven by the documents themselves; many required ARB checklist items are simply **not specified**.

---

# Findings

Findings are ordered by severity, then category.

---

## F-001 — Phase 4 Build Brief absent

| | |
|---|---|
| **Severity** | Critical |
| **Category** | Documentation / Process gate |
| **Affected milestone(s)** | All (blocks start) |
| **Affected module(s)** | Programme |
| **Description** | Design §30: implementation begins only after ARB/founder ratification of §28.5–§28.6 **and an explicit build brief**. Spec front-matter: this specification does **not** authorize implementation by itself. No Phase 4 Build Brief file exists in the repo docs set searched. |
| **Why it matters** | Without a build brief there is no frozen scope, language decision, topology, or Hermes strangler mode for implementers. Starting now violates the design’s own stop condition. |
| **Recommended fix** | Author and ratify `docs/implementation/spark-phase4-build-brief.md` (or equivalent) answering every OAD with a chosen option, not a recommendation. |
| **Architecture vs implementation-only** | Architecture / programme gate |

---

## F-002 — Open Architectural Decisions unresolved (OAD-P4-1…7)

| | |
|---|---|
| **Severity** | Critical |
| **Category** | Architecture Consistency |
| **Affected milestone(s)** | Especially M5–M10; language/placement affects M1+ |
| **Affected module(s)** | SIL package root, Hermes, Core, deploy topology, API transport |
| **Description** | Design §28.6 lists seven OADs still “design review required.” Spec requires ratification of especially OAD-P4-1, P4-5, P4-6 before milestones that depend on them. No ratification record is present. D4/D5/D6 remain **Proposed**, not Accepted (design §28.5). |
| **Why it matters** | Language (Python service vs TS-in-Core vs desktop), process placement, Hermes relationship, embed/rerank cutover, OCR product policy, and SSE vs gRPC each change module layout, APIs, and frozen boundaries. Implementing under “recommendations” creates irreversible thrash. |
| **Recommended fix** | ARB minutes that **decide** each OAD; update design status from PROPOSED to ratified only after decisions; then issue build brief. |
| **Architecture vs implementation-only** | Architecture |

---

## F-003 — Programme name collision: Phase 3’s “Phase 4” ≠ SIL Phase 4

| | |
|---|---|
| **Severity** | Critical |
| **Category** | Phase 3 Compatibility / Documentation |
| **Affected milestone(s)** | Entire Phase 4 programme |
| **Affected module(s)** | Desktop, MCP, speech, retrieval-quality, agent runtime (as named in Phase 3) |
| **Description** | Phase 3 design §17–§18 defers to “Phase 4”: retrieval-quality services, document-understanding, speech, MCP broker, agent runtime/workflow engine, and Stateless §9 P2–P5 (signer/stores/GBrain split), **unblocked by Phase 3 and the desktop**. Current SIL Phase 4 design redefines Phase 4 as Intelligence Layer only, lists desktop state migration as **non-goal / Phase 5**, and does not deliver MCP or speech. |
| **Why it matters** | Higher-authority sequencing (Phase 3 design + GPU OS + Stateless) expected a desktop-coupled Phase 4. SIL Phase 4 can proceed as a **slice**, but only if explicitly renamed or scoped as “Phase 4a / SIL” with a written supersession of Phase 3 §18. Otherwise implementers will claim Phase 4 “done” while deferred Phase 3 items remain unmet. |
| **Recommended fix** | ARB supersession note: either (A) rename SIL programme (e.g. Phase 4-SIL) and keep Phase 3’s Phase 4 list as Phase 4-Desktop/MCP, or (B) formally amend Phase 3 §18. Do not leave two “Phase 4” meanings. |
| **Architecture vs implementation-only** | Architecture |

---

## F-004 — Conflict with GPU OS: orchestration location

| | |
|---|---|
| **Severity** | Critical |
| **Category** | Layering / Repository Integration |
| **Affected milestone(s)** | M5–M10 |
| **Affected module(s)** | SIL executor, Desktop, Core BE, Spark |
| **Description** | GPU OS §11: loop control, step history, checkpoints, tool selection on **Desktop**; model inference on Spark; planner/router classification on **Spark** (GPU, stateless). SIL design places Request Analyzer → … → DAG Executor on **Shinrai Intelligence Layer**, recommended on **CPU product plane** (OAD-P4-6), with RunStore durable on product-local store. Stateless architecture: desktop owns permanent state. |
| **Why it matters** | Building a long-lived SIL orchestrator on the product plane that owns run/node state recreates server-side agent memory—the inversion GPU OS / Stateless were written to prevent—unless ARB explicitly accepts a **transitional** exception with a migration date. |
| **Recommended fix** | Decide: (1) transitional SIL on Core with RunStore marked ephemeral-to-desktop, or (2) SIL library embedded in desktop local BE from day one (OAD-P4-5/6 option). Record exception to GPU OS §11 in the build brief. |
| **Architecture vs implementation-only** | Architecture |

---

## F-005 — Conflict with GPU OS: transport (gRPC vs SSE)

| | |
|---|---|
| **Severity** | High |
| **Category** | Interface / Deployment |
| **Affected milestone(s)** | M5, M10 |
| **Affected module(s)** | SIL API, FE, Core proxy |
| **Description** | GPU OS §12: native path **gRPC over HTTP/2, mTLS**; SSE is browser fallback. Cancellation correctness is the stated reason. Phase 4 OAD-P4-7 recommends SSE for FE parity in P4 and dual support at M10—**unresolved**. Spec freezes SSE transitional APIs without a ratified transport decision. |
| **Why it matters** | Wrong primary transport burns the public API surface and risks GPU leak on disconnect (exact failure GPU OS warns about). |
| **Recommended fix** | Ratify OAD-P4-7. If SSE-first transitional, document cancel propagation SLA and a hard date for gRPC native. |
| **Architecture vs implementation-only** | Architecture |

---

## F-006 — Design status still PROPOSED; D4/D5/D6 not Accepted

| | |
|---|---|
| **Severity** | Critical |
| **Category** | Architecture Consistency |
| **Affected milestone(s)** | All |
| **Affected module(s)** | Recipes, OCR capabilities, retrieval |
| **Description** | Design header: not authoritative until ratified. §28.5 marks D4 (static recipes), D5 (product OCR ≠ Spark OCR), D6 (fusion in GBrain) as **Proposed**, while D1/D2/D3/D7 are Accepted. Spec treats D4–D6 as frozen assumptions. |
| **Why it matters** | Spec freezes what design still marks proposed—document inconsistency that will be used as false authority during implementation. |
| **Recommended fix** | Ratify or revise D4–D6; align design status and spec “Global frozen assumptions.” |
| **Architecture vs implementation-only** | Architecture |

---

## F-007 — Milestone order contradiction (Design §28.4 vs Spec critical path)

| | |
|---|---|
| **Severity** | High |
| **Category** | Architecture Consistency |
| **Affected milestone(s)** | M2, M3 |
| **Affected module(s)** | Intent, Capability Registry |
| **Description** | Design §28.4: `M1 → M3 (parallel M2) → M2 → M4…`. Spec dependency graph: `M2 → M3` and critical path `M1 → M2 → M3 → M4…`. Spec also says M3 catalog YAML can start in parallel with M2 once Intent enum frozen—third variant. |
| **Why it matters** | Capability planner consumes IntentDecision; starting M3 planner before Intent taxonomy freeze is unsafe. Parallel catalog authoring is fine; claiming M3 before M2 as the design’s primary order is inconsistent with the data dependency. |
| **Recommended fix** | Single ordered graph: Intent taxonomy freeze → Capability planner; catalog YAML parallel after enum freeze. Amend design §28.4 or spec DAG so they match. |
| **Architecture vs implementation-only** | Architecture (doc alignment) |

---

## F-008 — Response Builder has no first-class milestone (late-bound to M10)

| | |
|---|---|
| **Severity** | High |
| **Category** | Architecture Consistency / Missing work |
| **Affected milestone(s)** | Design L6; Spec M5 (frames), M10 (builder) |
| **Affected module(s)** | `sil/response/` |
| **Description** | Design §1–§3 makes Response Builder a peer of DAG Executor (L6): streaming, citations, approval_draft, no side effects. Design roadmap milestones M1–M10 never assign Response Builder its own milestone. Spec places complete Response Builder in **M10**, with only partial frames in M5. |
| **Why it matters** | Citation ladder, event schema, and FE compatibility are load-bearing. Deferring them to the exit gate guarantees API churn in M5–M9 and weakens M9 eval (cannot score grounded responses without a builder). |
| **Recommended fix** | Insert or re-scope a milestone (e.g. expand M5/M6 or add M5b) that freezes SilEvent union + Response Builder before M9. |
| **Architecture vs implementation-only** | Architecture |

---

## F-009 — Retrieval Adapter / RetrievalPort under-specified and late

| | |
|---|---|
| **Severity** | High |
| **Category** | Interface / Missing work |
| **Affected milestone(s)** | Design §10; Spec M5 stub, M10 production |
| **Affected module(s)** | `sil/retrieval/`, `RetrievalPort`, GBrain |
| **Description** | Design §10 requires Retrieval Adapter with dual backend (OAD-P4-2). No P4-Mx is titled Retrieval. Spec allows stub/fake at M5 and production adapter at M10. Method list is only `search|index_check`; design also needs degrade flags, embed/rerank orchestration semantics, and honesty flags (`dense_used`, `rerank_used`). |
| **Why it matters** | RAG recipes (`rag.hybrid_v1`) cannot be honestly evaluated or gated without a real RetrievalPort long before M10. Dual-backend cutover remains an open OAD. |
| **Recommended fix** | Dedicated retrieval milestone or explicit M5 acceptance: working GBrain-backed RetrievalPort with degrade flags; Spark peer cutover gated by OAD-P4-2 after parity. Expand interface in design. |
| **Architecture vs implementation-only** | Architecture |

---

## F-010 — Design M5 “SparkClient stub” vs Spec M5 “real SparkClient”

| | |
|---|---|
| **Severity** | High |
| **Category** | Architecture Consistency |
| **Affected milestone(s)** | M5 |
| **Affected module(s)** | `sil/spark_client/` |
| **Description** | Design §27 M5 Architecture: “Executor + RunStore + **SparkClient stub**.” Spec M5 Deliverables: “introduce **real** SparkClient.” |
| **Why it matters** | Acceptance and DoD diverge; teams will disagree whether live Spark is in-scope for M5. |
| **Recommended fix** | One statement: M5 ships real SparkClient against public `/v1/*` with HTTP mocks for CI; live Spark optional profile. Align design and spec. |
| **Architecture vs implementation-only** | Architecture (doc) |

---

## F-011 — No lifecycle state machines defined

| | |
|---|---|
| **Severity** | High |
| **Category** | State Machine Audit |
| **Affected milestone(s)** | M5–M10 |
| **Affected module(s)** | RunStore, Executor, ToolPort, Planner, Cancellation, Retry, Approval surface |
| **Description** | Design describes behaviours (retry tables, cancel propagation, mint≠land) but **does not define state enumerations or legal transitions** for Run, Node, Workflow/Recipe instance, Tool invocation, Memory write, Retrieval, Spark request, Cancellation, Retry, or Approval draft as seen by SIL. Spec likewise lists RunState fields without a state machine. |
| **Why it matters** | At “tens of thousands of lines,” missing state machines produce illegal transitions, double-mint, resume bugs, and untestable recovery. |
| **Recommended fix** | Add a normative state-machine appendix (states, transitions, terminal sets, resume rules) before M5 coding. |
| **Architecture vs implementation-only** | Architecture |

---

## F-012 — DTO contract gaps (versioning, correlation, immutability enforcement)

| | |
|---|---|
| **Severity** | High |
| **Category** | DTO Audit |
| **Affected milestone(s)** | M1+ |
| **Affected module(s)** | All `sil/dto/*` |
| **Description** | Spec/design require immutability for `AnalyzedRequest` and list fields for several DTOs. They do **not** require `schema_version`, `trace_id`, `request_id`, or normative timestamps on cross-process DTOs/events. Event types are “illustrative.” Mapping to existing product `ShinraiEvent` union is **Not supported by the current architecture documents.** |
| **Why it matters** | Without schema_version and correlation IDs, SSE/gRPC evolution and cross-service debug fail; FE protocol collision risk is unmanaged. |
| **Recommended fix** | Normative envelope: `{schema_version, trace_id, run_id, request_id?, ts}` on all external events; explicit compatibility matrix vs existing FE protocol or a versioned `/intel` event namespace. |
| **Architecture vs implementation-only** | Architecture |

---

## F-013 — Spark cancel / idempotency client contract incomplete in Phase 4 docs

| | |
|---|---|
| **Severity** | High |
| **Category** | Interface Audit / Phase 3 Compatibility |
| **Affected milestone(s)** | M5, M10 |
| **Affected module(s)** | SparkClient |
| **Description** | Design assumes cancel tokens and idempotency keys “where Spark supports it.” Phase 4 documents do **not** specify the HTTP/gRPC client-visible cancel and idempotency contract for `/v1/generate|embed|rerank|ocr`. Phase 3 design mentions CancelToken at ABI level; Phase 4 docs do not cite a public client cancel API shape. |
| **Why it matters** | SIL DoD (“cancel stops work”) cannot be implemented or tested against an undocumented client contract without reverse-engineering Spark—tempting frozen-boundary violations. |
| **Recommended fix** | Publish a **consumer-facing** Spark gateway cancel/idempotency note (without changing Spark behaviour if already present), referenced by Phase 4 SparkClient spec. If gaps exist in Spark public API, that is a **separate** Spark change ticket—out of Phase 4 SIL scope per D7—but must be acknowledged before M5. |
| **Architecture vs implementation-only** | Architecture (contract); any Spark change is out-of-band |

---

## F-014 — AuthN/Z between Core (L0) and SIL unspecified

| | |
|---|---|
| **Severity** | Critical |
| **Category** | Security / Interface |
| **Affected milestone(s)** | M1, M5, M10 |
| **Affected module(s)** | SIL API, Core proxy, SessionContext |
| **Description** | Design: Core authenticates then passes session into SIL. Spec: SessionContext carries tenant/product/user. **How** identity is passed (JWT forward, mTLS service identity, signed session token, network trust) is **Not supported by the current architecture documents.** Rate limits “at SIL ingress” lack mechanism. |
| **Why it matters** | Fail-closed tenant/product isolation cannot be claimed without a trust boundary design. A mis-bound SessionContext is a cross-tenant incident. |
| **Recommended fix** | Security section in build brief: service identity, session binding, rejection rules, no model-supplied tenant/product. |
| **Architecture vs implementation-only** | Architecture |

---

## F-015 — Dual control-plane risk under unresolved OAD-P4-1 (Hermes vs SIL)

| | |
|---|---|
| **Severity** | Critical |
| **Category** | Repository Integration / Ownership |
| **Affected milestone(s)** | M5, M7, M8, M10 |
| **Affected module(s)** | Hermes, SIL executor, ToolPort, MemoryPort, Core chats |
| **Description** | OAD-P4-1 options A/B/C unresolved; recommendation is strangler (C). Spec forbids Hermes internal imports but M7 tools and M10 tool-mint gate assume ToolPort. Design still allows Hermes as tool-loop backend. No document specifies which ingress paths call SIL vs Hermes during strangler, or how SessionDB vs MemoryPort dual-write is prevented (design only says “do not grow” SessionDB). |
| **Why it matters** | Two loops = split memory, double tool calls, moat draft races, untestable ownership. |
| **Recommended fix** | Ratify OAD-P4-1 with a strangler matrix: recipe → owner (SIL|Hermes) per surface; ban dual execution of the same turn; MemoryPort sole write path for SIL-owned recipes. |
| **Architecture vs implementation-only** | Architecture |

---

## F-016 — Import rule wording is self-contradictory

| | |
|---|---|
| **Severity** | Medium |
| **Category** | Layering Audit |
| **Affected milestone(s)** | All |
| **Affected module(s)** | `sil` package |
| **Description** | Design §2: “`sil → spark_client` only. No import of Spark internal packages.” Also requires GBrain client, Tool Router, Memory ports. Spec “Global frozen assumptions” repeats “`sil → spark_client` only toward Spark” but the short form reads as sole dependency. |
| **Why it matters** | Ambiguous layering invites either illegal Spark imports or false “violations” when adding RetrievalPort. |
| **Recommended fix** | Normative import graph: `sil → {spark_client, retrieval, tools, memory, runstore}` adapters; `spark_client → Spark public HTTP only`; never `sil → spark.*` internals; never `sil → hermes.*`. |
| **Architecture vs implementation-only** | Architecture (doc clarification) |

---

## F-017 — Capability / degrade_to graph has no normative conflict rules

| | |
|---|---|
| **Severity** | Medium |
| **Category** | Capability Registry Audit |
| **Affected milestone(s)** | M3, M4 |
| **Affected module(s)** | `sil/capabilities/` |
| **Description** | Design shows example `degrade_to` and product filters. Spec requires degrade graph validation and product walls. Documents do **not** define conflict resolution when capabilities mutually exclude (e.g. `spark_ocr` vs `product_ocr`), priority when both flags present, or unused-capability policy. |
| **Why it matters** | Planners will emit illegal or ambiguous plans under real flags. |
| **Recommended fix** | Add conflict predicates and selection priority to design before M3. |
| **Architecture vs implementation-only** | Architecture |

---

## F-018 — Recipe validation / versioning / cycle detection under-specified

| | |
|---|---|
| **Severity** | Medium |
| **Category** | Recipe Audit |
| **Affected milestone(s)** | M4 |
| **Affected module(s)** | `sil/recipes/`, RecipeCatalog, compiler |
| **Description** | Spec requires snapshots, no digests, product OCR default. Design forbids free-form LLM DAGs until post-M9. Documents do not specify: recipe `schema_version` evolution rules, cycle detection algorithm, unreachable-node validation, alias allowlist enforcement beyond “no digests,” or compile-time budget inheritance rules for `agent.tool_loop_v1` iteration wrappers. |
| **Why it matters** | Recipe bugs become production incidents; tool loops can unbounded-spin without hard ceilings encoded in recipe schema. |
| **Recommended fix** | Normative recipe schema + validator checklist (acyclic, alias∈allowlist, budgets present, OCR policy). |
| **Architecture vs implementation-only** | Architecture |

---

## F-019 — Error taxonomy incomplete

| | |
|---|---|
| **Severity** | Medium |
| **Category** | Error Handling Audit |
| **Affected milestone(s)** | M1–M10 |
| **Affected module(s)** | `sil/errors.py`, all ports |
| **Description** | Design §13–§15 tables describe behaviours. Spec mentions fail-closed errors at M1. There is **no** normative error type catalogue (codes, retryability, user-visible vs internal, mapping to SSE `error` frames). Timeout policy per subsystem is partial (retry table exists; absolute deadlines beyond `max_run_wall_clock` for ports are thin). |
| **Why it matters** | Inconsistent fail-soft vs fail-closed across handlers; FE cannot render honest errors. |
| **Recommended fix** | Error catalogue appendix with retryable flag and honesty fields before M5. |
| **Architecture vs implementation-only** | Architecture |

---

## F-020 — Performance controls incomplete (memoization, duplicate work)

| | |
|---|---|
| **Severity** | Medium |
| **Category** | Performance Audit |
| **Affected milestone(s)** | M5–M6, M10 |
| **Affected module(s)** | Executor, Context Builder, SparkClient, RetrievalPort |
| **Description** | Design §25 lists goals (parallel nodes, memoize embeds, prefer `fast`, etc.). Spec does not assign memoization ownership, cache keying, or tests for duplicate embed/rerank/context builds. Planner bottleneck budget is **Not supported by the current architecture documents.** |
| **Why it matters** | Easy to ship correct-but-wasteful DAGs that thrash GPU admission. |
| **Recommended fix** | Spec acceptance tests: single embed per query fingerprint per run; no duplicate identical rerank batches; context assemble once per generate unless invalidated. |
| **Architecture vs implementation-only** | Implementation-only once architecture accepts the tests; currently missing from docs |

---

## F-021 — Security: plugin/sandbox/prompt isolation thin for SIL

| | |
|---|---|
| **Severity** | High |
| **Category** | Security Audit |
| **Affected milestone(s)** | M6, M7, M10 |
| **Affected module(s)** | Context fences, ToolPort, recipes |
| **Description** | Design §24 lists fail-closed, UNTRUSTED fencing, mint-only, no cloud, no moat secret on Spark. Spec repeats. **Plugin isolation**, **sandbox boundaries** for remote tools, and **prompt isolation** beyond fences are not detailed for SIL. Desktop/local tool class is named but not designed. |
| **Why it matters** | Tool/prompt injection is the primary enterprise failure mode; “fence string” alone is not an isolation architecture. |
| **Recommended fix** | Threat model appendix: trust boundaries for retrieved text, tool results, classifier output, and recipe parameters; forbid recipe parameters from overriding product/tenant. |
| **Architecture vs implementation-only** | Architecture |

---

## F-022 — Testing requirements below ARB bar

| | |
|---|---|
| **Severity** | High |
| **Category** | Testing Audit |
| **Affected milestone(s)** | All |
| **Affected module(s)** | `intelligence/tests`, exit gate |
| **Description** | Spec lists unit/integration-style tests per milestone and M10 hardware gate. Design M9: CI CPU fixtures; GPU optional. Documents do **not** require architecture tests (import-linter), property tests, mutation tests, race-condition tests, or systematic failure-path matrices beyond scattered cases. |
| **Why it matters** | Phase 3 Spark used import-linter and conformance profiles as load-bearing gates. SIL without equivalent layering tests will regress frozen boundaries. |
| **Recommended fix** | Mandate import-linter (or equivalent) contracts for `sil` layers; add mutation-proof moat tests (already hinted at M7); add cancel/race tests at M5; keep hardware at M10. |
| **Architecture vs implementation-only** | Architecture (test policy) |

---

## F-023 — Deployment topology under-documented

| | |
|---|---|
| **Severity** | High |
| **Category** | Deployment Audit |
| **Affected milestone(s)** | M5, M10 |
| **Affected module(s)** | deploy/product, SIL service |
| **Description** | Spec mentions additive compose and “CPU product plane.” Documents lack: service name, ports, health endpoints for SIL, metrics scrape path, tracing backend, graceful shutdown, startup ordering vs Core/GBrain/Spark, resource limits, and how H200 exit gate reaches both SIL (CPU) and Spark (GPU). |
| **Why it matters** | M10 cannot be prepared; operators cannot run a dual-plane gate safely. |
| **Recommended fix** | Deployment appendix in build brief before M5. |
| **Architecture vs implementation-only** | Architecture |

---

## F-024 — Observability deferred to exit gate

| | |
|---|---|
| **Severity** | Medium |
| **Category** | Observability / Milestone ordering |
| **Affected milestone(s)** | Design §23; Spec M10 |
| **Affected module(s)** | MetricsPort |
| **Description** | Design lists `sil_*` metrics as system requirements. Spec implements MetricsPort in M10. No earlier milestone requires metrics hooks. |
| **Why it matters** | You cannot tune M5–M9 or debug H200 failures without metrics already emitting. |
| **Recommended fix** | Minimal MetricsPort in M5; expand labels through M10. |
| **Architecture vs implementation-only** | Architecture (ordering) |

---

## F-025 — Ownership matrix incomplete across repos

| | |
|---|---|
| **Severity** | High |
| **Category** | Repository Integration |
| **Affected milestone(s)** | All |
| **Affected module(s)** | Spark, Brain, BE, Intelligence, Desktop, Ingest, Factory, Agents, Hermes, Memory |
| **Description** | Design gives a partial ownership table (§0.3). Spec frozen boundaries list Spark/moat/GBrain citations. **Desktop** ownership of SIL vs consumer is unresolved (OAD-P4-5/6). **Factory** orchestration vs SIL recipes: **Not supported by the current architecture documents** (no Factory→SIL boundary). **Ingest** vs `product.ocr` node ownership of bytes/timeouts: thin. **Memory** split across product store / GBrain `/memory` / Hermes SessionDB without a single owner during strangler. **Agents/Hermes** vs ToolPort: unresolved OAD-P4-1. |
| **Why it matters** | Duplicated ownership and orphan modules are inevitable without a matrix. |
| **Recommended fix** | Build-brief RACI: system × (Own / Call / Forbid) for every repo above. |
| **Architecture vs implementation-only** | Architecture |

---

## F-026 — Missing callers / orphan risk for `/intel` APIs

| | |
|---|---|
| **Severity** | Medium |
| **Category** | Repository Integration |
| **Affected milestone(s)** | M5–M10 |
| **Affected module(s)** | Core BE, FE, SIL API |
| **Description** | Design defines `/intel/v1/*`. Spec allows optional Core proxy. No document names the **first production caller** (which Core route, which FE surface) or strangler flags. Risk of SIL shipping with no consumer, or Core continuing Hermes-only forever. |
| **Why it matters** | Modules with no consumers rot; exit gate may test SIL in isolation while product path ignores it. |
| **Recommended fix** | Build brief: first caller = e.g. RAG-only brain turns behind flag; FE event mapping plan. |
| **Architecture vs implementation-only** | Architecture |

---

## F-027 — Circular dependency risk: Intent ↔ Capabilities ↔ Recipes

| | |
|---|---|
| **Severity** | Low |
| **Category** | Layering |
| **Affected milestone(s)** | M2–M4 |
| **Affected module(s)** | intent, capabilities, recipes |
| **Description** | Data dependency Intent→Capabilities→Recipes is acyclic if enforced. Spec graph `M2→M3` and design `M3 parallel M2` create process confusion (F-007). No import-linter contract is specified to keep `recipes` from importing `classifier` internals. |
| **Why it matters** | Soft risk today; hard risk once code exists. |
| **Recommended fix** | Declare layer contracts before M2 coding. |
| **Architecture vs implementation-only** | Architecture (test policy) |

---

## F-028 — Spark Phase 3 compatibility: SIL claims “no Spark diffs” but may need public contract work

| | |
|---|---|
| **Severity** | High |
| **Category** | Phase 3 Compatibility |
| **Affected milestone(s)** | M5, M10 |
| **Affected module(s)** | Spark gateway (consumer contract), SparkClient |
| **Description** | Phase 4 correctly forbids modifying scheduler, residency, ModelManager, cost, ABI, transports, hot-swap, plugin registry, OCR/embed/rerank kinds, metrics internals. That protects Phase 3 completions. However, SIL’s cancel/idempotency/streaming assumptions may require **documented** public gateway behaviour. Phase 4 docs do not inventory which Phase 3 public behaviours are sufficient. |
| **Why it matters** | Either SIL silently depends on undocumented behaviour, or someone “small-fixes” Spark during M10—explicitly forbidden. |
| **Recommended fix** | Consumer compatibility checklist against Phase 3 progress surfaces (`/v1/generate|embed|rerank|ocr`, health, cancel if any). Gaps → separate Spark ticket **before** SIL M5, not inside SIL milestones. |
| **Architecture vs implementation-only** | Architecture / cross-programme |

---

## F-029 — OCR vocabulary still only “Proposed”; product risk remains

| | |
|---|---|
| **Severity** | Medium |
| **Category** | Capability / Recipe |
| **Affected milestone(s)** | M3, M4, M10 |
| **Affected module(s)** | `product.ocr`, `spark.ocr`, ingest |
| **Description** | Design warns OCR collision; D5 Proposed; OAD-P4-3 open. Spec defaults `ocr.extract_v1` to product OCR—good—but experimental Spark OCR recipe policy remains open. Phase 3 OCR kind is an architectural encoder proof (progress doc), not product Unlimited-OCR. |
| **Why it matters** | Product quality/TRUST regression if Spark OCR leaks into default paths. |
| **Recommended fix** | Ratify D5 + OAD-P4-3; forbid `spark.ocr` in product recipes until a real OCR manifest exists (stated in build brief). |
| **Architecture vs implementation-only** | Architecture |

---

## F-030 — WorkflowEngine name in ARB checklist has no design counterpart

| | |
|---|---|
| **Severity** | Low |
| **Category** | Interface Audit / Documentation |
| **Affected milestone(s)** | M4–M5 |
| **Affected module(s)** | Planner / Executor |
| **Description** | Review checklist asks for WorkflowEngine. Design/spec define Workflow Planner + DAG Executor + RecipeCatalog—not a single WorkflowEngine interface. |
| **Why it matters** | Naming drift causes duplicate abstractions. |
| **Recommended fix** | Explicitly state WorkflowEngine ≡ Planner∘Executor or add one façade interface—document only. |
| **Architecture vs implementation-only** | Architecture (naming) |

---

## F-031 — Diagram / reference consistency issues

| | |
|---|---|
| **Severity** | Low |
| **Category** | Documentation Audit |
| **Affected milestone(s)** | Docs only |
| **Affected module(s)** | Phase 4 design/spec |
| **Description** | Design events are “illustrative”; component diagram shows FE→BE→Analyzer but M10 also streams SIL→FE. Spec final tree places exit scripts under intelligence and/or repo `scripts/` ambiguously. Phase 4 progress ledger referenced by spec is not present as an authoritative completed doc (only mentioned as future). Build brief missing (F-001). |
| **Why it matters** | Stale or ambiguous diagrams slow onboarding and gate prep. |
| **Recommended fix** | After OAD ratification, refresh diagrams and single script path. |
| **Architecture vs implementation-only** | Documentation |

---

## F-032 — Stateless / GBrain split deferred but SIL assumes durable product RunStore

| | |
|---|---|
| **Severity** | High |
| **Category** | Phase 3 Compatibility / Stateless Architecture |
| **Affected milestone(s)** | M5, M8 |
| **Affected module(s)** | RunStore, MemoryPort |
| **Description** | Phase 3 design defers Stateless §9 P2–P5 (stores/GBrain split to desktop) to Phase 4 **desktop-blocked**. SIL Phase 4 non-goals exclude Phase 5 desktop migration, yet RunStore is “product-local durable.” This freezes more server-side state. |
| **Why it matters** | Increases migration cost and contradicts the long-term privacy architecture unless marked transitional with max lifetime. |
| **Recommended fix** | Build brief: RunStore retention policy + “must be movable to desktop without recipe changes” as an acceptance constraint (ports already intend this—make it a gate). |
| **Architecture vs implementation-only** | Architecture |

---

## F-033 — Hardware gate topology not specified

| | |
|---|---|
| **Severity** | Medium |
| **Category** | Hardware gates / Deployment |
| **Affected milestone(s)** | M10 |
| **Affected module(s)** | `ci_phase4_exit_gate`, SIL, Spark |
| **Description** | M10 requires H200 beside Spark Phase-3 stack. SIL is on CPU product plane. Documents do not specify multi-host/process wiring for the gate, required env vars beyond sketches, or whether gate may use gpurun only for Spark while SIL runs elsewhere. |
| **Why it matters** | Exit gate will be improvised—exactly how Phase 3 gates must not work. |
| **Recommended fix** | Gate runbook in build brief before M10 (ideally before M5 deploy shape). |
| **Architecture vs implementation-only** | Architecture |

---

## F-034 — Acceptance criteria / DoD not cross-checked against design for every subsystem

| | |
|---|---|
| **Severity** | Medium |
| **Category** | Architecture Consistency |
| **Affected milestone(s)** | M6–M8 especially |
| **Affected module(s)** | Context, Tools, Memory |
| **Description** | Spec expands design milestones usefully, but several design requirements lack milestone-owned acceptance: streaming mid-tool pause/resume (§16), citation ladder before grounded claims (§9.3) before M10, degrade honesty flags on all recipes (§15), classifier cache tenant non-bleed (§22). |
| **Why it matters** | “Done” milestones can miss design laws. |
| **Recommended fix** | Traceability matrix: design section → milestone acceptance test IDs (Phase 3 style). |
| **Architecture vs implementation-only** | Architecture (doc) |

---

## F-035 — Depends on work that does not exist (ratification, contracts, callers)

| | |
|---|---|
| **Severity** | Critical |
| **Category** | Architecture Consistency |
| **Affected milestone(s)** | All |
| **Affected module(s)** | Programme |
| **Description** | Implementation would depend on: ratified OADs, build brief, Core↔SIL auth contract, event protocol mapping, Spark consumer cancel/idempotency note, deployment topology, Hermes strangler matrix—**none present as ratified artefacts**. |
| **Why it matters** | Classic “implementation on sand.” |
| **Recommended fix** | Complete required-fix list in Final Summary before any M1 code. |
| **Architecture vs implementation-only** | Architecture |

---

# Findings not inventable (explicitly unsupported)

The following ARB checklist items were **searched in the provided documents** and are **not supported** (must not be inferred):

| Checklist item | Status |
|---|---|
| Phase 4 Build Brief | Missing |
| Normative Run/Node/Tool/Approval state machines | Missing |
| `schema_version` / `trace_id` / `request_id` on DTOs | Missing |
| Core↔SIL authentication protocol | Missing |
| Mapping SIL events ↔ existing `ShinraiEvent` | Missing |
| Public Spark cancel/idempotency HTTP contract (as Phase 4 consumer doc) | Missing |
| SIL docker compose / ports / health / limits | Missing |
| Factory ↔ SIL ownership | Missing |
| Desktop embedding of SIL as day-1 requirement | Unresolved OAD only |
| Property / mutation / race test mandates | Missing as policy |
| Planner latency SLO | Missing |
| WorkflowEngine single interface | Name not in design |
| Ratification record for OAD-P4-* | Missing |

---

# Final Summary

## Overall readiness score

**2 / 10**

(Phase 3 Spark foundation is strong; Phase 4 SIL programme is not implementation-ready.)

## Issue counts

| Severity | Count |
|---|---|
| Critical | 8 |
| High | 14 |
| Medium | 10 |
| Low | 3 |
| **Total findings** | **35** |

(Critical: F-001, F-002, F-003, F-004, F-006, F-014, F-015, F-035.)

## Can Phase 4 implementation safely begin?

# NO

## Required fixes before implementation begins

1. **Publish and ratify a Phase 4 Build Brief** (F-001, F-035).  
2. **ARB-decide OAD-P4-1…P4-7** with chosen options, not recommendations (F-002, F-015, F-005).  
3. **Resolve Phase 3 §18 “Phase 4” vs SIL Phase 4 naming/scope collision** (F-003).  
4. **Record explicit exception or compliance plan vs GPU OS §11 / Stateless state ownership** (F-004, F-032).  
5. **Ratify D4/D5/D6** and flip design status from PROPOSED only after decisions (F-006, F-029).  
6. **Define Core↔SIL authN/Z and session binding** (F-014).  
7. **Hermes strangler matrix** (which turns use SIL vs Hermes; no dual loop) (F-015).  
8. **Normative lifecycle state machines** for Run/Node/Cancel/Retry/Tool/Approval-as-seen-by-SIL (F-011).  
9. **DTO/event envelope** (`schema_version`, correlation IDs) + FE protocol strategy (F-012).  
10. **Spark consumer contract note** for cancel/idempotency/streaming (F-013, F-028)—Spark code changes only via separate ticket if needed.  
11. **Align Design↔Spec** on M2/M3 order and M5 SparkClient stub vs real (F-007, F-010).  
12. **Pull Response Builder + RetrievalPort forward** out of M10-only completion (F-008, F-009).  
13. **Deployment + hardware gate topology appendix** (F-023, F-033).  
14. **Ownership RACI** across Spark/Brain/BE/Intelligence/Desktop/Ingest/Factory/Agents/Hermes/Memory (F-025, F-026).  
15. **Import graph + architecture test policy** (F-016, F-022).  
16. **Security threat-model appendix** for prompt/tool/retrieval trust boundaries (F-021).  
17. **Design↔acceptance traceability matrix** (F-034).  

Until the above exist as **ratified documents**, M1 code must not start.

## Optional improvements (only if verdict were YES — listed for later)

These may be deferred **after** required fixes, not used as an excuse to start now:

- Rename WorkflowEngine façade for clarity (F-030)  
- Early MetricsPort in M5 rather than only M10 (F-024)  
- Performance memoization acceptance tests (F-020)  
- Capability conflict predicates polish (F-017)  
- Recipe schema evolution rules detail (F-018)  
- Error catalogue expansion (F-019)  
- Diagram/script path cleanup (F-031)  
- Soft layering contract for intent/capabilities/recipes (F-027)  

---

## Compatibility note (Phase 3 completed surfaces)

Phase 4 documents correctly **forbid** regressing Spark Scheduler, Dispatch Registry, ModelManager, CostModel, Residency, Hot Swap, PluginRegistry, Runner ABI, OCR/Embedding/Rerank producers, Spark metrics internals, Transport abstraction, and Manifest architecture **by editing Spark**. That freeze is sound.

The readiness failure is **not** “Phase 3 is incomplete.” It is “Phase 4 SIL is not yet a decidable, consistent, boundary-safe programme.”

---

**STOP.** Audit only. No code. No patches. No design rewrite. No Phase 4 implementation.
