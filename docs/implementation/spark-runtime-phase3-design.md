---
title: Spark Runtime — Phase 3 architecture design (S3-M1 … S3-M12)
description: The proposed authoritative Phase 3 specification. Reconciles the approved architecture documents without changing any approved decision. Every milestone traces to a deferral, gap or recommendation already recorded in a higher-authority document. Neutral S3-M numbering; existing P and M identifiers are preserved in references and never renamed.
date: 2026-07-31
last_updated: 2026-07-31
---

# Spark Runtime — Phase 3 architecture design

| Field | Value |
|---|---|
| Status | **PROPOSED — for review.** Not authoritative until ratified |
| Milestones | **S3-M1 … S3-M12**, neutral identifiers ([§7](#7-milestones)) |
| Authority order applied | Architecture Revision > Feasibility Review > GPU OS > Runtime Phase Designs > Phase 2 Completion > Desktop Runtime > Stateless Compute > remaining Spark documents |
| Inherits | Phase 2 complete — 820 CPU · 7 GPU (H200) · 19/19 conformance · `mypy` 173 files · `ruff` 0 · 10/10 import-linter |
| Traceability | **Every milestone maps to a recorded deferral, gap or RECOMMENDED finding.** [§Traceability Matrix](#appendix-a--traceability-matrix) |
| Architecture invented | **None.** [§Appendix A](#appendix-a--traceability-matrix) is the proof obligation |
| Conflicts | **Resolved 2026-08-02.** [Appendix D](#appendix-d--open-architectural-decisions) + [OAD closure](spark-phase3-oad-closure-2026-08-02.md) |
| Documents modified | **Yes (2026-08-02).** [Appendix E](#appendix-e--documentation-changes-required-in-existing-documents) applied via OAD closure |

!!! danger "Read this before reading anything else"
    This document **proposes**. It does not decide. Eight conflicts between approved documents are
    recorded in [Appendix D](#appendix-d--open-architectural-decisions) with both positions, the
    implementation impact and a recommendation — **none is silently resolved**, and three of them
    (OAD-1, OAD-2, OAD-3) gate milestones. Where a milestone depends on an unresolved conflict, its
    dependency row says so.

---

## 1. Purpose

Phase 2 delivered a runtime that loads **one** model of **one** kind and serves it correctly, and
proved it on hardware. What it did not deliver — because Phase 1 and Phase 2 both said so in
writing — is a plane that is *general*. Across the approved corpus there are **twenty-three
recorded items** that are deferred, declared-but-unconsumed, RECOMMENDED-but-unbuilt, or named as
future work with a seam already cut for them.

Phase 3's purpose is to **close the server-side subset of that list**, so that:

> Every control the architecture declares has a consumer, every seam Phase 1 and Phase 2 cut has
> something in it, and adding a model of a *kind* the runtime has never served is a manifest drop
> rather than a milestone.

The second clause is Phase 2 objective **O-5** — *"a second model family is a manifest drop, not a
code change"* — extended from model **families** to model **kinds**. It is the property that
converts the entire document-understanding, speech and embedding surface in
[`spark-stateless-compute.md`](../architecture/spark-stateless-compute.md) §6 from a programme into
a directory of `model.yaml` files.

The first clause matters more, and the architecture revision says why:

!!! quote "Architecture Revision §15, final paragraph"
    *"The most valuable observation from this review is not any single finding. It is that five
    declared safety controls — `forbidden_flags`, the two-term cost model, weights ceilings,
    per-model concurrency, the bandwidth estimate — were each specified precisely, implemented as
    schema, and left without a consumer. … It becomes a defect the moment a real engine loads, and
    all five fail the same way — silently, correctly-per-request, and only under load."*

Three of those five were closed in Phase 2. **Per-model concurrency and the bandwidth estimate were
not.** A real engine now loads. Phase 3 closes them before the load arrives.

---

## 2. Scope

Phase 3 is **server-plane only** and every milestone is buildable on the H200 or without a GPU.

| # | In scope | Milestone | Source |
|---|---|---|---|
| 1 | Residency policy — the state machine has no driver | S3-M1 | Arch Rev §7, §2.3 |
| 2 | The four RECOMMENDED manifest fields | S3-M2 | Arch Rev §8.1, C1/C3/C4 |
| 3 | Prefill cost fidelity + per-user prefill fairness | S3-M3 | Arch Rev C2; Feasibility B10 |
| 4 | Bandwidth ledger consumer + per-model concurrency | S3-M4 | Arch Rev C5/O3, C4 |
| 5 | mTLS identity — production cannot boot without it | S3-M5 | Phase 1 §14 Q4 |
| 6 | Cost models for work that has no KV | S3-M6 | Consequence of item 7 |
| 7 | First non-LLM runner kind | S3-M7 | Phase 1 "Phase 4+"; frozen `ExecuteKind` |
| 8 | Second non-LLM runner kind | S3-M8 | O-5 generalisation |
| 9 | Hot-swap under live traffic | S3-M9 | GPU OS §20 P5 |
| 10 | OCI `PluginSource` | S3-M10 | Phase 1 §Q3 |
| 11 | Zero-Persistence Auditor | S3-M11 | Stateless §6.6/§7; GPU OS P11 |
| 12 | Load/residency observability + Phase 3 exit gate | S3-M12 | Arch Rev O2 |

---

## 3. Non-goals

Each with the document that places it elsewhere. **Stated so scope creep is visible**, in the form
Phase 2 §2.1 used.

| Non-goal | Placed elsewhere by | Why not Phase 3 |
|---|---|---|
| Retrieval-quality services (query understanding, context distiller, evidence verification, hallucination detection) | GPU OS §13.1; Stateless §6.1 | Five of nine stages in a grounded turn are **desktop-side**. Eval-gated against a corpus the desktop serves |
| OCR / layout / table / vision pipelines | Stateless §6.2 | **Becomes a manifest drop after S3-M7/S3-M8.** Building it first means building it outside manifest, budget and admission |
| Speech — ASR, dictation, TTS | Stateless §6.5 | Same. `ExecuteKind.TRANSCRIBE` gets a producer here; the models are drops |
| MCP broker, three-plane MCP | GPU OS §9; Desktop §14; Stateless §6.6 | Requires the desktop's local servers to exist to be brokered away from |
| Agent runtime, workflow engine, Hermes | GPU OS §11; Desktop §16 | Depends on MCP and the desktop signer |
| Stateless turns · move the signer · move the stores · split GBrain | Stateless §9 P2–P5; GPU OS P6–P8 | All require a desktop that can hold a key and a store |
| Anything desktop | Desktop Runtime §29, its own 13-stage sequence | See [OAD-8](#oad-8--the-desktop-boundary) |
| Continuous batching, chunked-prefill policy, CUDA graph capture | Phase 2 §2.1 non-objectives | Engine-owned. We own admission above it |
| Local ANN index | Stateless §; Feasibility B6 | *"deferred until a corpus size actually demands it; brute force is exact"* — and the index is desktop-side |
| Paged KV, block tables, page-level preemption | — | **Blocked by [OAD-2](#oad-2--gpu-os-specifies-an-engine-the-runtime-does-not-use).** Not decided here |
| arm64 / `sm_121` / M0-b | Phase 2 completion §6.4 | **Phase 2 carry-over**, owed to the DGX Spark. Not re-scoped into Phase 3 |

---

## 4. Architectural principles

Inherited, not invented. Each is quoted or paraphrased from an approved document and constrains
every milestone below.

| # | Principle | Source |
|---|---|---|
| **AP-1** | **No model-specific logic.** No module may branch on a manifest value that identifies a model | Arch Rev §8.2; `test_no_model_specific_logic.py` |
| **AP-2** | **Do not declare a field, flag or metric with no consumer.** *"If nothing reads it, do not add it yet"* | Phase 2 agent brief; Arch Rev §15 |
| **AP-3** | **Fail closed.** A control that cannot evaluate refuses | Arch Rev §3; Phase 2 §20 |
| **AP-4** | **Stated, not derived.** A budget computed from a probe changes when the host does, without review | `base.toml` §; Arch Rev §6 |
| **AP-5** | **Measure, do not solve.** Per-model coefficients are weighed on hardware | Phase 2 completion §4.1 (M5b) |
| **AP-6** | **The manifest is the plugin.** Model identity lives in `/models`, never in source | Arch Rev §15.6 |
| **AP-7** | **One LLM engine.** `max_llm_residents = 1` as a configuration invariant | Feasibility B1; Arch Rev §15.5 |
| **AP-8** | **Eval-gate every quality-affecting addition** against the recorded corpus | GPU OS §13.2; Stateless §9 |
| **AP-9** | **Additive ABI only.** A field added after real runners exist is an `ABI_VERSION` bump | Arch Rev C5 |
| **AP-10** | **The engine owns batching; we own admission above it** | Phase 2 §2.1 |

---

## 5. Dependencies on Phase 2

**Frozen. Phase 3 consumes these and never redesigns them.**

| Frozen asset | What Phase 3 does with it | Regression detector |
|---|---|---|
| Runtime ABI | **Consumed, then additively extended at v2** ([§9.1.1](#911-abi-v1--v2--the-evolution-and-its-bounds)). `Chunk`, `execute` and GENERATE semantics unchanged | `ABI_VERSION`, 19 conformance checks |
| Process split | **Consumes.** New residents are engine-plane processes | Import-linter: `spark` ↛ `spark_engine` |
| Manifest architecture | **Extends additively** with fields Arch Rev §8.1 already approves | `extra="forbid"`; parser round-trip |
| Model Manager | **Consumes.** S3-M1 supplies the policy it asks; `enable`/`swap`/`drain` untouched | Existing manager tests |
| Budget authority | **Consumes.** S3-M6 adds a cost model *beside* the KV one | `engine_budget_resolved` `pool_source` |
| Admission | **Extends.** S3-M3/M4 add cost fidelity and fairness; the two-term path is untouched | Ledger-vs-device 5 % gate |
| Generic runners | **Consumes.** The simulator and real runners remain peers | Conformance suite |
| OpenAI-compatible runner | **Untouched.** Its conformance run must be unchanged by every S3 milestone | Conformance suite |
| Cancellation | **Untouched** | Hardware: KV freed within one decode step |
| KV accounting | **Untouched.** S3-M6 generalises *above* it | `test_the_priced_ledger_agrees_with_the_card_within_five_percent` |
| Exit gate | **Preserved.** Phase 2's gate keeps passing beside Phase 3's | `test_exit_gate.py` |
| GPU validation | **Extended, not replaced** | 7 hardware tests |
| **Measured KV coefficients** | **Authoritative.** `g = 13440`, `C_seq = 125829120`, floor `626052064` | M5b reconstruction gate, 0 % drift |
| Manifest-driven architecture | **Reinforced.** S3-M12's gate asserts zero diff outside `/models` | `test_no_model_specific_logic.py` |

!!! success "Additive is not redesign"
    S3-M6 adds a cost-model protocol **above** `TwoTermKVCostModel` without touching it. S3-M2 adds
    fields Arch Rev §8.1 approved in writing. S3-M7 gives an already-frozen `ExecuteKind` member its
    first producer. None changes a frozen contract; each completes one.

---

## 6. New capabilities

| Capability | Before Phase 3 | After Phase 3 |
|---|---|---|
| Residency | One pinned model; `tier` parsed and unread | Tier-driven load/evict, bounded, floor-accounted |
| Model kinds | `GENERATE` only; four `ExecuteKind` members with **no producer anywhere** | ≥ 3 kinds; new kinds are manifest drops |
| Cost | KV only | KV **plus** cost models for work that has none |
| Admission fairness | Token-linear bucket over prompt tokens | Quadratic-aware prefill cost + per-user prefill bucket |
| Bandwidth | `RunnerStats.bandwidth_bytes_per_step` present, **no consumer** | A ledger that reads it and a dispatch budget that respects it |
| Concurrency | `DispatchBudget` global; `max_concurrent_sequences` unconsumed | Per-model concurrency and MoE batch-width control |
| Identity | Production profile **exits 78 at boot** | Production boots under mTLS |
| Plugin sources | Filesystem only | Filesystem **and** OCI |
| Lifecycle | Load/unload at operator pace | Hot-swap under live traffic, zero dropped |
| Zero-persistence | A documented claim | An auditor that fails health when violated |

---

## 7. Milestones

Neutral identifiers per the numbering instruction. **Existing `P` and `M` identifiers are preserved
in references and never renamed** — [Appendix C](#appendix-c--milestone-graph) maps them.

---

### S3-M1 — Residency policy

| | |
|---|---|
| **Objective** | Give the residency state machine the policy that drives it |
| **Motivation** | Arch Rev §2.3: *"`policy.tier` is checked only for internal consistency against `idle_timeout_s`. Nothing reads it to decide what to load."* §7: *"The state machine is complete; the policy that drives it is not yet written, and §7 specifies it."* Recorded as an obligation for Phase 2 and not discharged |
| **Design** | A `ResidencyPolicy` component consulted by `ModelManager` before every enable and on an idle tick. Encodes exactly the rules Arch Rev §7.1 specifies: `PINNED` loads at boot and never evicts; `WARM` loads on demand and evicts after `idle_timeout_s`; `COLD` evicts immediately after drain. `max_llm_residents = 1` is a **configuration invariant** (AP-7), not a runtime check. Eviction is at **process granularity** (Feasibility B8). Each resident charges the measured per-process floor to reserve — with N residents this becomes arithmetic the runtime must do, where with one it was a comment |
| **Affected modules** | `spark/models/manager.py` (consult, do not reimplement) · **new** `spark/models/residency.py` · `spark/config/settings.py` (`max_llm_residents`, non-LLM resident bound) · `spark_engine/memory.py` (floor × residents). **Not** `interfaces/` |
| **Dependencies** | None |
| **Implementation order** | 1st — S3-M6, S3-M7, S3-M9 all require multi-residency to mean something |
| **Acceptance criteria** | A `WARM` model loads on demand and evicts on idle without disturbing the `PINNED` one · a second LLM is **refused, not queued** · N residents reserve N floors · `tier`, `idle_timeout_s`, `warmup_prompts` all have a reader |
| **Tests required** | Unit: each tier's transitions on a fake clock · property: no eviction sequence can evict `PINNED` · unit: `max_llm_residents` refusal is fail-closed · integration: floor arithmetic against `engine_budget_resolved` · architecture: no branch on `metadata.family` |
| **Completion gate** | `pytest -m gpu`: two residents (LLM pinned + one warm non-LLM stub), idle eviction observed, device reconciliation within 5 % across the transition |
| **Risk** | **MEDIUM** — eviction under load collapses TTFT. Mitigated: `PINNED` is never evictable, and S3-M9's gate is zero dropped requests |

---

### S3-M2 — Manifest completion

| | |
|---|---|
| **Objective** | Implement the manifest fields the Architecture Revision approved and Phase 0 deferred |
| **Motivation** | Phase 0 completion §: *"Manifest additive fields (C1, C3, C4) ⏳ Deferred."* Arch Rev §8.1 approves four fields; **none exists in `manifest.py`**. C1's `kv_element_bytes` is the input to the §8.3 cross-check, which is why that check has never fired |
| **Design** | Add `metadata.family` (C3, **never read on a decision path**), `runtime.tokenizer` (C3), `resources.kv_element_bytes` (C1), `policy.max_batch_width` (C4, `≤ max_concurrent_sequences`). Implement the §8.3 geometry cross-check **subject to [OAD-3](#oad-3--the-83-geometry-rule-cannot-express-this-deployment)** — as specified the rule would refuse the shipped, hardware-verified manifest, so this milestone **cannot proceed past the cross-check until OAD-3 is ruled on**. The four fields themselves are unblocked. Also carries the ratification question for `local_n_kv_heads` / `local_head_dim` ([OAD-5](#oad-5--unratified-iswa-geometry-fields)) |
| **Affected modules** | `spark/models/manifest.py` · `models/*/model.yaml` · `tests/architecture/test_no_model_specific_logic.py` (extend to assert no decision-path read of `family`) |
| **Dependencies** | Fields: none. **Cross-check: blocked on OAD-3** |
| **Implementation order** | 1st, parallel with S3-M1 and S3-M5 |
| **Acceptance criteria** | Four fields parse, round-trip and are covered · `max_batch_width ≤ max_concurrent_sequences` enforced · an architecture test fails if any module branches on `family` · the shipped manifest still loads on hardware and M5b's gate still passes at 0 % drift |
| **Tests required** | Parser accept/reject per field · consistency rule mutation-proven · architecture test for `family` · regression: M5b reconstruction unchanged |
| **Completion gate** | Full suite green; hardware gate unchanged; **OAD-3 ruled before the cross-check merges** |
| **Risk** | **LOW** for the fields. **HIGH** for the cross-check — implementing §8.3 as written is the one action in Phase 3 that would cause a regression |

---

### S3-M3 — Prefill cost fidelity and per-user fairness

| | |
|---|---|
| **Objective** | Charge prefill what it costs, and make fairness cover the resource that actually saturates |
| **Motivation** | Arch Rev C2: *"`Cost` is prompt tokens, not the FLOP estimate. Prefill is quadratic; a token-linear bucket undercharges long contexts, which is the exact case the bucket exists to control. At Gemma 4's 256K window the error is large."* Phase 2 §: *"The FLOP-based cost model (C2) stays deferred."* Feasibility B10: fairness is specified over two of four scarce resources; the fix is *"Per-user prefill token bucket. **Not** DRF"* |
| **Design** | Replace the token-linear `Cost` with a quadratic-aware prefill estimate per GPU OS §21.1, and add a **per-user prefill token bucket** at admission. Under the current engine there is no page-level preemption ([OAD-2](#oad-2--gpu-os-specifies-an-engine-the-runtime-does-not-use) consequence), so admission is the only place fairness can be enforced — which is what makes B10 load-bearing rather than optional. Explicitly **not** DRF, per B10 |
| **Affected modules** | `spark/scheduler/request.py` (`Cost`) · `spark/scheduler/admission.py` · `spark/config/settings.py` (bucket rate/burst) |
| **Dependencies** | None. Pairs naturally with S3-M4 |
| **Implementation order** | After S3-M2 (so `max_batch_width` exists for S3-M4), independent otherwise |
| **Acceptance criteria** | A 200k prompt is charged super-linearly relative to a 2k one · one user's long prefill cannot starve others · the bucket is per-user, not global · no DRF |
| **Tests required** | Property: cost is monotonic and super-linear in prompt length · unit: bucket refill/burst on a fake clock · unit: one tenant exhausting its bucket does not affect another · regression: existing admission tests unchanged |
| **Completion gate** | GPU OS §8.1's eight-user worst case meets its latency table on the H200: a concurrent 200k prefill does not push the seven interactive sessions outside p95 budget |
| **Risk** | **MEDIUM** — a too-aggressive bucket rejects legitimate long-context work. Mitigated by making rate/burst configuration, stated not derived (AP-4) |

---

### S3-M4 — Bandwidth ledger and per-model concurrency

| | |
|---|---|
| **Objective** | Give the bandwidth field a consumer and the concurrency field a gate |
| **Motivation** | Two of the five "declared control with no consumer" defects Arch Rev §15 named. **C5/O3:** the field was added in Phase 2 exactly as recommended — *"the ledger itself can defer to P3, but the field should be added now"* — and `RunnerStats.bandwidth_bytes_per_step` is present, documented, conformance-asserted, and **read by nothing**. **C4:** *"`max_concurrent_sequences` is declared and unconsumed; `DispatchBudget` is global."* GPU OS §1.4 requires batch width be treated as a **latency** control: ~2.2 GB/step at batch 1 against ~15 GB/step once the expert union closes at batch ~32 |
| **Design** | A bandwidth ledger in the engine, fed by `RunnerStats`, that the dispatch budget consults. `DispatchBudget` gains a per-model concurrency cap from `policy.max_concurrent_sequences` and a batch-width cap from `policy.max_batch_width` (S3-M2). Phase 2 §663 already names this as the intended change |
| **Affected modules** | `spark_engine/memory.py` or a new `spark_engine/bandwidth.py` · `spark/scheduler/dispatch.py` (`DispatchBudget`) · `spark/observability/metrics.py` |
| **Dependencies** | **S3-M2** (`max_batch_width`) |
| **Implementation order** | After S3-M2; alongside S3-M3 |
| **Acceptance criteria** | The ledger's reported bandwidth tracks `RunnerStats` · dispatch respects both caps · exceeding `max_batch_width` is refused, not clamped silently · **no module branches on `metadata.family`** to obtain either cap (AP-1) |
| **Tests required** | Unit: ledger accumulation and decay · unit: dispatch refuses above cap · property: cap is never exceeded under random arrival · architecture: caps come from the manifest, not from source |
| **Completion gate** | On hardware: measured step latency degrades as GPU OS §1.4 predicts as batch width rises, and the cap holds the model below the knee |
| **Risk** | **MEDIUM** — the batch-width knee is model-specific and must live in the manifest, never in code. AP-1 is the guard |

---

### S3-M5 — mTLS identity

| | |
|---|---|
| **Objective** | Make the production profile a thing that boots |
| **Motivation** | `docker-compose.yml`, verbatim: *"Under the production profile the runtime **fails closed at boot until mTLS ships** (Phase 1 §14 Q4): `identity_mode=mutual_tls` constructs a provider that raises, and the process exits 78. That is the design working, not a defect."* It has been the design working for two phases. GPU OS §20 P1 bundles mTLS with the gateway; the gateway shipped and mTLS did not |
| **Design** | Implement the `mutual_tls` identity provider behind the existing `IdentityProvider` seam. `identity_mode=fake` remains development-only and remains refused under production (AP-3). Certificate material is deployment configuration, never baked into an image |
| **Affected modules** | `spark/gateway/identity.py` (or the existing provider module) · `spark/config/settings.py` · `docker-compose.yml` (mount only; no assertion weakened) |
| **Dependencies** | None — **schedulable at any point, and it unblocks a production profile that has not booted since Phase 1** |
| **Implementation order** | 1st, parallel with S3-M1 and S3-M2 |
| **Acceptance criteria** | Production compose boots · a client without a valid certificate is refused **at the gateway, not at the route** · `identity_mode=fake` under production still refuses · the dev overlay is unchanged and still boots GPU-less |
| **Tests required** | Unit: provider construction under each mode · integration: production graph boots · integration: unauthenticated client refused before routing · `test_compose_stateless.py` unchanged |
| **Completion gate** | `docker compose -f docker-compose.yml up` reaches ready without the dev overlay |
| **Risk** | **LOW** technically, **MEDIUM** operationally — certificate lifecycle is a deployment concern this milestone must document but not automate |

---

### S3-M6 — Cost models for work without KV

| | |
|---|---|
| **Objective** | Let the budget authority price a runner that holds no KV cache |
| **Motivation** | Prerequisite for S3-M7, and a direct consequence of Phase 1's *"non-LLM runners (Phase 4+)"* seam. `TwoTermKVCostModel` prices `n_tokens × g + C_seq`. An embedding runner given 512 passages has no sequences, no KV, and a working set that scales with batch × length × hidden size. Pricing it with the KV model reserves arithmetic that describes nothing — the failure mode AP-2 and Arch Rev §15 both name |
| **Design** | A `CostModel` protocol **above** `KVCostModel`, with one question: *given this request shape, how many bytes*. `TwoTermKVCostModel` becomes its first implementation and is **not modified**. The manifest names which model applies, exactly as it already names `runner_kind`. Coefficients live in the manifest and are **measured, not solved** (AP-5) |
| **Affected modules** | `spark/interfaces/memory.py` (additive protocol) · **new** `spark/memory/cost.py` (registry) · `spark/models/manifest.py` (`resources.cost_model`) · `spark_engine/memory.py` (dispatch). **`kv_cost.py` unchanged** |
| **Dependencies** | S3-M1 (multi-residency), S3-M2 (manifest) |
| **Implementation order** | Before S3-M7. **Adding a cost model after a non-LLM runner exists means that runner was priced by something — and that something would be a branch** |
| **Acceptance criteria** | The KV path is byte-identical before and after · a manifest naming an unknown cost model is **refused at parse, not at load** · no `if runner_kind == …` on any pricing path |
| **Tests required** | Regression: M5b device-reconstruction gate at **0 % drift** · unit: registry resolution and refusal · architecture: no branch on `runner_kind` or `family` in `memory/` · property: every registered model is total on its declared domain |
| **Completion gate** | Phase 2's hardware gates unchanged; new cost model exercised by a fixture |
| **Risk** | **HIGH** — this is where model-specific logic will try to enter. Arch Rev §8.2 and the architecture test are the guards |

---

### S3-M7 — First non-LLM runner kind

| | |
|---|---|
| **Objective** | Give one of the four unused `ExecuteKind` members its first producer |
| **Motivation** | `ExecuteKind.EMBED`, `.RERANK`, `.TRANSCRIBE` and `.OCR` are **constructed nowhere** in the repository; `Modality.EMBEDDING` and `.RERANK` are equally unreachable. The ABI vocabulary for this was frozen in Phase 1 and shipped in Phase 2 with no producer. Phase 1 diagrams the runners as *"Phase 4+"*; Stateless §6 catalogues them |
| **Design** | A gateway route, an admission path priced by S3-M6, a manifest, and a second `EngineTransport` implementation — **through the same five-method ABI**. The conformance suite gains a profile for the kind: the kind-agnostic checks must pass **unchanged**, and kind-specific ones are **added, never substituted**. Which kind is chosen is [OAD-6](#oad-6--which-kind-goes-first) |
| **Affected modules** | `spark/gateway/routes/` (new route) · `spark_engine/` (new transport) · `spark/plugins/conformance.py` (additive profile) · `models/<kind>.yaml` |
| **Dependencies** | S3-M6, S3-M2, S3-M1 |
| **Implementation order** | After S3-M6 |
| **Acceptance criteria** | A real model of the chosen kind loads through `ModelManager`, is priced by admission, appears in the residency table, evicts on idle, returns correct output · its memory reconciles against `nvidia-smi` within **5 %** — the M5b bar · the 19 existing conformance checks are untouched |
| **Tests required** | Conformance profile for the kind · integration through the real `ModelManager` · hardware: load, serve, reconcile · regression: LLM conformance run unchanged |
| **Completion gate** | `pytest -m gpu` — the new kind serves beside the pinned LLM, both reconcile |
| **Risk** | **HIGH** — see the sidecar warning below |

!!! danger "Do not build these as HTTP sidecars beside the runtime"
    The workstation already runs bge-m3 on `:8220` and bge-reranker-v2-m3 on `:8221` as independent
    containers, and pointing at them would be quicker. That path bypasses the manifest, the budget
    authority and admission — **the three things this architecture exists to enforce** — and it is
    how a plane that looks general becomes general only for the models someone remembered to wire.
    They enter as manifests or they do not enter.

---

### S3-M8 — Second non-LLM runner kind

| | |
|---|---|
| **Objective** | Prove S3-M7 was not special-cased |
| **Motivation** | Phase 2 objective **O-5** — *"a second model family is a manifest drop"* — extended to kinds. A generalisation asserted once is a claim; asserted twice by different work it is a property |
| **Design** | A second kind, built **deliberately after** S3-M7 was declared general, ideally by a different person or on a different day. **If S3-M8 requires any code change outside `/models` and its own transport, then S3-M7 leaked model-specific knowledge and both are wrong** |
| **Affected modules** | `models/<kind2>.yaml` · one transport. **Nothing else — that is the acceptance criterion** |
| **Dependencies** | S3-M7 |
| **Implementation order** | After S3-M7. **Must not be merged into S3-M7** — its entire value is being a second instance |
| **Acceptance criteria** | Zero diff outside `/models` and the new transport · same reconciliation bar |
| **Tests required** | Conformance profile · hardware load/serve/reconcile · **an architecture test over the diff** asserting the zero-diff property |
| **Completion gate** | Hardware, plus the diff assertion |
| **Risk** | **LOW** technically; its value is diagnostic |

---

### S3-M9 — Hot-swap under live traffic

| | |
|---|---|
| **Objective** | Swap a resident model with zero dropped requests |
| **Motivation** | GPU OS §20 P5 exit gate, verbatim: *"Model swapped under live traffic, zero dropped requests."* `ModelManager` already owns `swap` and `drain`; **what is unproven is that a swap under load drops nothing** |
| **Design** | No new mechanism. A swap is a residency transition, so S3-M1's policy owns the decision and the manager owns the steps. This milestone is predominantly a **test and a proof**, plus whatever drain-ordering defects the proof exposes |
| **Affected modules** | `spark/models/manager.py` (only if the proof exposes a defect) · new hardware test |
| **Dependencies** | S3-M1, S3-M7 (a second resident makes the swap meaningful) |
| **Implementation order** | After S3-M7 |
| **Acceptance criteria** | 100 requests in flight across a swap · **zero dropped** · **zero served by the wrong digest** · the fence prevents a late reply from the old resident landing as the new one's |
| **Tests required** | Hardware: concurrent load across a swap · unit: fencing on stale replies · property: no interleaving admits against a draining resident |
| **Completion gate** | The GPU OS P5 gate, on hardware |
| **Risk** | **MEDIUM** — drain ordering is the classic source of silent wrong-model replies. The digest assertion is the detector |

---

### S3-M10 — OCI plugin source {#s3-m10--oci-plugin-source}

| | |
|---|---|
| **Objective** | A second `PluginSource` |
| **Motivation** | Phase 1 §Q3: *"OCI pull becomes a second `PluginSource` implementation in Phase 5. … Phase 5 adds a class and changes one line of `bootstrap/container.py`."* Phase 2 §1276 repeats it. **This milestone finds out whether that estimate was true** — which is itself worth knowing about the abstraction |
| **Design** | An `OciPluginSource` behind the existing protocol. The manifest schema and the ABI are **identical under both sources**, per Phase 1 §Q3. **Signature verification is not source-specific.** `PluginSource` supplies artefact bytes and *"interprets nothing"*; verification is performed by a separate `SignatureVerifier` abstraction that `PluginRegistry` holds as an independent collaborator. Verification is therefore **independent of the artefact source** — both are verified by the same verifier over the same bytes, so identical refusal semantics (AP-3) hold **by construction rather than by parallel implementation** |
| **Affected modules** | **new** `spark/models/sources/oci.py` · `spark/bootstrap/container.py` (one line, per the estimate) |
| **Dependencies** | S3-M2 |
| **Implementation order** | Any time after S3-M2; fully parallel |
| **Acceptance criteria** | The same manifest enables from a registry and from disk · an unsigned artefact is refused under production **from both** · `bootstrap/container.py` changes by approximately one line — **if it does not, record why**, because that is a finding about the abstraction |
| **Tests required** | Unit: source resolution and layout parsing · **contract: both sources against one parameterised suite** · integration: identical enable path, identical digest and identical signature refusal from both · architecture: the registry depends on the protocol, and only the composition root names a concrete source |
| **Completion gate** | Both sources green in the same test run |
| **Risk** | **LOW** |

---

### S3-M11 — Zero-Persistence Auditor

| | |
|---|---|
| **Objective** | Turn the zero-persistence claim into an enforced control |
| **Motivation** | Stateless §6.6 specifies it as a service whose purpose is *"asserts read-only rootfs, tmpfs-only scratch, no volume mounts, content-free logs; **fails health if violated**"* — described there as *"the guarantee's enforcement"*. GPU OS §20 P11 makes it a phase with privacy metrics in CI. Stateless §9 P1 makes it the **first** migration step. `tests/architecture/test_compose_stateless.py` asserts the compose shape |
| **Design** | An **observational** sidecar with host visibility exposing `/health`, per Stateless §6.6. It instantiates the existing `HealthRegistry`, registers the existing `ZeroPersistenceAuditor`, and serves `/health`. It does **not** supervise, restart, proxy, or manage Spark. The completion-gate metric is `privacy_writable_persistent_mounts` (see [Appendix E](#appendix-d--open-architectural-decisions) / F-3: GPU OS P11's `disk_writes_outside_tmpfs_total` was refused in-tree) |
| **Affected modules** | `spark/hostguard/sidecar.py` · `docker-compose.yml` (add sidecar; **no existing assertion weakened**) · CI `scripts/ci_auditor_gate.sh` |
| **Dependencies** | None |
| **Implementation order** | Any time; parallel |
| **Acceptance criteria** | A deliberate host violation turns sidecar health red · `privacy_writable_persistent_mounts == 0` on a compliant host · the auditor itself writes nothing durable · independent lifecycle from Spark |
| **Tests required** | Integration: induced violation detected · integration: clean run stays green · lifecycle independence · `test_compose_stateless.py` still passes with the sidecar present · CI gate |
| **Completion gate** | `privacy_writable_persistent_mounts == 0` under the CI auditor gate (compliant host) |
| **Risk** | **LOW** |

---

### S3-M12 — Load observability and the Phase 3 exit gate

| | |
|---|---|
| **Objective** | Close Arch Rev O2, and prove the phase's central property on hardware |
| **Motivation** | **O2:** *"No metrics for model load duration, weight bytes by digest, or KV pool occupancy at load time."* With multi-residency those become the primary operational signals. **The gate:** Phase 2's exit gate proved a placeholder could not pass. Phase 3's must prove a plane that is general *only for models someone remembered to wire* cannot pass |
| **Design** | Three metric families, plus the gate below |
| **Affected modules** | `spark/observability/metrics.py` · `spark/models/manager.py` (emit) · new hardware test |
| **Dependencies** | **All of S3-M1 … S3-M11** |
| **Implementation order** | Last |
| **Acceptance criteria** | See the gate |
| **Tests required** | Metric presence and labelling · the gate test |
| **Completion gate** | See below |
| **Risk** | **LOW** |

> **The Phase 3 exit gate.** With the LLM pinned and resident, a **third** runner kind — one this
> repository has never loaded, chosen to be neither S3-M7's nor S3-M8's — enables from a **manifest
> drop alone**, is admitted and priced through the same admission path, appears in the residency
> table, evicts on idle, returns correct output, reconciles against `nvidia-smi` **within 5 %**, and
> survives a hot-swap of the LLM beside it. **Zero diff outside `/models` and that kind's transport.**

| Gate clause | Enforced by |
|---|---|
| Runs on hardware | `@pytest.mark.gpu`, under `gpurun` |
| A kind never loaded before | Neither S3-M7's nor S3-M8's choice |
| Priced through admission | Ledger-vs-device within 5 % — the M5b bar |
| Zero diff outside `/models` | Architecture test over the diff, as O-5 |
| No model-specific logic | `test_no_model_specific_logic.py`, extended in S3-M2 |
| Residency honoured | Idle eviction observed within `idle_timeout_s` |
| Survives a swap | S3-M9's zero-dropped assertion, with the third kind resident |

---

## 8. Milestone dependencies

See [Appendix B](#appendix-b--dependency-graph) and [Appendix C](#appendix-c--milestone-graph).

**Critical path:** `S3-M2 → S3-M6 → S3-M7 → S3-M8 → S3-M12`, with `S3-M1` required before S3-M6.
**Fully parallel from day one:** S3-M1, S3-M2, S3-M5, S3-M11.
**Blocked on an Open Architectural Decision:** S3-M2's cross-check (OAD-3), S3-M7's kind choice
(OAD-6).

---

## 9. Interfaces

### 9.1 Reused unchanged

`ModelRunner` (five methods) · `RunnerStats` · `LoadProfile` · `DeviceProbe` · `EngineHost` ·
`KVCostModel` / `KVSpec` · `MemoryBudgetManager` · `PluginSource` · `ManifestParser` ·
`CompletionStream` · `EngineTransport` · `Frame` / `FrameKind` · `CancelToken` · `ExecuteKind` ·
`Modality` · `Feature` · `RunnerKind`.

!!! danger "CORRECTED — this section claimed no ABI evolution, and implementation disproved it"
    **The original claim, struck:** *"`EMBED`, `RERANK`, `TRANSCRIBE`, `OCR`, `Modality.EMBEDDING`
    and `Modality.RERANK` are already in the frozen vocabulary. S3-M7 and S3-M8 give existing
    members a producer. No ABI version bump is required by any milestone in this phase."*

    Half of that is still true. `ExecuteKind` and `Modality` **are** reused rather than extended,
    and S3-M7 does give a frozen member its first producer.

    **The conclusion drawn from it was wrong.** The claim was reached by checking what a caller
    could *ask for* and never checking what a runner could *return*. `execute` yields
    `AsyncIterator[Chunk]`, and `Chunk` carries `sequence`, `text`, `tokens` and `finish`. An
    embedding is a float vector. **There was no field for the answer**, so a milestone that
    "only gave an existing member a producer" could not actually produce anything.

    Caught at the S3-M7 implementation review, before code was written. See
    [Appendix F](#appendix-f--architecture-corrections) for the full record.

### 9.1.1 ABI v1 → v2 — the evolution, and its bounds {#911-abi-v1--v2--the-evolution-and-its-bounds}

`ABI_VERSION` is **2**. Two additive methods and two additive types:

| Addition | Why |
|---|---|
| `Embedding` · `EmbeddingResult` | An embedding result is not a streamed text increment |
| `ModelRunner.embed()` | A separate method, not a widened `execute` return |
| `ModelRunner.warmup()` · `EngineTransport.warmup()` | Warming is protocol-specific; the manager was hardcoding `ExecuteKind.GENERATE` |

**Why `Chunk` remained unchanged.** Two alternatives were rejected. Adding an `embedding` field to
`Chunk` would have put a vector in a type whose every other field describes streamed text —
`tokens` and `finish` would describe nothing on an embedding chunk. Encoding the vector into
`Chunk.text` would have put a float array in the field the redaction layer treats as tenant
content, and left `tokens` meaningless. `Chunk` is the correct result type **for `GENERATE`**; the
mistake was assuming it was the correct result type for everything.

**Why `embed` is a new method rather than a widened return.** Changing `execute` to yield
`Chunk | EmbeddingResult` would force every existing caller to narrow — which is precisely the
alteration to GENERATE semantics this evolution had to avoid. A separate method leaves `execute`
byte-for-byte as it was.

**Why the version was incremented at all.** Nothing a generating runner already did behaves
differently. But the *method set* grew, and a runner implementing only the previous five no longer
conforms — which is a breaking change for an implementation. **AP-9** and Arch Rev **C5** both say
so directly: *"adding a field to the ABI once real runners exist is an `ABI_VERSION` bump."* Real
runners now exist. Not bumping would have left `describe().abi_version` reporting conformance to a
contract the build no longer implements.

**Why this stays backward compatible for existing manifests.** `Runtime.min_abi` refuses a manifest
requiring **more** than the build implements — `min_abi > ABI_VERSION` is the refusal. A manifest
declaring `min_abi: 1` is satisfied by a v2 build, so **every artefact written against v1 remains
admissible unchanged.** The gate direction was verified before the constant was touched.

!!! note "A pinned literal is not a version check"
    Six test files pinned `abi_version=1` rather than referencing `ABI_VERSION`. None was a
    deliberate negative case — all described a conformant runner — so a legitimate evolution
    failed four conformance suites for a reason unrelated to conformance. They now track the
    constant.

### 9.2 New

| Interface | Milestone | Kind |
|---|---|---|
| `ResidencyPolicy` | S3-M1 | New protocol, control plane |
| `CostModel` (above `KVCostModel`) | S3-M6 | New protocol, additive |
| `BandwidthLedger` | S3-M4 | New, engine plane |
| `IdentityProvider` — `mutual_tls` implementation | S3-M5 | Existing seam, new implementation |
| `OciPluginSource` | S3-M10 | Existing protocol, new implementation |
| Per-kind `EngineTransport` implementations | S3-M7, S3-M8 | Existing protocol |

---

## 10. Manifest / schema additions

**All additive. All approved in Arch Rev §8.1 except where noted.**

| Field | Type | Required | Source | Milestone |
|---|---|---|---|---|
| `metadata.family` | string | Optional | §8.1 (C3) | S3-M2 |
| `runtime.tokenizer` | string | Optional | §8.1 (C3) | S3-M2 |
| `resources.kv_element_bytes` | rational | Optional | §8.1 (C1) | S3-M2 |
| `policy.max_batch_width` | positive int | Optional | §8.1 (C4) | S3-M2 |
| `resources.cost_model` | enum | Optional, defaults to the KV model | **Not in §8.1** — [OAD-7](#oad-7--cost_model-is-not-an-approved-manifest-field) | S3-M6 |
| `resources.iswa.local_n_kv_heads` | positive int | Optional | **Shipped in Phase 2, unratified** — [OAD-5](#oad-5--unratified-iswa-geometry-fields) | S3-M2 |
| `resources.iswa.local_head_dim` | positive int | Optional | **Shipped in Phase 2, unratified** — [OAD-5](#oad-5--unratified-iswa-geometry-fields) | S3-M2 |

**Forbidden by §8.2, restated:** no field the scheduler branches on by value · no `weights_path` or
engine-specific tuning block · no optional KV **cost terms** (`kv_bytes_per_token` and
`kv_seq_const_bytes` remain mandatory).

---

## 11. Runtime interactions

```mermaid
sequenceDiagram
    participant OP as Operator
    participant REG as PluginSource<br/>(fs · OCI)
    participant MM as ModelManager
    participant RP as ResidencyPolicy<br/>S3-M1
    participant AD as Admission
    participant BA as Budget authority
    participant EN as Engine process

    OP->>REG: drop model.yaml + signature
    MM->>REG: scan · parse · verify
    MM->>RP: should this be resident?
    RP-->>MM: yes / refuse (max_llm_residents)
    MM->>BA: reserve(weights + floor + CostModel.estimate)
    Note over BA: S3-M6 selects the cost model<br/>from the manifest, never from a branch
    BA-->>MM: granted
    MM->>EN: spawn via runner_kind transport
    EN-->>MM: READY

    OP->>AD: request (any ExecuteKind)
    AD->>AD: prefill cost (S3-M3) · bandwidth (S3-M4)
    AD->>BA: admit?
    BA-->>AD: yes
    AD->>EN: execute
```

**Unchanged:** the ABI, the IPC frames, cancellation, the two-term KV path, the process split.

---

## 12. Desktop interactions

**None. Phase 3 has no desktop dependency and introduces none** — see [OAD-8](#oad-8--the-desktop-boundary).

Interactions that *will* exist are recorded so Phase 3 does not foreclose them:

| Future interaction | Owner | Phase 3 obligation |
|---|---|---|
| Desktop supplies `conversation_history` per turn (Stateless §9 P3) | Desktop | Do not add server-side session state |
| Desktop signs `ActionIntent`; server emits unsigned (Stateless §9 P2) | Desktop | Do not add a server-side signer |
| Desktop owns vector index, BM25, fusion, citation→bbox (GPU OS §13.1) | Desktop | Do not move retrieval server-side |
| Desktop tokenizes with the server's tokenizer (Arch Rev C3) | Both | **S3-M2's `runtime.tokenizer` is the field that makes this possible** |

---

## 13. GPU interactions

| Interaction | Milestone | Note |
|---|---|---|
| Multiple resident processes on one device | S3-M1 | `max_llm_residents = 1` (AP-7); non-LLM residents bounded separately |
| Per-process device attribution | S3-M1, S3-M7, S3-M12 | `SubprocessTransport.pid` + `nvidia-smi --query-compute-apps`, the Phase 2 mechanism |
| Per-process floor × N residents | S3-M1 | Measured `626052064` (`670092256` at `-np 1`), to `SPARK_ENGINE_RESERVE_BYTES` |
| Bandwidth measurement per decode step | S3-M4 | From `RunnerStats`, not from a probe |
| Batch-width latency knee | S3-M4 | GPU OS §1.4; manifest-supplied |
| Device reconciliation within 5 % | every GPU milestone | The M5b bar |
| Paged KV / block tables | **none** | **Blocked on [OAD-2](#oad-2--gpu-os-specifies-an-engine-the-runtime-does-not-use)** |

---

## 14. Testing strategy

Inherited from Phase 2 and extended. **No milestone completes on a diff review.**

| Layer | What it proves | Phase 3 additions |
|---|---|---|
| Unit | Logic, on fake clocks | Residency transitions, cost registry, ledger, buckets |
| Property | Invariants under random input | `PINNED` never evicted; caps never exceeded; cost monotonic |
| Architecture | Layering and model-agnosticism | `family` never on a decision path; **zero-diff-outside-`/models`** |
| Contract / conformance | The ABI is satisfiable by peers | Per-kind profiles, **additive to the 19** |
| Integration | The real graph boots | Production profile under mTLS |
| **Hardware (`-m gpu`)** | What only a device shows | Multi-residency, per-kind reconciliation, swap under load, batch-width knee |
| Mutation | The test would fail if the control were removed | Required for **every** fail-closed gate, per Phase 2 practice |

**Quality gates every milestone preserves:** existing suite green · `mypy` clean · `ruff check` 0 ·
`ruff format` clean · **10/10 import-linter contracts** · no Phase 2 regression.

---

## 15. Exit criteria

Phase 3 is complete when **all** hold:

1. S3-M12's gate passes on hardware.
2. **No manifest field declared by an approved document remains without a consumer** — the Arch Rev §15 defect class is empty for the server plane.
3. `ExecuteKind` has no member without a producer, **or** each remaining member has a recorded owner and phase.
4. The production compose profile boots.
5. Phase 2's gates all still pass, unchanged.
6. `mypy` clean, `ruff` 0, formatting clean, 10/10 import-linter.
7. Every Open Architectural Decision in [Appendix D](#appendix-d--open-architectural-decisions) is **ruled on** — resolved or explicitly accepted as open **with a named owner**.

---

## 16. Risks

| # | Risk | Sev | Mitigation | Source |
|---|---|---|---|---|
| P3-R1 | Non-LLM runners built as sidecars, bypassing manifest/budget/admission | **HIGH** | S3-M8 exists to detect it; S3-M12 asserts zero diff outside `/models` | AP-6 |
| P3-R2 | Cost models become a branch on `runner_kind` or `family` | **HIGH** | Arch Rev §8.2; architecture test extended in S3-M2 | AP-1 |
| P3-R3 | §8.3 implemented as written; rejects a verified manifest | **HIGH** | **Gated on OAD-3.** S3-M2's cross-check must not merge before the ruling | OAD-3 |
| P3-R4 | GPU OS §3/§5 read as current; paged KV attempted | **MEDIUM** | **OAD-2**; a documentation banner is the proposed fix | OAD-2 |
| P3-R5 | Residency evicts under load; TTFT collapses | **MEDIUM** | `PINNED` never evictable; S3-M9's zero-dropped gate | S3-M1 |
| P3-R6 | mTLS slips; production stays unbootable | **MEDIUM** | S3-M5 has **no dependencies** — schedulable immediately | S3-M5 |
| P3-R7 | Prefill bucket too aggressive; legitimate long context refused | **MEDIUM** | Rate/burst stated as configuration, not derived | AP-4 |
| P3-R8 | Phase 4 pressure pulls retrieval work forward before the plane is general | **MEDIUM** | §3, with a document cited per item | §3 |
| P3-R9 | OQ-1 unclosed, so the geometry check stays advisory indefinitely | **MEDIUM** | Every new model's coefficients **weighed**, never solved | AP-5 |
| P3-R10 | Multi-residency exposes a device-attribution defect on a shared cluster | LOW | Per-process attribution, the Phase 2 mechanism | §13 |
| P3-R11 | arm64 / M0-b still unanswered; Phase 3 verified only on H200 | LOW **for this phase** | Phase 2 carry-over; coefficients are per-model, not per-card | Phase 2 §6.4 |

---

## 17. Deferred work

Carried out of Phase 3 **with a reason and a destination**.

| Item | Source | Deferred to | Reason |
|---|---|---|---|
| Retrieval-quality services | Stateless §6.1; GPU OS §13 | Phase 4 | Desktop-blocked; eval-gated |
| Document-understanding services | Stateless §6.2 | Phase 4 | **Manifest drops after S3-M8** |
| Speech services | Stateless §6.5 | Phase 4 | Manifest drops after S3-M8 |
| MCP broker, three-plane MCP | GPU OS §9; Desktop §14 | Phase 4 | Desktop-blocked |
| Agent runtime, workflow engine | GPU OS §11; Desktop §16 | Phase 4 | Depends on MCP + desktop signer |
| Stateless turns · signer · stores · GBrain split | Stateless §9 P2–P5 | Phase 4 | Desktop-blocked |
| Local ANN index | Stateless §; Feasibility B6 | When corpus demands | *"brute force is exact"*; desktop-side |
| Continuous batching, CUDA graphs, chunked prefill | Phase 2 §2.1 | Not planned | Engine-owned (AP-10) |
| Paged KV, block tables, preemption | GPU OS §3.2 | **Undecided** | **OAD-2** |
| M0-b, arm64 M7 | Phase 2 §6.4 | Phase 2 carry-over | Hardware-blocked |
| CX-3 — interactive SLO vs long-context | ARB §10 | **Undecided** | **OAD-4** |
| Multi-Spark scale-out | GPU OS §18 | Phase 5+ | Out of scope at this scale |

---

## 18. Future phases

**Proposed shape only — not a commitment, and dependent on [OAD-1](#oad-1--no-unified-sequence-exists).**

| Phase | Theme | Unblocked by |
|---|---|---|
| Desktop programme | Desktop Runtime §29 Stages 0–12 | Independent; runs in parallel |
| Phase 4 | Retrieval quality, document understanding, speech, MCP, agent | Phase 3 (kinds are drops) **and** the desktop |
| Phase 5+ | Multi-Spark scale-out; OCI ecosystem maturity | Phase 4 |

---

## Appendix A — Traceability matrix {#appendix-a--traceability-matrix}

**Nothing appears in this roadmap unless it appears here.** `†` marks an item where the source
document's own status is contradicted by a conflict in Appendix D.

| ID | Work item | Source document | § | Quotation / summary | Status in code | Blocked by | Milestone |
|---|---|---|---|---|---|---|---|
| T-01 | Residency policy | Architecture Revision | §7, §7.1, §2.3 | *"The state machine is complete; the policy that drives it is not yet written, and §7 specifies it"* | `ResidencyTier` validated for consistency only | — | S3-M1 |
| T-02 | `tier` / `idle_timeout_s` / `warmup_prompts` consumers | Architecture Revision | §2.3 | *"Must drive a residency policy that does not yet exist"* | Parsed, unread | — | S3-M1 |
| T-03 | Per-process floor × residents | Phase 2 Completion | §4.1 | Floor `626052064` measured; *"belongs to `SPARK_ENGINE_RESERVE_BYTES`"* | Documented in `base.toml`, not computed | — | S3-M1 |
| T-04 | `metadata.family` | Architecture Revision | §8.1, C3 | *"groups artifacts for eval-gating … **Never read on a decision path**"* | **Absent** | — | S3-M2 |
| T-05 | `runtime.tokenizer` | Architecture Revision | §8.1, C3 | *"desktop-side context budgeting must tokenize the same way the server does"* | **Absent** | — | S3-M2 |
| T-06 | `resources.kv_element_bytes` | Architecture Revision | §8.1, C1 | *"Add `kv_element_bytes` … and the cross-check becomes computable"* | **Absent** | — | S3-M2 |
| T-07 | `policy.max_batch_width` | Architecture Revision | §8.1, C4 | *"The MoE latency lever"* | **Absent** | — | S3-M2 |
| T-08 † | §8.3 geometry cross-check | Architecture Revision | §8.3 | *"must equal `kv_bytes_per_token`"* | Never fired — input absent | **Documentation (OAD-3)** | S3-M2 |
| T-09 | Manifest additive fields deferral | Phase 0 Completion | § | *"Manifest additive fields (C1, C3, C4) ⏳ Deferred"* | — | — | S3-M2 |
| T-10 | `iswa.local_*` ratification | *(shipped in Phase 2)* | — | Added at M5b; **not in §8.1** | Present, unratified | **Documentation (OAD-5)** | S3-M2 |
| T-11 | Prefill cost model (C2) | Architecture Revision | §3.6 C2 | *"`Cost` is prompt tokens, not the FLOP estimate … Prefill is quadratic"* | Token-linear | — | S3-M3 |
| T-12 | C2 deferral restated | Phase 2 Design | §13 | *"The FLOP-based cost model (C2) stays deferred"* | — | — | S3-M3 |
| T-13 | C2 deferral recorded | Phase 0 Completion | § | *"Prefill cost model (C2) ⏳ Deferred"* | — | — | S3-M3 |
| T-14 | Per-user prefill token bucket | Feasibility Review | B10 | *"Per-user prefill token bucket. **Not** DRF"* | Global token bucket | — | S3-M3 |
| T-15 | Bandwidth ledger | Architecture Revision | §3.6 C5/O3 | *"The ledger itself can defer to P3, but the field should be added now"* | **Field present, no consumer** | — | S3-M4 |
| T-16 | Ledger deferral | Phase 0 Completion | § | *"Bandwidth ledger (C5) ⏳ Deferred to P3"* | — | — | S3-M4 |
| T-17 | Per-model concurrency (C4) | Architecture Revision | §3.6 C4 | *"`max_concurrent_sequences` is declared and unconsumed; `DispatchBudget` is global"* | Unconsumed | — | S3-M4 |
| T-18 | Dispatch gains the cap | Phase 2 Design | §13 | *"`DispatchBudget` gains a per-model concurrency cap … declared and unconsumed today"* | Unbuilt | — | S3-M4 |
| T-19 | MoE batch width as latency control | GPU OS | §1.4 | ~2.2 GB/step at batch 1 → ~15 GB/step at batch ~32 | Unbuilt | — | S3-M4 |
| T-20 | mTLS identity | Runtime Phase 1 | §14 Q4 | Production *"fails closed at boot until mTLS ships … exits 78"* | **Production cannot boot** | — | S3-M5 |
| T-21 | Gateway + mTLS | GPU OS | §20 P1 | Bundled with the gateway | Gateway shipped, mTLS did not | — | S3-M5 |
| T-22 | Non-LLM runner processes | Runtime Phase 1 | §, diagram | *"Processes: non-LLM runners (Phase 4+)"* | Seam only | — | S3-M6/M7 |
| T-23 | `ExecuteKind` members unused | *(frozen ABI)* | — | `EMBED`/`RERANK`/`TRANSCRIBE`/`OCR` **constructed nowhere** | Declared, no producer | — | S3-M7/M8 |
| T-24 | `Modality.EMBEDDING` / `.RERANK` | *(frozen ABI)* | — | Declared, unreachable | — | — | S3-M7/M8 |
| T-25 | Stateless service catalogue | Stateless Compute | §6 | Embedding and reranker listed as *(exists)*, to be hosted | Runs outside the plane | — | S3-M7/M8 |
| T-26 | Hot-swap under live traffic | GPU OS | §20 P5 | *"Model swapped under live traffic, zero dropped requests"* | `swap`/`drain` exist, unproven | — | S3-M9 |
| T-27 | OCI `PluginSource` | Runtime Phase 1 | §Q3 | *"a class and one line of `bootstrap/container.py`"* | Filesystem only | — | S3-M10 |
| T-28 | OCI restated | Phase 2 Design | §21 | *"OCI plugin pull with cosign (Phase 5)"* | — | — | S3-M10 |
| T-29 | Zero-Persistence Auditor | Stateless Compute | §6.6, §7 | *"fails health if violated … the guarantee's enforcement"* | **Runtime auditor + observational sidecar (S3-M11)** | — | S3-M11 ✅ |
| T-30 | Auditor as a phase | GPU OS | §20 P11 | Gate renamed to `privacy_writable_persistent_mounts == 0` (see F-3) | **CI gate + sidecar** | — | S3-M11 ✅ |
| T-31 | Auditor first | Stateless Compute | §9 P1 | *"Add the Zero-Persistence Auditor"* | **Shipped** (`hostguard/sidecar.py`, compose, CI) | — | S3-M11 ✅ |
| T-32 | Load/residency metrics | Architecture Revision | §3.6 O2 | *"No metrics for model load duration, weight bytes by digest, or KV pool occupancy at load time"* | Absent | — | S3-M12 |
| T-33 | C6 — reference manifest invalid | Architecture Revision | §3.6 C6 | *"The reference manifest in §4.4 would be refused … `min_abi: v1`"* | Schema correct; **document wrong** | **Documentation** | Appendix E |
| T-34 † | KV anchor described as production measurement | Architecture Revision | §1 | *"is a live measurement of a 26B-A4B iSWA model at q4_0 with q8_0 KV"* | Contradicted by M5b | **Documentation (OAD-3)** | Appendix E |
| T-35 † | ~72 concurrent sessions | Architecture Revision | §1, §6.4 | Capacity derived from the anchor | Measured ~105 | **Documentation (OAD-3)** | Appendix E |
| T-36 † | Paged KV / block tables | GPU OS | §3.2, §5, §20 P2 | PagedAttention, elastic pool | Engine has none | **Documentation (OAD-2)** | Appendix E |
| T-37 | OQ-1 — KV linear term residual | Phase 2 Completion | §4.1 | Predicted 8,320 vs 13,440 measured | Open | **Runtime measurement** | OAD-3 |
| T-38 | CX-3 — interactive SLO vs long context | Desktop Review Board | §10 | *"One class, two irreconcilable numbers"* | Open P0 | **Documentation** | OAD-4 |
| T-39 | CX-2 — KV pool vs per-container runners | Desktop Review Board | §10 | *"both cannot be true"* | **Resolved in practice** by B1's single-engine topology | — | Appendix E |
| T-40 | Local ANN index | Stateless Compute | § | *"deferred until a corpus size actually demands it"* | Deferred | **Desktop** | §17 |
| T-41 | Retrieval-quality services | Stateless §6.1 · GPU OS §13 | — | Eval-gated above 31.3 % | Unbuilt | **Desktop** | §17 |
| T-42 | Doc-understanding / speech services | Stateless Compute | §6.2, §6.5 | Catalogued | Unbuilt | **Desktop + Phase 3** | §17 |
| T-43 | MCP broker | GPU OS §9 · Desktop §14 | — | Three-plane model | Unbuilt | **Desktop** | §17 |
| T-44 | M0-b, arm64 M7 | Phase 2 Completion | §6.4 | arm64 `sm_121`, TFLOPS, coherence, swap | Unmeasured | **Hardware** | Carry-over |
| T-45 | llama.cpp web-UI egress at build | Phase 2 Completion | §6.4 | *"fetches from `huggingface.co` at configure time"* | Open | **External dependency** | Release blocker |

### A.1 Blocked-by summary

| Blocker | Items |
|---|---|
| **Nothing** — buildable now | T-01…T-07, T-09, T-11…T-32 |
| **Documentation** | T-08, T-10, T-33, T-34, T-35, T-36, T-38 |
| **Runtime measurement** | T-37 |
| **Desktop** | T-40, T-41, T-42, T-43 |
| **Hardware** | T-44 |
| **External dependency** | T-45 |

---

## Appendix B — Dependency graph {#appendix-b--dependency-graph}

```mermaid
graph LR
    subgraph P2["Phase 2 — frozen"]
        ABI["Runtime ABI<br/>ExecuteKind · Modality"]
        MAN["Manifest architecture"]
        MGR["ModelManager<br/>enable · swap · drain"]
        BUD["Budget authority"]
        ADM["Admission"]
        KV["KV accounting<br/>measured coefficients"]
    end

    M1["S3-M1<br/>Residency policy"]
    M2["S3-M2<br/>Manifest completion"]
    M3["S3-M3<br/>Prefill cost + fairness"]
    M4["S3-M4<br/>Bandwidth + concurrency"]
    M5["S3-M5<br/>mTLS"]
    M6["S3-M6<br/>Cost models"]
    M7["S3-M7<br/>First kind"]
    M8["S3-M8<br/>Second kind"]
    M9["S3-M9<br/>Hot-swap"]
    M10["S3-M10<br/>OCI source"]
    M11["S3-M11<br/>Auditor"]
    M12["S3-M12<br/>Metrics + exit gate"]

    MGR --> M1
    MAN --> M2
    ADM --> M3
    KV --> M6
    BUD --> M6
    ABI --> M7

    M2 --> M4
    M2 --> M6
    M2 --> M10
    M1 --> M6
    M6 --> M7
    M7 --> M8
    M1 --> M9
    M7 --> M9

    M1 & M2 & M3 & M4 & M5 & M8 & M9 & M10 & M11 --> M12

    OAD3(["OAD-3<br/>gates cross-check"]) -.-> M2
    OAD6(["OAD-6<br/>gates kind choice"]) -.-> M7

    style M12 fill:#8957e5,color:#fff
    style OAD3 fill:#da3633,color:#fff
    style OAD6 fill:#da3633,color:#fff
```

---

## Appendix C — Milestone graph {#appendix-c--milestone-graph}

**Existing `P` and `M` identifiers are preserved, never renamed.**

| S3 milestone | Maps to existing identifiers | Relationship |
|---|---|---|
| S3-M1 | Arch Rev §7 (unnumbered) | No `P` or `M` owns it |
| S3-M2 | Arch Rev **C1 · C3 · C4**; Phase 0 *"Manifest additive fields"* | Direct |
| S3-M3 | Arch Rev **C2**; Feasibility **B10** | Direct |
| S3-M4 | Arch Rev **C5/O3 · C4**; GPU OS **P3** *(partial)*; Phase 0 *"Deferred to P3"* | Partial — GPU OS P3 also covers queues |
| S3-M5 | GPU OS **P1** *(partial)*; Phase 1 §14 **Q4** | Partial — P1 also covers gateway + manager + registry, already shipped |
| S3-M6 | *(consequence of Phase 1 "Phase 4+")* | Unnumbered anywhere |
| S3-M7 | Phase 1 **"Phase 4+"**; GPU OS **P8** *(partial)*; Stateless **P4** *(partial)* | Partial — P8/P4 also require the desktop split |
| S3-M8 | Phase 2 objective **O-5** | Extension of an objective, not a milestone |
| S3-M9 | GPU OS **P5** *(partial)* | Partial — P5 also covers the plugin ABI, shipped in Phase 1 |
| S3-M10 | Phase 1 **§Q3 "Phase 5"**; Phase 2 §21 | Direct |
| S3-M11 | GPU OS **P11**; Stateless **P1** | Direct |
| S3-M12 | Arch Rev **O2** + new gate | Partial |

**GPU OS phases not mapped:** `P0` (Phase 2 carry-over, M0-b) · `P2` (**blocked by OAD-2**) ·
`P4` (engine-owned, AP-10) · `P6`, `P7`, `P9`, `P10` (desktop-blocked).
**Stateless phases not mapped:** `P2`, `P3`, `P5` (desktop-blocked) · `P6` (hardware) ·
`P7` (desktop + eval).

---

## Appendix D — Open Architectural Decisions {#appendix-d--open-architectural-decisions}

!!! success "All OADs ruled (2026-08-02)"
    Formal rulings and Appendix E application:
    [spark-phase3-oad-closure-2026-08-02.md](spark-phase3-oad-closure-2026-08-02.md).
    Historical option text below is retained as the decision record.

**Historical text — positions as of design freeze.** Three originally gated milestones.

### OAD-1 — No unified sequence exists — **RESOLVED** {#oad-1--no-unified-sequence-exists}

| | |
|---|---|
| **Conflicting documents** | GPU OS §20 (`P0–P11`) · Stateless §9 (`P1–P7`) · Desktop §29 (`Stage 0–12`) · Runtime designs (`Phase 0/1/2`, `M0–M9`, forward refs to "Phase 4+" and "Phase 5") |
| **Positions** | Applied mechanically, the authority order selects **GPU OS §20** — the two highest-authority documents define no sequence at all (Arch Rev §13 is "migration steps 1–6"; the Feasibility Review's `P0/P1/P2` are **priority** labels). But GPU OS §20 predates the runtime phase designs: its `P1`, `P2` and `P5` describe work already shipped, and its `P2` requires paged allocation the engine cannot do |
| **Affected implementation** | Milestone naming only. This document uses neutral `S3-M` identifiers precisely so no implementation depends on the ruling |
| **Consequences** | Without a ruling, "Phase 3" and "P3" mean different things in different documents indefinitely; `P` is currently overloaded five ways across the corpus |
| **Ruling (2026-08-02)** | **Runtime phase designs own sequencing.** GPU OS §20 / Stateless §9 / Desktop §29 annotated as superseded **for sequencing only** |
| **Documents needing review** | GPU OS §20 · Stateless §9 · Desktop §29 · Arch Rev §13 |

### OAD-2 — GPU OS specifies an engine the runtime does not use — **RESOLVED** {#oad-2--gpu-os-specifies-an-engine-the-runtime-does-not-use}

| | |
|---|---|
| **Conflicting documents** | GPU OS §3.2, §5, §20 P2 (PagedAttention, block tables, paged allocation) · Feasibility B7 (vLLM `sleep_mode`) **versus** M0 §8 (llama.cpp selected) and Phase 2 Baseline §1 (*"no paged KV, the elastic-pool plans are rebuilt on a slot model"*) |
| **Positions** | GPU OS is authority 3 and specifies paged KV. The Feasibility Review **anticipated this branch**: *"If vLLM does not build on GB10, the serving layer changes to llama.cpp — which … lacks PagedAttention and would materially change the KV and batching design."* The branch was taken; the runtime changed; **GPU OS was never annotated** |
| **Affected implementation** | GPU OS `P2` is unbuildable as written · B7 is moot · B8 is satisfied by process-granularity residency instead · **no page-level preemption exists**, which is why S3-M3's admission-side fairness is load-bearing rather than optional |
| **Consequences** | A reader following the authority order reads §3.2 as current and concludes paged KV is required. This is an **active** risk, not a latent one |
| **Ruling (2026-08-02)** | **Superseded-for-engine banners** on §3.2, §5 and §20 P2 pointing at Phase 2 Baseline §1; B7 annotated moot; B8 satisfied by process residency. **Do not rewrite** engine-independent sections |
| **Documents needing review** | GPU OS §3.2, §5, §20 · Feasibility Review B7, B8 |

### OAD-3 — The §8.3 geometry rule cannot express this deployment — **RESOLVED (Option B)** {#oad-3--the-83-geometry-rule-cannot-express-this-deployment}

| | |
|---|---|
| **Conflicting documents** | Arch Rev §8.3 and §1 **versus** Phase 2 Completion §4.1 (measured) |
| **Positions** | §8.3 mandates `2 × global_layers × n_kv_heads × head_dim × kv_element_bytes == kv_bytes_per_token`, verified against the anchor as `20,480 × 17/16 = 21,760`. **Two defects:** (a) the leading `2` folds K and V into one element size, so the rule cannot express `-ctk q8_0 -ctv q4_0`, which is what the resolver emits; (b) rewritten as `global × n_kv × head_dim × (k+v)` it yields **8,320** against **13,440** measured — the old geometry predicted 16,640, so the measurement matches neither |
| **Affected implementation** | **S3-M2's cross-check.** As specified it would refuse the shipped, hardware-verified manifest |
| **Ruling (2026-08-02)** | **Option B — warning only.** Two-type formula + optional `kv_k`/`kv_v` pair; residual logged; never refuse until residual explained. Implemented in `manifest.py` |
| **Documents needing review** | Arch Rev §8.3, §1, §6.4 |

### OAD-4 — CX-3: interactive SLO versus long-context reality — **RESOLVED**

| | |
|---|---|
| **Conflicting documents** | Desktop Review Board §10 CX-3, marked **Critical, P0, open** |
| **Positions** | *"Interactive chat carries a 1.2 s TTFT deadline. The same document's worst-case trace gives a 200k cold context 50–100 s. One class, two irreconcilable numbers."* |
| **Affected implementation** | `WorkloadClass` and the SLO the scheduler enforces. **Touches S3-M3** — a prefill bucket enforcing an unachievable deadline enforces nothing |
| **Ruling (2026-08-02)** | Accept ARB split-by-context-length. Phase-2-frozen `WorkloadClass` **not** amended in Phase 3; S3-M3 stays as shipped. Split implementation is a follow-on programme |
| **Documents needing review** | ARB §10 CX-3 · GPU OS §22 · Arch Rev §11 |

### OAD-5 — Unratified `iswa` geometry fields — **RESOLVED** {#oad-5--unratified-iswa-geometry-fields}

| | |
|---|---|
| **Conflicting documents** | Arch Rev §8.1 (approved additive fields) **versus** the shipped Phase 2 manifest |
| **Positions** | `local_n_kv_heads` and `local_head_dim` were added during M5b so the manifest could describe a model whose sliding and global layers differ in **both** kv-head count (8 vs 2) and head dimension (256 vs 512). §8.1 does not list them. The argument for: they are **geometry**, and §8.2's *"no optional KV terms"* scopes the two **cost** terms, which remain mandatory. That reading has not been reviewed |
| **Affected implementation** | S3-M2 |
| **Ruling (2026-08-02)** | **Ratified** into Arch Rev §8.1 |
| **Documents needing review** | Arch Rev §8.1, §8.2 |

### OAD-6 — Which kind goes first — **RESOLVED (S3-M12)** {#oad-6--which-kind-goes-first}

| | |
|---|---|
| **Conflicting documents** | None — an unmade decision, not a conflict |
| **Positions** | `EMBED`, `RERANK`, `TRANSCRIBE` and `OCR` are all unclaimed. Embedding and rerank already run on the workstation and are the cheapest to host; OCR is the most valuable to Phase 4 and the hardest |
| **Affected implementation** | S3-M7, S3-M8, and S3-M12's gate, which must use a kind **neither** used |
| **Ruling (2026-08-02)** | Embedding first (S3-M7), rerank second (S3-M8), **OCR** for the S3-M12 gate. OCR returns text via `execute` → `Chunk` — **no ABI bump**. Product OCR pipelines remain out of scope |
| **Documents needing review** | None |

### OAD-7 — `cost_model` is not an approved manifest field — **RESOLVED** {#oad-7--cost_model-is-not-an-approved-manifest-field}

| | |
|---|---|
| **Conflicting documents** | Arch Rev §8.1 / §8.2 **versus** this document's S3-M6 |
| **Positions** | S3-M6 requires the manifest to name a cost model. §8.1 does not approve such a field, and §8.2 forbids *"no field the scheduler branches on by value"*. The counter-argument: `runner_kind` is already such a field and is resolved by **lookup**, not by a branch — the same mechanism |
| **Affected implementation** | S3-M6 |
| **Ruling (2026-08-01)** | Approve `resources.cost_model` in §8.1; lookup-not-branch; architecture test asserts no value-branch. **Doc catch-up 2026-08-02** |
| **Documents needing review** | Arch Rev §8.1, §8.2 |

### OAD-8 — The desktop boundary — **RESOLVED** {#oad-8--the-desktop-boundary}

| | |
|---|---|
| **Conflicting documents** | Stateless §9 (interleaves desktop and server moves in one sequence) **versus** Desktop Runtime §29 (a separate 13-stage programme with its own week-one spike) |
| **Positions** | Stateless §9 reads as one programme; Desktop §29 reads as another. Neither says how they sequence relative to each other |
| **Affected implementation** | Whether Phase 3 may depend on desktop code. **This document assumes it may not** |
| **Ruling (2026-08-02)** | **Desktop is a parallel programme.** Phase 3 has no desktop dependency (confirmed by completion without one) |
| **Documents needing review** | Stateless §9 · Desktop §29 · Arch Rev §15.1 |

### OAD-9 — Residency classification — **RESOLVED**

Ruled 2026-08-01 as explicit `policy.residency_class` (default `llm`). See decision review and Arch Rev §8.1 catch-up.

## Appendix E — Documentation changes required in existing documents {#appendix-e--documentation-changes-required-in-existing-documents}

!!! success "Appendix E applied 2026-08-02"
    External banners and Arch Rev catch-up are recorded in
    [spark-phase3-oad-closure-2026-08-02.md](spark-phase3-oad-closure-2026-08-02.md).
    The table below remains the checklist; rows E-1…E-12 are done except optional E-8.

**Historical note:** when this appendix was written, no external document had been modified yet.
Detail for C2/C3/C4/C5 is in the
[documentation change proposal](spark-documentation-change-proposal-2026-07-31.md). Corrections to
**this** document are applied in place and recorded in
[Appendix F](#appendix-f--architecture-corrections).

!!! danger "Struck from this appendix: the per-source signature-verification claim"
    An earlier revision carried a row asserting that signature verification differs by artefact
    source — cosign for OCI, minisign for filesystem. **That claim is withdrawn.** It described an
    architecture this repository does not have and cannot have:

    * `PluginSource` is specified as *"Enumerates candidates and hands back raw bytes. **Interprets
      nothing.**"* A source cannot verify a signature.
    * `PluginRegistry` takes its `SignatureVerifier` as a **separate collaborator**, constructed
      independently of the source.
    * Both sources are therefore verified by **the same verifier over the same bytes**.

    A cosign verifier remains a legitimate future addition as a third `SignatureVerifier`
    implementation alongside `RefuseUnsigned` and `AcceptUnsigned`. It would be selected **per
    deployment, not per source**: a site configuring cosign would verify filesystem-delivered and
    OCI-delivered artefacts with it alike. Phase 2 design §21's *"OCI plugin pull with cosign"*
    names the signing convention an OCI artefact typically carries, not a source-specific
    verification path.

| # | Document | § | Change | Severity | OAD |
|---|---|---|---|---|---|
| E-1 | Architecture Revision | §1 | State the KV anchor's actual quantization (q8_0 for **both** K and V); cross-reference the production measurement in Phase 2 Completion §4.1. **Do not delete the anchor; do not change `kv_cost.py`** | **HIGH** — drives admission sizing | OAD-3 |
| E-2 | Architecture Revision | §1, §6.4 | Correct ~72 → **~105** concurrent 32k sessions. **Leave pool sizes unchanged** — they are reviewed decisions; only the derived capacity was wrong | MEDIUM — understates, safe direction | OAD-3 |
| E-3 | Architecture Revision | §8.3 | Two-type formula; downgrade refusal → recorded warning; add the residual open question and the matched-pair experiment | **HIGH** — as written would reject a verified manifest | OAD-3 |
| E-4 | Architecture Revision | §8.1 | Ratify `local_n_kv_heads` / `local_head_dim` | MEDIUM | OAD-5 |
| E-5 | Architecture Revision | §8.1, §8.2 | Approve `resources.cost_model`, resolved by lookup, with an architecture test asserting no value-branch | MEDIUM | OAD-7 |
| E-6 | GPU OS | §3.2, §5, §20 P2 | **Superseded-for-engine banner** pointing at Phase 2 Baseline §1 and naming the slot model. **Do not rewrite** | **HIGH** — authority 3 reads as current | OAD-2 |
| E-7 | Feasibility Review | B7, B8 | Annotate B7 as **moot** under the selected engine; note B8 is satisfied by process-granularity residency | MEDIUM | OAD-2 |
| E-8 | GPU OS | §4.4 | **C6** — the reference manifest writes `min_abi: v1`; the schema requires a positive int, so the document's own example fails with `wrong_type`. *"Fix the document — the schema is right"* | LOW | — |
| E-9 | Desktop Review Board | §10 CX-3 | Record the resolution once ruled | MEDIUM | OAD-4 |
| E-10 | Desktop Review Board | §10 CX-2 | Note that *"both cannot be true"* is **resolved in practice** by B1's single-engine topology as implemented in Phase 2 | LOW | — |
| E-11 | GPU OS §20 · Stateless §9 · Desktop §29 | — | Whichever sequence-ownership ruling OAD-1 produces, annotate the other two | MEDIUM | OAD-1 |
| E-12 | GPU OS | §20 P11 · privacy metrics | **S3-M11 gate conflict.** P11 names `disk_writes_outside_tmpfs_total == 0`. The runtime ships `privacy_writable_persistent_mounts` and refuses the former by name (cannot be honest without kernel tracing). Annotate P11: Spark's gate is `privacy_writable_persistent_mounts == 0`; do not reintroduce the refused counter | **HIGH** — gate name | S3-M11 |

---

---

## Appendix F — Architecture corrections {#appendix-f--architecture-corrections}

Assumptions this document made that implementation disproved. Recorded rather than quietly edited,
because **the pattern behind them matters more than either individual error**: each was a plausible
statement taken from a higher-authority document and written into the design without being checked
against the code that would have to implement it. Authority order tells you which document wins a
conflict. It does not tell you a statement is implementable.

Both were caught by implementation. One was caught before code was written; one after.

### F-1 — "No ABI evolution is required"

| | |
|---|---|
| **Design assumption** | §9.1: *"No ABI version bump is required by any milestone in this phase."* Reached because `ExecuteKind.EMBED` and `Modality.EMBEDDING` were already frozen vocabulary |
| **Implementation finding** | The claim checked what a caller could **ask for** and never what a runner could **return**. `execute` yields `AsyncIterator[Chunk]`; `Chunk` carries `text`, and an embedding is a float vector. There was no field for the result, so a milestone that "only gives a frozen member a producer" could not produce anything |
| **Correction** | `ABI_VERSION` → **2**. Additive: `Embedding`, `EmbeddingResult`, `ModelRunner.embed()`, `ModelRunner.warmup()`, `EngineTransport.warmup()`. `Chunk`, `execute` and GENERATE semantics unchanged |
| **Impact** | Backward compatible for artefacts — `min_abi > ABI_VERSION` is the refusal direction, so every `min_abi: 1` manifest remains admissible. Six test files pinning `abi_version=1` as a literal were corrected to track the constant; none was a negative case |
| **Rationale** | The alternatives were worse. An `embedding` field on `Chunk` puts a vector in a type whose other fields describe streamed text. Encoding into `Chunk.text` puts a float array in the field the redaction layer treats as tenant content. Widening `execute`'s return forces every caller to narrow — the alteration to GENERATE semantics the evolution existed to avoid. `Chunk` is the right result type **for GENERATE**; assuming it was right for everything was the error |
| **Caught** | S3-M7 implementation review, **before code** |

### F-2 — "Signature verification differs by source"

| | |
|---|---|
| **Design assumption** | §S3-M10: *"Signature verification differs by source — cosign for OCI, minisign for filesystem — with identical refusal semantics."* |
| **Implementation finding** | Architecturally impossible. `PluginSource` *"interprets nothing"* and `PluginRegistry` holds its `SignatureVerifier` as a separate collaborator, so a source cannot verify anything. Both sources are verified by the same verifier over the same bytes |
| **Correction** | §S3-M10 Design and Tests rows rewritten; the claim struck from Appendix E with the implemented architecture stated in its place |
| **Impact** | **None on code — the implementation was always correct.** The documentation described something else. Refusal semantics are not merely *identical* across sources; they are the same code, and nothing had to be written to make that true |
| **Rationale** | Left uncorrected, an engineer implementing a cosign verifier would read this and build verification *into* the OCI source — putting it inside a component specified to interpret nothing, and doing so with a design document as justification. A real architectural regression authorised by a stale sentence |
| **Caught** | S3-M10 implementation, **after code** |

### F-3 — Related corrections recorded elsewhere

Not ABI or source concerns, listed so the register is complete:

| Item | Finding | Where recorded |
|---|---|---|
| **S3-M11 exit gate** | The design took `disk_writes_outside_tmpfs_total == 0` from GPU OS §20 P11. `hostguard/auditor.py` **rejects that metric by name**. Gate restated to `privacy_writable_persistent_mounts == 0`. **Implemented** (sidecar + CI). Appendix E-12 records the GPU OS annotation | this §S3-M11; Progress §4.2 |
| **S3-M11 scope** | `ZeroPersistenceAuditor` already existed from Phase 1/2. Remaining work was the observational sidecar + host visibility + CI. **Complete** | Progress §4.1 |
| **S3-M6 shape** | The design called for a new `CostModel` protocol above `KVCostModel`. `KVCostModel` *is* already that protocol; what was missing was a way for a manifest to select one. Implemented as a registry, not a second interface | [Progress §2](spark-phase3-progress.md) |
| **Warm-up ownership** | `ModelManager` hardcoded `ExecuteKind.GENERATE` for every model — protocol knowledge in a generic component, invisible while one kind existed | F-1 correction; ruled with it |

!!! warning "The reusable lesson"
    Four of the five entries above are the same failure: a statement was carried from a document
    into a design without opening the module that would implement it. The architecture tests in
    this repository catch model-specific logic; **nothing catches an unimplementable design
    sentence except trying to implement it.** Where a design makes a claim about what the code
    can do, the cheapest verification is to go and read the code.

## Related

- [Phase 2 completion design](spark-runtime-phase2-completion.md) — the frozen baseline
- [Phase 2 baseline](../architecture/spark-phase2-baseline-2026-07-29.md) — the accepted result
- [Phase 3 sequence conflict report](spark-phase3-sequence-conflict-2026-07-31.md) — OAD-1 in full
- [Documentation change proposal](spark-documentation-change-proposal-2026-07-31.md) — E-1 … E-7 in full
- [Architecture Revision](../architecture/spark-architecture-revision-2026-07-27.md) · [Feasibility Review](../architecture/implementation-feasibility-review-2026-07-26.md) · [GPU OS](../architecture/spark-gpu-os.md) · [Desktop Runtime](../architecture/desktop-runtime.md) · [Stateless Compute](../architecture/spark-stateless-compute.md) · [Desktop Review Board](../architecture/spark-desktop-review-board-2026-07-26.md)
