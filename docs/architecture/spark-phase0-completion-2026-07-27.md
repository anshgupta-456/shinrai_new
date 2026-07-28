---
title: Phase 0 Completion Report — Spark platform validation
description: The official completion document for Phase 0 and the entry point to Phase 2. Final Gemma 4 int4 model stack, 128 GB resource budget, residency policy, backend validation, measurement plan, Docker and startup validation, and the Phase 2 readiness verdict.
date: 2026-07-27
last_updated: 2026-07-27
---

# Phase 0 Completion Report — Spark platform validation

| Field | Value |
|---|---|
| Purpose | Complete the remaining Phase 0 work and establish the final implementation baseline for Phase 2 |
| Scope | Documentation and validation planning only. No implementation code, no architecture redesign |
| Model decision | **Gemma 4 family, 4-bit quantized.** Final. Supersedes every BF16 and earlier-generation assumption |
| Authority | [Implementation Feasibility Review](implementation-feasibility-review-2026-07-26.md) > [Architecture Revision 2026-07-27](spark-architecture-revision-2026-07-27.md) > architecture reviews > original architecture |
| Verdict | **NOT READY FOR PHASE 2** — see [§13](#13-final-recommendation) |

!!! danger "The single fact this report turns on"
    **The [P0 spike](spark-p0-spike.md) has not been executed.** Its results table
    ([§4 of that document](spark-p0-spike.md#4-results-template)) is empty, no measurement artifact
    exists anywhere in the repository, and nothing in the tree evidences access to DGX Spark
    hardware. Two of its five questions — Q1 (does vLLM serve on arm64 + `sm_121`) and Q4 (does QAT
    int4 hold Japanese quality) — are documented as able to **force a redesign**, and both are
    unanswered. Everything in sections 3 through 5 below is therefore built on *declared* numbers,
    labelled as such, and section 8 is the plan to replace them with measured ones.

---

## 1. Executive summary

Phase 0 has two halves. **The documentation half is now complete** — this report closes it. **The
empirical half cannot be closed by writing**, because it consists of measurements that only exist
once the code runs on a DGX Spark, and no such measurement has been taken.

That distinction is the report's central finding, and it is not a technicality. The P0 spike was
sequenced first precisely so it could *falsify* the design cheaply. Phase 1 was built in parallel
without depending on any vLLM API — a deliberate choice that paid off, and the reason a null spike
result has cost nothing so far. But Phase 2 is where that insulation ends: Phase 2 selects an
engine, and the engine is exactly what Q1 measures.

**The Gemma 4 int4 decision is confirmatory, and it simplifies the stack.** The architecture already
assumed Gemma 4 26B-A4B QAT int4 as the pinned brain
([`spark-gpu-os.md` §1.2](spark-gpu-os.md#12-the-same-workload-quantized)); the KV anchor compiled
into Phase 1 is a live measurement of that exact configuration; the reference manifest in §4.4 is a
Gemma 4 manifest. Formalising it changes no interface. What it *does* change is the composition of
the resident set, in two ways worth stating plainly:

- **Vision consolidates into the primary plugin.** Gemma 4 26B-A4B ships an `mmproj` projector and
  is natively multimodal. Production already made this move on x86 — `AGENTS.md` records the
  separate 12B vision server retired on 2026-07-02 after the 26B beat it on real drawings. Under a
  Gemma-4-family decision the remaining non-Gemma vision runner (Qwen3.5-9B, 5.5 GB) becomes a
  candidate for retirement, worth **5.5 GB** if the eval gate clears.
- **The fast lane becomes Gemma 4 4B int4**, replacing Qwopus (Qwen3.5-4B). Per
  [B1](implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)
  it does not need to be GPU-resident at all — but B1's claim that it is "small enough to run
  acceptably elsewhere" is an assertion, not a measurement, and the fast lane exists for latency.
  This is [OQ-3](#11-open-questions).

**The budget fits, with room.** Against a hard 128 GB: 16 GB is outside the runtime's reach
(host OS, CUDA context), 6 GB is an untouchable safety margin, 23.0–28.5 GB is weights across every
tier, 12 GB is activation and runner overhead, and **60 GB is the KV pool** — roughly 72 concurrent
32k sessions against a 20–30 user target, which is 2.4× headroom. The recommendation is *not* to
spend the headroom Gemma 4 consolidation frees: bank it, because vLLM pre-allocates its pool at boot
and the largest unmeasured number in the whole budget is activation high-water under vision load.

**Backend validation surfaced a gap in the spike itself.** Q1 asks whether vLLM *runs* on `sm_121`.
It does not ask whether vLLM can *consume the artifact this stack actually has*. The Gemma 4 QAT
int4 weights in production are **GGUF**, `mmproj` is a llama.cpp construct, and vLLM's int4 path is
compressed-tensors/AWQ/GPTQ over safetensors — not GGUF. A green Q1 and an unusable artifact is a
plausible and expensive outcome. This report adds **Q1b** ([§6.2](#62-the-gap-in-q1)) and rates it a
blocker.

**Two smaller findings.** The startup sequence as proposed puts the memory budget *after* model
registration, which inverts a dependency — nothing may register a model before an authority exists
to charge its weight bytes to ([§6.4](#64-runtime-startup-sequence)). And it terminates at "Ready", which
Phase 1 correctly refuses to conflate with live: a runtime with zero models is up and unable to
serve, and readiness must say so.

**Verdict: NOT READY FOR PHASE 2.** Not because anything is wrongly designed — the design is in good
order and Phase 1 is sound — but because Phase 2's first decision is the engine, and the measurement
that decides it has not been taken. Section 13 states exactly what must happen, and proposes
splitting Phase 2 so the falsifier still runs before code depends on it.

---

## 2. Remaining Phase 0 work

[`spark-gpu-os.md` §20](spark-gpu-os.md#20-build-sequence) defines P0 as the arm64 + `sm_121`
platform spike, with the exit gate: *"every row of the results table is filled; Q1–Q5 each have a
yes/no answer with evidence; the port triage table has an outcome per container."*

Measured against that gate:

| Phase 0 deliverable | Status | Evidence |
|---|---|---|
| Spike specification written | ✅ Complete | [`spark-p0-spike.md`](spark-p0-spike.md), 2026-07-25 |
| Architecture reviews | ✅ Complete | [2026-07-25](spark-architecture-review-2026-07-25.md), [2026-07-26 board](spark-desktop-review-board-2026-07-26.md) |
| Implementation feasibility review | ✅ Complete | [2026-07-26](implementation-feasibility-review-2026-07-26.md), 14 blockers |
| Architecture revision (Gemma 4) | ✅ Complete | [2026-07-27](spark-architecture-revision-2026-07-27.md), 6 required items, 5 closed |
| Final model stack | ✅ **Closed by this report** | [§3](#3-final-model-stack) |
| Final resource budget | ✅ **Closed by this report** | [§4](#4-resource-budget) |
| Residency policy | ✅ **Closed by this report** | [§5](#5-residency-policy) |
| Backend validation plan | ✅ **Closed by this report** | [§6](#6-runtime-validation-plan) |
| Docker validation plan | ✅ **Closed by this report** | [§7-Docker](#7-docker-validation-plan) |
| Measurement plan | ✅ **Closed by this report** | [§8](#8-gpu-measurement-plan) |
| **Spike results table filled** | ❌ **Not started** | Zero rows. No artifact in the repository |
| **Q1–Q5 answered with evidence** | ❌ **Not started** | All five open |
| **Port triage outcomes recorded** | ❌ **Not started** | Ten containers, no outcome |
| **Hardware access** | ❓ **Unevidenced** | No DGX Spark, `sm_121`, or GB10 reference in `STATUS.md` or any ops script |

### 2.1 What "complete Phase 0" can and cannot mean here

The remaining work is **six to eight days of measurement on hardware**, not writing. This report
completes everything that can be completed without the box, and specifies the rest to the point
where executing it is mechanical.

One sequencing note, offered as a recommendation rather than an objection. The brief asks how values
"should be measured **during Phase 2**". Measuring during Phase 2 means Phase 2 begins with its
engine choice unmade, which is the situation the spike exists to prevent. The resolution that
preserves both the schedule and the falsifier is to **split Phase 2**:

| Sub-phase | Content | Gate |
|---|---|---|
| **P2a — engine bring-up** | The spike, executed. Platform, Q1/Q1b, llama.cpp control, Q2–Q5, port triage | Results table filled; engine selected with evidence |
| **P2b — runtime integration** | `CudaBudgetManager`, the in-process runner, `LoadProfile` flag gate, paged KV | Only starts once P2a names the engine |

P2a is the spike wearing a Phase 2 label. Nothing is lost, and the two-day question — *does the
engine work* — stops being answered by a codebase that already assumed it.

---

## 3. Final model stack

!!! warning "Provenance of every number in this section"
    Memory figures are **declared**, sourced from
    [`spark-gpu-os.md` §1.2](spark-gpu-os.md#12-the-same-workload-quantized) and the
    [reference manifest §4.4](spark-gpu-os.md#44-the-model-plugin-abi). They are the architecture's
    own projections. **None has been measured on DGX Spark.** [§8](#8-gpu-measurement-plan) is the
    plan that replaces each one. Where a figure rests on a live measurement taken on *other*
    hardware, that is stated.

### 3.1 The stack

| # | Role | Model | Backend | Quantization | Declared weights | Residency | Startup behaviour |
|---|---|---|---|---|---:|---|---|
| 1 | **Primary reasoning** | **Gemma 4 26B-A4B QAT** + `mmproj` projector | vLLM (pending Q1) · llama.cpp fallback | int4 QAT weights, KV `q8_0`/`q4_0` | **15.0 + 1.0 GB** | **Pinned** | Loaded at boot, in-process with the GRM. Warm-up captures graphs for declared shapes; alias `shinrai-genius` flips only after readiness is green |
| 2 | **Fast lane** | **Gemma 4 4B** | vLLM or llama.cpp | int4 | **2.5 GB** | **Off-GPU** (see [OQ-3](#11-open-questions)) | Not loaded on Spark. B1 removes it from the resident set; placement is unresolved |
| 3 | **Embedding** | **bge-m3** | llama.cpp | Q8 | **0.7 GB** | **Pinned** | Always-on. Batch-1 interactive lane with a captured CUDA graph, separate from the throughput lane ([§22.5](spark-gpu-os.md#225-delete-the-fixed-overheads)) |
| 4 | **Reranker** | **bge-reranker-v2-m3** | llama.cpp | FP16 | **1.2 GB** | **Pinned** | Always-on. Bounded forward passes, holds no KV |
| 5 | **OCR** | **Unlimited-OCR 3B** (baidu, MIT) | PyTorch | int8 | **3.5 GB** | **Warm** | Bytes reserved at boot, process started on first ingest. Supersedes PaddleOCR, which retires from Spark |
| 6 | **Vision** | **Gemma 4 `mmproj`** (primary) · Qwen3.5-9B (transitional) | as (1) · vLLM | int4 | **0 GB** (shared) · **5.5 GB** | **Shared with (1)** · **On-demand** | The projector loads with the primary model at zero marginal cost. The 9B is retained on-demand until the eval gate in [§3.3](#33-the-vision-consolidation) clears |
| 7 | **Speech** | **kotoba-whisper** (JA) + **faster-whisper-large-v3-turbo** + sherpa-onnx diarization | CTranslate2 | int8 | **1.6 GB** | **Warm** | Bytes reserved at boot; CPU→GPU migration is the payoff of the arm64 port |

**Declared weights, all tiers: 28.5 GB** with the transitional vision runner, **23.0 GB** without.

### 3.2 What the Gemma 4 decision changes, and what it does not

| Component | Before | After | Why |
|---|---|---|---|
| Primary | Gemma 4 26B-A4B QAT int4 | **Unchanged** | Already the architecture's choice. BF16 does not fit under any arrangement ([§1.1](spark-gpu-os.md#11-the-finding)) |
| Fast lane | Qwopus / Qwen3.5-4B | **Gemma 4 4B int4** | Family consolidation. Also removes a model AGENTS.md records as *not safety-aligned* from a tenant-facing path |
| Vision | Qwen3.5-9B, separate runner | **`mmproj` on the primary** | Gemma 4 is natively multimodal; production already retired a separate vision server for the same reason on x86 |
| Embedding / rerank | bge-m3, bge-reranker-v2-m3 | **Unchanged** | No Gemma 4 embedding or reranking variant is documented. "Gemma 4 for the LLM tier" is not "Gemma 4 for everything" |
| OCR | Unlimited-OCR 3B | **Unchanged** | A 3B MoE document parser, MIT-licensed, that beats the alternatives on OmniDocBench. Not an LLM-tier decision |
| Speech | kotoba-whisper + turbo | **Unchanged** | See [§3.4](#34-speech-what-not-to-consolidate) |
| Deterministic extractors | LiteParse / ODL / `coords.py` | **Unchanged, and load-bearing** | The TRUST law: a VLM never draws bounding boxes. Measured on this stack — Qwopus emitted `bbox_2d` at IoU ≈ 0. No model decision touches this |

### 3.3 The vision consolidation

The strongest single simplification the Gemma 4 decision offers, and the one most worth gating
properly.

**The case for it.** The projector loads with the primary model at zero marginal memory. Retiring
the 9B frees 5.5 GB and removes a runner process, its port, its health probe and its arm64 port
risk. Production has already run this experiment on x86: on real engineering drawings the 26B found
plate and holes, was faster, and parsed a Japanese φ-disk that the smaller vision model failed on.

**The case for caution.** That comparison was on `sm_89` with llama.cpp and `mmproj`. Whether the
same artifact pairing survives a vLLM port is [Q1b](#62-the-gap-in-q1). And the 9B currently serves
Factory SketchIR as a fallback worker, so retiring it is a product decision as much as an
infrastructure one.

**Recommendation.** Keep the 9B **on-demand** and budgeted through Phase 2. Retire it only when an
eval on the recorded Factory corpus shows the `mmproj` path at parity. Until then the 5.5 GB is
reserved at boot, as [§5](#5-residency-policy) requires of every declared tier.

### 3.4 Speech: what not to consolidate

`AGENTS.md` records that Gemma 4 accepts audio natively, and the hybrid meetings doctrine already
anticipates it as an optional Layer 3. This report **does not** propose folding ASR into the primary
model, and the reason is worth stating so the idea does not resurface as an obvious saving.

Verbatim transcription and language understanding are different jobs with different failure modes. A
generative model asked to transcribe can produce fluent text that was never spoken, and there is no
signal in the output that distinguishes it from a correct transcript. Layer 1 stays a dedicated ASR
model producing diarized verbatim segments; the genius synthesises minutes *from* that transcript.
Audio-in is an augmentation for proper-noun disambiguation, eval-gated, never a replacement.

---

## 4. Resource budget

**Target: 128 GB, never intentionally exceeded.**

### 4.1 Outside the runtime's reach

| Region | Size | Owner |
|---|---:|---|
| Host OS + Grace + page cache | 10.0 GB | Kernel |
| CUDA context, cuBLAS workspaces, fragmentation headroom | 6.0 GB | Driver |
| **Not available to Spark** | **16.0 GB** | |
| **`total_device_bytes`** | **112.0 GB** | Configured: `112_000_000_000` |

!!! warning "This is the budget's least reliable line"
    Day 1 of the spike measures allocatable-versus-nominal directly, and the spike's own note calls
    the delta *"frequently surprising"*. On unified memory the boundary between host and device is a
    policy, not a bus. If the measured figure differs from 112 GB, **every row below moves**, and
    the KV pool absorbs the difference because it is the only elastic line.

### 4.2 Within `total_device_bytes`

| Region | Scenario A (transitional) | Scenario B (consolidated) | Class |
|---|---:|---:|---|
| Safety margin — never allocated | 6.0 GB | 6.0 GB | `reserve_bytes` |
| Gemma 4 26B-A4B int4 weights | 15.0 GB | 15.0 GB | Pinned |
| `mmproj` vision projector | 1.0 GB | 1.0 GB | Pinned |
| bge-m3 Q8 | 0.7 GB | 0.7 GB | Pinned |
| bge-reranker-v2-m3 FP16 | 1.2 GB | 1.2 GB | Pinned |
| Unlimited-OCR 3B int8 | 3.5 GB | 3.5 GB | Warm — reserved at boot |
| ASR turbo int8 | 1.6 GB | 1.6 GB | Warm — reserved at boot |
| Qwen3.5-9B vision int4 | 5.5 GB | — | On-demand — reserved at boot |
| **Weights subtotal** | **28.5 GB** | **23.0 GB** | |
| Activation / chunked-prefill high-water | 10.0 GB | 10.0 GB | Bounded by prefill width |
| LLM runner process overhead | 2.0 GB | 2.0 GB | Fixed |
| Non-LLM process overhead (5 processes) | 1.0 GB | 1.0 GB | Fixed |
| **KV pool** | **60.0 GB** | **60.0 GB** | Elastic within the engine |
| **Unallocated slack** | **4.5 GB** | **10.0 GB** | Held deliberately |
| **Total** | **112.0 GB** | **112.0 GB** | |

**The budget fits, in both scenarios, with slack.**

### 4.3 Why the consolidation savings are banked, not spent

Retiring the 9B frees 5.5 GB. The obvious move is to grow the KV pool to 65.5 GB. **Do not.** Three
reasons, in order of force:

1. **vLLM pre-allocates the pool at startup and never returns it.** Combined with
   [B8](implementation-feasibility-review-2026-07-26.md#b8-model-unload-does-not-return-memory-to-the-pool),
   an over-sized pool is not a reversible mistake — it is memory that the next model to load cannot
   have, discovered at the moment it tries.
2. **The pool is already 2.4× the sizing target.** Thirty concurrent 32k sessions consume 24.9 GB of
   60. Growing an over-provisioned pool buys nothing measurable.
3. **Activation high-water is the largest unmeasured number in the table**, and
   [risk 4](spark-gpu-os.md#21-design-review-known-gaps-and-open-problems) already flags vision
   activation spikes on multi-page documents as unbounded. Slack is where that lands if the 10 GB
   estimate is low.

Reclaim the slack into the pool once [§8](#8-gpu-measurement-plan) reports real numbers — not before.

### 4.4 Capacity under a 60 GB pool

Using the two-term model at the declared anchor coefficients
(`n × 21,760 B + 115,964,416 B` per sequence, reproduced by Phase 1 to 0.5 % against a live
measurement — but on `sm_89`, not Spark):

| Context per session | Bytes/session | Concurrent sessions holding KV |
|---:|---:|---:|
| 8k | 0.294 GB | **203** |
| 32k | 0.829 GB | **72** |
| 100k | 2.292 GB | **26** |
| 200k | 4.468 GB | **13** |

Thirty users at 32k: **24.9 GB, 41 % of the pool.** The eight-user worst case from
[§1.2](spark-gpu-os.md#12-the-same-workload-quantized) is 9.2 GB, 15 %.

!!! danger "Capacity is not the binding constraint"
    The pool holds 72 sessions at 32k. The machine sustains roughly **13 concurrent decoders** at
    50 ms inter-token latency, because at long context decode is dominated by KV *traffic*, not
    capacity. Any capacity number quoted without its bandwidth counterpart overstates the box by
    about 5×.

### 4.5 If the budget stops fitting

Ordered by what to give up first, so the decision is made now rather than under pressure:

| Trigger | Response |
|---|---|
| Allocatable memory measures below ~112 GB | Shrink the KV pool. It is the only elastic line and it has 2.4× headroom |
| Activation high-water measures above 10 GB | Spend the slack; then cap chunked-prefill width; then cap concurrent vision requests |
| Measured `C` (per-sequence constant) materially above 116 MB | Cap concurrency on **sequence count**, not tokens, and evict idle sessions regardless of size |
| Q4 fails — QAT int4 degrades Japanese quality | Rebuild around the **12B as primary** (7.0 GB, freeing 9 GB). **Do not attempt BF16 26B** |
| A second LLM is genuinely required | It comes out of the KV pool, and it re-opens B1. Not a manifest drop — an architecture decision |

---

## 5. Residency policy

Every runtime component, not only the models. **Pinned** means resident from boot and never evicted;
**Warm** means bytes reserved at boot with the process started on demand and kept alive; **On
demand** means bytes reserved at boot with the process started and stopped per use.

!!! important "Reserved at boot is the whole point of the classification"
    All three tiers reserve their weight bytes at boot. Warm and on-demand describe **when the
    process runs**, not whether the memory is budgeted. Under a pre-allocated KV pool, a tier whose
    bytes were not withheld has nowhere to load into later — which is why
    `weights_pool_bytes` exists in Phase 1 and why production asserts it is declared.

### 5.1 Model plane

| Component | Tier | Why |
|---|---|---|
| Gemma 4 26B-A4B int4 + `mmproj` | **Pinned** | The brain. Every interactive turn needs it, and a cold load is 4–15 s of a user waiting. B1 puts the allocator in this process, so it cannot be evicted without evicting the GRM |
| bge-m3 embedding | **Pinned** | On the critical path of every grounded turn, at ~5 ms. A load penalty here would exceed the work by orders of magnitude |
| bge-reranker-v2-m3 | **Pinned** | Same path, same argument. 1.2 GB is cheap against a round trip |
| Unlimited-OCR 3B | **Warm** | Ingest is bursty and asynchronous — nobody watches a document parse the way they watch a token stream. Kept alive between bursts because ingest arrives in batches |
| ASR turbo + kotoba-whisper | **Warm** | Meeting audio arrives in sessions, not continuously. Latency tolerance is a transcript, not a token |
| Qwen3.5-9B vision | **On-demand** | Largest non-LLM at 5.5 GB, and the one the `mmproj` path is expected to make redundant. Transitional by design |
| Gemma 4 4B fast lane | **Off-GPU** | B1 removes it from the resident set. Placement unresolved — [OQ-3](#11-open-questions) |
| Gemma 4 BF16, any size | **Never resident** | 4× memory, 4× decode bandwidth, forfeits the FP4 tensor path. Offline evaluation profile only |

### 5.2 Control plane

| Component | Tier | Why |
|---|---|---|
| Gateway (ASGI, middleware, routes) | **Pinned** | The process. Not a memory tenant in any meaningful sense |
| Scheduler loop, queues, fairness | **Pinned** | One loop, always running. Its cost is CPU and a tick |
| Admission controller | **Pinned** | The single final authority. A path that can be bypassed is a path that can exhaust the machine |
| GPU Resource Manager | **Pinned**, in the engine process | B1: the manager must live where allocation happens |
| Model Manager, registry, alias table | **Pinned** | Control-plane state, kilobytes. Must survive every model transition |
| Health registry and probes | **Pinned** | Must be able to report during a failure, which means it cannot be part of what failed |
| Hostguard / zero-persistence auditor | **Pinned** | Gates readiness on every probe, not only at boot, because a mount can change under a running process |
| Observability (metrics, decision log) | **Pinned** | A decision without a record is a bug. Not optional in any profile |

### 5.3 Compute sidecars

| Component | Tier | Why |
|---|---|---|
| Ingest sidecar (LiteParse, pypdfium2, ODL) | **Warm**, CPU | Stateless and CPU-bound. Competes with inference for 20 cores, so it is capped rather than resident |
| SearXNG | **Warm**, CPU | Egress stays server-side so the tenant network stays clean. Negligible memory |
| Factory render (OpenSCAD) / compile (CadQuery) | **On-demand**, CPU | CPU-bound, bursty, and arguably desktop work. No GPU claim |
| PaddleOCR | **Retired from Spark** | Hardest arm64 story in the port list, and Unlimited-OCR supersedes it. Desktop CPU or nothing |
| TRELLIS.2 mesh | **Deferred** | Custom CUDA kernels, eval-only feature. Not worth blocking the programme on |

---

## 6. Runtime validation plan

### 6.1 Backend capability matrix

Assessed against the six capabilities the brief names. **Every "unvalidated" below is unvalidated on
arm64 + `sm_121`, which is the only platform that matters.**

| Capability | vLLM (proposed) | llama.cpp (fallback and control) |
|---|---|---|
| **Gemma 4 architecture** | Assumed. Unvalidated on this platform | **Proven in production** on `sm_89` — 26B-A4B + `mmproj`, 256K context, iSWA. Unvalidated on `sm_121` |
| **4-bit inference** | ⚠ **Format risk — see [§6.2](#62-the-gap-in-q1)**. vLLM's int4 path is compressed-tensors / AWQ / GPTQ over safetensors, not GGUF | **Proven.** The QAT GGUFs are what production runs today |
| **Streaming** | Native, assumed | **Proven**, including SSE through the product gateway |
| **Continuous batching** | Native and the primary reason to prefer vLLM. PagedAttention gives real paged KV | **Weaker.** Slot model, not paged. Elastic-pool plans would need rebuilding on slots — the "biggest single blow to the design" |
| **Long context (256K)** | Assumed. Chunked prefill is native | **Proven** at `-c 524288 -np 2 --kv-unified` in production |
| **Plugin architecture** | Satisfies the five-method ABI in principle. In-process runner co-resident with the GRM per B1 | Satisfies it equally. The ABI was written to be engine-agnostic and this is exactly what it abstracts |
| **Tool calling** | ⚠ Must be tested explicitly and early — the spike names this, and the codebase carries a defect where an OpenAI-compatible gateway hung on `tool_calls` | **Proven**, with `--jinja` and `--reasoning-format deepseek` |
| **Speculative decoding** | Unknown | **Measured: does not engage** for these GGUFs. Both `-md` and the MTP head log "no implementations specified" |

### 6.2 The gap in Q1

**Q1 as written asks whether vLLM runs on `sm_121`. It does not ask whether vLLM can consume the
artifact this stack actually has.** Those are different questions, and the second is the more likely
to fail.

The evidence for the concern is in the architecture's own documents. The reference registry layout
in [§4.4](spark-gpu-os.md#44-the-model-plugin-abi) shows `model-00001.safetensors` *and*
`mmproj.gguf` — two formats in one artifact. `mmproj` is a llama.cpp construct; vLLM handles
multimodal projectors through an entirely different path. The QAT int4 weights production runs today
are GGUF. And the KV flags the whole memory model is calibrated on — `-ctk q8_0 -ctv q4_0` — are
llama.cpp flags with no direct vLLM equivalent.

A green Q1 with an unusable artifact is a real outcome, and it would be discovered *after* the
platform work looked successful. **This report therefore adds a question to the spike:**

> **Q1b — Does the selected engine load the Gemma 4 int4 artifact this project will actually ship,
> including the vision projector, and does the KV quantization the memory model assumes exist on
> that engine?**
>
> **If NO:** either re-quantize Gemma 4 into the engine's native int4 format and **re-run Q3 and Q4**
> against the re-quantized weights — a different quantization is a different model for both memory
> and quality purposes — or fall back to llama.cpp, where the artifact is known to work.

Q1b is rated a **BLOCKER**. It costs perhaps half a day inside the spike and it is the difference
between choosing an engine and discovering one.

### 6.3 Backend risks

| # | Risk | Severity | Notes |
|---|---|---|---|
| BR-1 | vLLM does not build or serve on arm64 + `sm_121` | **BLOCKER** | Q1. Falls back to llama.cpp: no real paged KV, elastic-pool plans rebuild on the slot model |
| BR-2 | vLLM cannot consume the Gemma 4 int4 artifact | **BLOCKER** | Q1b. Forces re-quantization (invalidating Q3 and Q4) or the llama.cpp fallback |
| BR-3 | Tool calling fails or hangs on the selected engine | **HIGH** | A serving engine that cannot do tool-calling turns cannot run the agent loop regardless of its speed |
| BR-4 | `mmproj` has no vLLM equivalent, breaking vision consolidation | **HIGH** | Would keep the 9B resident and cost 5.5 GB, but does not break the architecture |
| BR-5 | Cancellation does not free KV promptly | **HIGH** | A named vLLM footgun. Freeing at request-object GC rather than on cancel means a departed client holds KV. Conformance-testable |
| BR-6 | PTX JIT on first request produces a pessimistic benchmark | **MEDIUM** | Fully mitigated by discarding call one in the harness. Named here because it produces a *wrong number that looks real* |
| BR-7 | MoE expert scatter degrades per-stream latency with batch width | **MEDIUM** | ~2.2 GB/step at batch 1 rising to ~15 GB/step as the expert union closes. A scheduler concern, not an engine defect |

---

### 6.4 Runtime startup sequence

The proposed sequence, reviewed against what Phase 1 actually builds in `bootstrap/container.py`.

#### 6.4.1 Findings on the proposed order

**Two things are in the wrong place and three are missing.**

| # | Finding | Severity |
|---|---|---|
| S-1 | **Memory budget is placed after model registration.** This inverts a dependency: registering or enabling a model requires an authority to reserve its weight bytes against. Phase 1 builds memory at step 2 and models at step 5, which is correct. As proposed, a model could load before there is a budget to charge it to — which is the advisory-ledger failure arriving by a different route | **HIGH** |
| S-2 | **Host assertions are absent.** The zero-persistence auditor must run *before* anything allocates or binds. Production refuses to boot with swap enabled, and that check is worthless if it happens after the KV pool exists | **HIGH** |
| S-3 | **Identity provider construction is absent.** Under the production profile it raises at construction until mTLS ships. That must be a boot failure before the gateway binds, not a per-request 401 after it | **MEDIUM** |
| S-4 | **"Ready" is treated as a single terminal state.** Phase 1 correctly distinguishes startup, liveness and readiness. A runtime with zero registered models is **live and not ready**, and the sequence must be able to end there | **MEDIUM** |
| S-5 | **Warm-up and graph capture are absent.** The manifest declares `warmup_prompts`; warming sits between `LOADING` and `READY`, and the alias flip happens only after readiness is green | **LOW** |

#### 6.4.2 The corrected sequence

```text
 1  Configuration          resolve base → profile → env → CLI; assert profile invariants; freeze
 2  Logging                structlog, content-free processors, redaction
 3  Metrics                Prometheus or Null sink; the registry
 4  Host assertions        [S-2] swap off · hibernate masked · coredumps off · rootfs ro
                           FAIL CLOSED — production does not proceed past here
 5  Health registry        components register themselves; three probe kinds
 6  Memory budget          [S-1] the authority, before anything can ask it for bytes
 7  Engine process         Phase 2: start the engine host; the GRM lives with the allocator.
                           The API process waits, or fails closed
 8  Plugin discovery       scan the read-only registry; parse manifests strictly
 9  Signature verification production refuses unsigned artifacts
10  Model registration     manifest → digest → arch and ABI gate → forbidden-flags gate
11  Runtime initialisation reserve weights → load → reconcile declared vs actual (5 % rule)
12  Warm-up                [S-5] capture graphs for declared shapes
13  Readiness → alias flip alias points at the new digest only once readiness is green
14  Scheduler              queues, fairness, admission, the one loop
15  Identity provider      [S-3] production fails closed here if mTLS is absent
16  Gateway                bind last — nothing accepts traffic before the above holds
17  LIVE                   /health/live answers
18  READY                  [S-4] only when a model can serve. Zero models = live, not ready
```

**Shutdown is the mirror, and every stage takes a deadline.** Gateway stops accepting → scheduler
drains → models drain → leases release → engine stops. Unbounded shutdown is not expressible in the
`Component` protocol, deliberately, and every stage must be individually survivable if skipped:
clean shutdown is an optimisation, never a correctness requirement.

---

## 7. Docker validation plan

Validation only — no implementation. Phase 1's container is `python:3.12-slim`, non-root uid 10001,
read-only rootfs, tmpfs scratch, no named volumes, two read-only binds.

### 7.1 The two-image split

Phase 2 introduces a **second image**, and this is the decision to confirm now.

| | `spark-api` (exists) | `spark-engine` (Phase 2) |
|---|---|---|
| **Base image** | `python:3.12-slim` — **keep** | NGC arm64 CUDA base supporting GB10 / `sm_121`. Resolve from NGC rather than building from source on the first attempt |
| **CUDA version** | **None** — enforced by an import-linter contract | Whatever the driver on the box supports. Measured on day 1 of the spike, not assumed |
| **Runtime libraries** | FastAPI, uvicorn, pydantic, structlog, prometheus-client | Engine + CUDA runtime. Note `numpy` is currently on the Phase 1 forbidden list and must be exempted for exactly this package |
| **Architecture** | Any — builds on x86 CI and a developer Mac | arm64 only |
| **Rootfs** | `read_only: true` | `read_only: true` |
| **Scratch** | tmpfs, `noexec,nosuid,nodev` | tmpfs, same flags. Larger — engine scratch is not small |
| **Mounts** | `./config:/etc/spark:ro` | `./config:/etc/spark:ro`, `${SPARK_MODEL_ROOT}:/models:ro` |
| **GPU runtime** | None | `--gpus all` / `nvidia` runtime, device reservation declared in compose |
| **Health check** | `/health/live` | Engine liveness, distinct from model readiness |

**Why the control plane must not gain a CUDA base.** Keeping `spark-api` on a slim base is what lets
it build and test anywhere, and it is what isolated the arm64 risk to Phase 2 in the first place.
Merging the images makes every control-plane change wait on an arm64 GPU builder, and silently
permits `import torch` into the scheduler.

### 7.2 Validation checklist

| Item | What to confirm | Status |
|---|---|---|
| Base image | NGC arm64 CUDA image exists for GB10 and is pullable | ❌ Unvalidated |
| CUDA version | Driver reports `sm_121`; container CUDA matches the host driver | ❌ Unvalidated |
| Runtime libraries | Engine wheels resolve for arm64 without a source build | ❌ Unvalidated |
| **Container startup** | `spark-api` boots, `/health/live` answers, `/health/ready` reports not-ready with an empty registry | ⚠ **Proven in-process, never in a container** — no Docker daemon on the review machine |
| Model mounting | `/models` mounts read-only; the registry discovers a manifest through it; an unsigned artifact is refused in production | ❌ Unvalidated |
| Health checks | Three probe kinds distinguished; a runner with zero free KV reports live-but-not-ready | ⚠ Logic proven, unproven against a real runner |
| GPU runtime config | Device reservation, and a **CI assertion that no service declares a named volume or a writable bind** | ✅ Assertion exists and is mutation-proven |
| Zero-persistence | `disk_writes_outside_tmpfs_total` stays 0 under load | ❌ Unvalidated under load |
| Swap disabled | Confirmed on the host, and the production profile refuses to boot without it | ❌ Unvalidated on the box |

**The gap that matters: the container has never been started.** Phase 1's exit gate ran the object
graph in-process over an ASGI transport, and the architecture revision added a test that resolves
both compose files and builds the real graph — but neither starts a container. A container boot
belongs in the Phase 2 entry gate, and it is cheap.

---

## 8. GPU measurement plan

**Do not estimate.** Every value in [§3](#3-final-model-stack) and [§4](#4-resource-budget) is a
declared projection awaiting replacement. This section states how each is measured, by what
instrument, against what criterion, and what it invalidates if it misses.

### 8.1 Method rules that apply to every measurement

Four rules, each of which prevents a specific way of producing a real-looking wrong number:

1. **Discard the first call.** PTX JIT after an arm64 rebuild is paid once. Benchmarking call one
   produces a pessimistic number that looks like a platform verdict.
2. **Read the real head configuration from `config.json` first.** The layer geometry currently used
   in projections is partly a Gemma-3-27B-family proxy. If the global/local layer ratio differs,
   both prefill cost and KV move materially, and so does everything downstream.
3. **Two points and solve, never one point and assume.** The KV model has two terms and a single
   measurement cannot separate them.
4. **Record the environment with every number.** Driver, CUDA, engine version, flags, model digest.
   A measurement without its configuration is an anecdote.

### 8.2 The plan

| # | Value | Method | Instrument | Pass criterion | If it misses |
|---|---|---|---|---|---|
| M-1 | **Allocatable vs nominal memory** | Allocate a large buffer; confirm coherent CPU/GPU access; record driver-reported available against 128 GB nominal | Driver query + allocation probe | Within ~5 % of the 112 GB assumption | Every budget row moves; the KV pool absorbs the delta |
| M-2 | **Achieved memory bandwidth** | Bandwidth microbenchmark, sustained not peak | Vendor microbenchmark | ≥ 80 % of 273 GB/s | Every decode estimate scales linearly. Re-derive the concurrency envelope |
| M-3 | **Actual model memory** | The runner's own `load()` report, not the manifest's claim. Reconcile declared vs actual through the 5 % rule Phase 1 already implements | `LoadResult.actual_bytes` | Within 5 % of declared, per model | Over-run quarantines the plugin. Under-run corrects the manifest |
| M-4 | **Runtime overhead** | Process RSS and device allocation with the engine loaded and idle, minus M-3 | `nvidia-smi` + process accounting | ≤ 2.0 GB for the LLM runner | Comes out of slack, then the KV pool |
| M-5 | **KV linear term `g`** | Allocate 8k and 128k, one sequence each; solve `g = (KV₁₂₈ₖ − KV₈ₖ)/(131072 − 8192)` | Engine boot log — vLLM logs block count × block size; llama.cpp reports the KV ledger | Within 10 % of 21,760 B/token | Rescale the budget, the concurrency envelope **and** the bandwidth price |
| M-6 | **KV constant term `C`** | From the same two points: `C = KV₈ₖ − 8192 × g` | As M-5 | Within 10 % of 116 MB/sequence | **If larger:** cap concurrency on sequence *count*, not tokens, and evict idle sessions regardless of size |
| M-7 | **KV under `-ctv q4_0`** | Repeat M-5 with the value cache at q4_0 | As M-5 | `g` falls to ~16,640 B/token | Changes the highest-leverage latency knob available |
| M-8 | **The iSWA invariant** | Decode step time and KV footprint at 200k, **with** iSWA and **with** `--swa-full` | Engine timing + KV ledger | ~6× gap on both axes | Confirming it converts a doctrine note into a measured invariant the Model Manager enforces by refusing the flag |
| M-9 | **GPU utilisation** | Sample device utilisation and memory under each load scenario; alongside the budget manager's own `MemorySnapshot` | `nvidia-smi dmon` + `/metrics` | Ledger and device agree within 5 % | **A divergence means the ledger is advisory** — the exact defect B1 names. Treat as a blocker, not a tuning issue |
| M-10 | **Startup time** | Cold weight load from NVMe, per model, first and second boot | Timestamps around `load()` | 4–15 s cold | Sets whether warm and on-demand tiers are viable at all |
| M-11 | **Token throughput** | Decode steps/s at batch 1 and batch 32, second call onward | Engine metrics | ~80–124 at batch 1; ~18–28 at batch 32 | Batch-32 degradation is expected MoE behaviour, not a defect. It sets the batch-width ceiling |
| M-12 | **Prefill throughput (Q2)** | Prefill-only at 8k/32k/100k/200k; FLOPs by the spike's formula ÷ wall time | Timing harness | ≥ 50 TFLOPS | **Cap supported context at 64k**; promote retrieval and context distillation from enhancement to requirement |
| M-13 | **Latency decomposition** | Instrument each phase separately: round trip, embed, rerank, admission, prefill, first token | Per-phase metric families Phase 1 already declares | Fixed overhead ≤ 29 ms optimised | An aggregate latency number cannot be acted on. The decomposition names the fix |
| M-14 | **Continuous batching** | 8 simultaneous sessions mixing context lengths; p50/p95 TTFT and inter-token latency | Load harness | Meets the worst-case table | The core promise of choosing vLLM. If unmet, the reason to prefer it over llama.cpp weakens |
| M-15 | **Cancellation frees KV** | Cancel mid-generation; observe KV occupancy | `RunnerStats` + engine ledger | Freed within one decode step | BR-5. A departed client holding KV is a leak with a queue behind it |
| M-16 | **JA quality (Q4)** | The recorded Japanese probes — keigo drafting, grounded contract Q&A, summarization — against QAT int4 on Spark | Recorded eval corpus | **Parity, not improvement** | Rebuild the budget around the 12B as primary. Never BF16 26B |
| M-17 | **RAG regression (Q4)** | Corporate RAG slice | Recorded baseline | Recall@5 **90.3 %**, citation accuracy **91.5 %**, answer accuracy **31.3 %**, within noise | Same as M-16 |
| M-18 | **Spec decode (Q5)** | 4B as drafter for the 26B; acceptance rate measured separately for structured output and free-form Japanese | Engine metrics | Any positive result | Negative is expected on llama.cpp and already measured there. No architectural impact |
| M-19 | **Zero-persistence under load** | `disk_writes_outside_tmpfs_total` during a full eval run | Phase 1 privacy metric family | **Exactly 0** | Not a tuning failure. A privacy control that does not hold |
| M-20 | **Sustained-load thermals** | Hold full load; watch for clock throttling | Device telemetry | No sustained throttle | Reduce the concurrency promise. Validate cooling before committing capacity to a customer |

### 8.3 Port triage — record an outcome, not an effort

Ten containers, each needing a yes/no. Two are expected to fail and both already have planned
answers, so a failure is a confirmation rather than a problem.

| Container | Expected | Decision if it fails |
|---|---|---|
| llama.cpp CUDA (genius, embed, rerank) | Medium | Blocks the fallback path — escalate |
| Unlimited-OCR (PyTorch) | Medium | Keep OCR on the desktop initially |
| ASR (CTranslate2) | Medium | Stays CPU-side as today |
| Ingest (LiteParse, pypdfium2) | Easy | — |
| ODL tables (JVM) | Easy | — |
| **PaddleOCR / paddlepaddle** | **Hard** | **Retire from Spark** — already the recommendation |
| CadQuery / OCCT | Medium | Keep local; CPU-bound anyway |
| OpenSCAD + xvfb | Easy | — |
| **TRELLIS.2 mesh** | **Hard** | **Defer** — eval-only |
| Sudachi | Easy | Moves to the desktop anyway |

---

## 9. Risks

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| R-1 | **vLLM does not serve on arm64 + `sm_121`** | **BLOCKER** | Q1, timeboxed to one day of debugging. A clean "no" on day 3 beats an ambiguous "maybe" on day 8 |
| R-2 | **The engine cannot consume the Gemma 4 int4 artifact** | **BLOCKER** | Q1b. Re-quantize and re-run Q3/Q4, or fall back to llama.cpp |
| R-3 | **QAT int4 degrades Japanese quality** | **BLOCKER** | Q4 as a *regression* check against recorded numbers. Rebuild around the 12B if it fails |
| R-4 | **Allocatable memory is materially below 112 GB** | **HIGH** | M-1 on day 1. The KV pool is the elastic line that absorbs it |
| R-5 | **The KV constant `C` is larger than projected** | **HIGH** | M-6. Changes the eviction policy from token-based to sequence-count-based — a design change, not a tuning one |
| R-6 | **Activation high-water exceeds 10 GB under vision** | **HIGH** | 4.5–10 GB of slack absorbs it. Then per-request activation admission for vision and a tile cap |
| R-7 | **Tool calling fails on the selected engine** | **HIGH** | Named test, early. The agent loop does not run without it |
| R-8 | **Container has never been booted** | **HIGH** | Phase 2 entry gate. Cheap, and it is how three defects reached `docker-compose.yml` unnoticed |
| R-9 | **`forbidden_flags` still has no enforcement point** | **HIGH** | Deferred from the architecture revision (R4) with reason — no engine exists to check argv against. **First commit of Phase 2** |
| R-10 | **The GRM ledger diverges from device reality** | **HIGH** | M-9. A divergence is B1 reasserting itself, not a metrics bug |
| R-11 | **Cancellation does not free KV promptly** | **MEDIUM** | M-15, and a conformance-suite item before it is engine code |
| R-12 | **PTX JIT produces a pessimistic first measurement** | **MEDIUM** | Discard call one, explicitly, in the harness |
| R-13 | **MoE batch-width degrades per-stream latency** | **MEDIUM** | M-11 sets the ceiling. `policy.max_batch_width` is the declared lever |
| R-14 | **Vision consolidation does not survive the vLLM port** | **MEDIUM** | Keep the 9B budgeted and on-demand until the eval clears. Costs 5.5 GB, breaks nothing |
| R-15 | **Fast lane off-GPU is too slow to be a fast lane** | **MEDIUM** | OQ-3. Measure before committing; the lane exists for latency |
| R-16 | **Thermal throttling under sustained load** | **MEDIUM** | M-20. Validate cooling before promising capacity to a customer |
| R-17 | **PaddleOCR / TRELLIS arm64 failure** | **LOW** | Both expected. Both have planned answers |
| R-18 | **Spec decode does not engage** | **LOW** | Already measured negative on llama.cpp. No architectural impact |

---

## 10. Blockers

Four. Each blocks Phase 2's engine decision, and the fourth is the precondition for the other three.

| # | Blocker | Why it blocks | Resolution |
|---|---|---|---|
| **B-1** | **No DGX Spark hardware evidenced** | Every measurement below depends on it. Nothing in the repository references `sm_121`, GB10, or an arm64 host | Provision the box, stage the models to NVMe, confirm driver and CUDA. **Day 1** |
| **B-2** | **Q1 unanswered — does vLLM serve on arm64 + `sm_121`** | Phase 2 selects the engine. A "no" rebuilds the data plane on llama.cpp and re-scopes elastic KV. Building first and measuring second is how that becomes expensive | Execute days 2–3 of the spike. Timebox debugging to one day |
| **B-3** | **Q1b unanswered — does the engine consume the Gemma 4 int4 artifact** | New in this report. A green Q1 with an unusable artifact is a plausible outcome discovered late | Half a day inside the spike. Load the real artifact, including the projector, and exercise the KV quantization the memory model assumes |
| **B-4** | **Q4 unanswered — does QAT int4 hold Japanese quality** | Decides the primary model. A failure rebuilds the budget around the 12B. This is the workstream most likely to be skipped under time pressure, and the one that decides the product | Day 5. Regression check against recorded numbers, not intuition |

**Q2, Q3 and Q5 are not blockers.** They tune the design: Q2 caps context, Q3 rescales the budget,
Q5 has no architectural impact. They must still be measured, but Phase 2 can begin without them.

---

## 11. Open questions

| # | Question | Owner | Needed by |
|---|---|---|---|
| **OQ-1** | Which artifact format does the Gemma 4 int4 plugin ship — GGUF, or safetensors + compressed-tensors? The registry layout currently shows both | Platform | Before Q1b, because it determines what gets loaded |
| **OQ-2** | Does the vision projector have a working equivalent on the selected engine, or is `mmproj` a llama.cpp-only construct? | Platform | Before the 9B retirement decision |
| **OQ-3** | **Where does the Gemma 4 4B fast lane run?** B1 says "small enough to run acceptably elsewhere", which is an assertion. The lane exists for sub-second latency, and desktop CPU inference is not obviously that | Architecture | Before Phase 2 sizes the desktop |
| **OQ-4** | Is the recorded Japanese eval corpus frozen and reproducible on the Spark box? Q4 compares against recorded results, which requires the same corpus | Evaluation | Before day 5 |
| **OQ-5** | What is the real layer geometry from Gemma 4's `config.json`? Several projections still use Gemma-3-27B-family proxies | Platform | Day 1, before any FLOP or KV computation |
| **OQ-6** | Does retiring the 9B break Factory SketchIR, which uses it as a fallback worker? | Product | Before the retirement, not after |
| **OQ-7** | Who owns the Phase 2 entry gate — specifically, who signs off that the results table is filled? | Programme | Before Phase 2 starts |

---

## 12. Phase 2 readiness assessment

| Item | Status | Classification |
|---|---|---|
| Architecture documents | ✅ Complete | — |
| Architecture reviews (×2) | ✅ Complete | — |
| Implementation feasibility review | ✅ Complete | — |
| Architecture revision (Gemma 4) | ✅ Complete | — |
| Phase 1 foundation | ✅ Complete — 634 tests, mypy strict clean, 7/7 contracts kept | — |
| Model stack decision | ✅ **Complete — this report** | — |
| Resource budget | ✅ **Complete — this report**, on declared numbers | — |
| Residency policy | ✅ **Complete — this report** | — |
| Measurement plan | ✅ **Complete — this report** | — |
| Docker validation plan | ✅ **Complete — this report** | — |
| Startup sequence | ✅ **Complete — this report**, 5 findings | — |
| DGX Spark hardware | ❌ Unevidenced | **BLOCKER** |
| Q1 — vLLM on `sm_121` | ❌ Unanswered | **BLOCKER** |
| Q1b — engine consumes the artifact | ❌ Unanswered | **BLOCKER** |
| Q4 — JA quality on QAT int4 | ❌ Unanswered | **BLOCKER** |
| Q2 — prefill throughput | ❌ Unanswered | HIGH |
| Q3 — KV cost model on Spark | ❌ Unanswered | HIGH |
| Allocatable-vs-nominal memory | ❌ Unmeasured | HIGH |
| Activation high-water | ❌ Unmeasured | HIGH |
| Container boot | ❌ Never performed | HIGH |
| `forbidden_flags` enforcement (R4) | ⏳ Deferred, with reason | HIGH |
| Port triage outcomes | ❌ Not started | HIGH |
| Tool calling on the engine | ❌ Unvalidated | HIGH |
| Q5 — speculative decoding | ❌ Unanswered | MEDIUM |
| Fast-lane placement (OQ-3) | ❌ Unresolved | MEDIUM |
| Vision consolidation eval | ❌ Not run | MEDIUM |
| Bandwidth ledger (C5) | ⏳ Deferred to P3 | MEDIUM |
| `RunnerStats.bandwidth_bytes_per_step` | ⏳ Recommended before the first runner | MEDIUM |
| Prefill cost model (C2) | ⏳ Deferred | MEDIUM |
| Manifest additive fields (C1, C3, C4) | ⏳ Deferred | LOW |
| Thermal validation | ❌ Unmeasured | LOW |
| Spike doc corrections (C6) | ⏳ Deferred | LOW |

**Summary: 11 complete · 4 blockers · 9 high · 6 medium · 3 low.**

Everything that can be decided by reasoning has been decided. Everything outstanding requires the
hardware.

---

## 13. Final recommendation

### NOT READY FOR PHASE 2

The design is sound, Phase 1 is sound, and the Gemma 4 int4 decision is confirmatory rather than
disruptive. **Nothing in this report asks for a redesign.** The verdict rests on one thing: Phase 2's
first act is to choose and integrate an inference engine, and the measurement that decides which
engine has not been taken.

### What must be completed first

Exactly four items, all of them measurement:

1. **Provision DGX Spark** and confirm the platform — driver, CUDA, `sm_121`, unified-memory
   behaviour, allocatable-versus-nominal, achieved bandwidth, swap disabled. *(B-1, one day)*
2. **Answer Q1** — does vLLM serve on arm64 + `sm_121`, with streaming, tool calling, chunked
   prefill and prefix caching. *(B-2, two days, timeboxed)*
3. **Answer Q1b** — does the selected engine load the Gemma 4 int4 artifact this project will
   actually ship, including the vision projector and the KV quantization the memory model assumes.
   *(B-3, half a day)*
4. **Answer Q4** — does QAT int4 hold Japanese quality against the recorded baseline. A regression
   check, not an improvement check. *(B-4, one day)*

Q2, Q3 and Q5 should be measured in the same window — they are already scoped into the same
six-to-eight days — but they tune rather than block.

### How to sequence it without losing time

Adopt the **P2a / P2b split** from [§2.1](#21-what-complete-phase-0-can-and-cannot-mean-here). P2a is
the spike executed under a Phase 2 label; P2b is runtime integration and does not begin until P2a
names an engine with evidence. The programme keeps its schedule and the falsifier still runs before
code depends on it.

Two items should land at the very start of P2b, before the first runner is written, because both
become ABI changes afterwards:

- **`LoadProfile` gains the resolved argument set, and the Model Manager refuses a load whose argv
  intersects `forbidden_flags`** (R-9). `--swa-full` on Gemma 4 iSWA is 6× KV and 6× step time, and
  the control is declared today with nowhere to fire.
- **`RunnerStats` gains `bandwidth_bytes_per_step`**. The ABI table contracts `Stats()` to return a
  bandwidth estimate and the dataclass does not carry one. Adding it while `NullRunner` is the only
  implementation is free; adding it later is an `ABI_VERSION` bump that invalidates every
  conformance run to that point.

### The standard to hold

The spike's own framing is the right one and it is worth repeating as the closing line of Phase 0:

> A spike that returns "vLLM does not work on this platform" in four days has done its job.

Optimise the remaining Phase 0 work for **speed of falsification**, not for confirming that the
design is correct. A clean "no" on day three is the most valuable output this phase can produce.

---

## Related

- [P0 platform spike](spark-p0-spike.md) — the specification this report completes and extends with Q1b
- [Architecture Revision 2026-07-27](spark-architecture-revision-2026-07-27.md) — the Gemma 4 validation and the 128 GB budget this report refines
- [Spark Runtime Phase 1 foundation](../implementation/spark-runtime-phase1.md) — the completed control plane
- [Implementation Feasibility Review 2026-07-26](implementation-feasibility-review-2026-07-26.md) — the governing authority, and the source of B1 and B8
- [SHINRAI GPU OS](spark-gpu-os.md) — the serving architecture, the memory arithmetic and the build sequence
- [Spark stateless compute](spark-stateless-compute.md) — component classification, the arm64 port list and the port registry
- [Corporate RAG results 2026-07-25](../evaluation/corporate-rag-results-2026-07-25.md) — the quality baseline Q4 measures against
