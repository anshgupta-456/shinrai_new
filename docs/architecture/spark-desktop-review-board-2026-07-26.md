---
title: Architecture Review Board — GPU OS + Desktop Runtime
description: Adversarial pre-implementation review of the Spark GPU OS and Desktop Runtime architectures. 104 findings with severity, cause, consequence, fix, cost and priority.
date: 2026-07-26
last_updated: 2026-07-26
---

# Architecture Review Board — Spark GPU OS + Desktop Runtime

!!! warning "Scale assumption corrected — read the feasibility review alongside this"
    This review was written against a **"thousands of enterprise users"** assumption. The real
    target is **20–30 active concurrent users**. Under the corrected target, three findings change:
    `RM-1` (the CUDA VMM memory broker) is **withdrawn**, `KV-7` drops from Critical to Medium, and
    `SC-1`'s Dominant Resource Fairness recommendation is replaced by a per-user prefill token
    bucket. The overall verdict below is likewise superseded by
    [Implementation Feasibility Review 2026-07-26](implementation-feasibility-review-2026-07-26.md),
    which reaches **approved-with-conditions** on fourteen blockers. Everything else here stands.

!!! danger "Verdict: **NOT APPROVED** for implementation in current form"
    Twelve **Critical** findings must close before code is written. The most important is that
    [the GPU Resource Manager cannot enforce anything it claims to own](#gm-1) — it is a spreadsheet
    describing allocations made by other processes. Every capacity, safety-margin and admission
    guarantee in the GPU OS rests on that enforcement, and none of it is real yet.
    Full verdict and gate list in [§15](#15-final-verdict).

| Field | Value |
|---|---|
| Review date | **2026-07-26** |
| Documents under review | [`spark-gpu-os.md`](spark-gpu-os.md) (2 895 L) · [`desktop-runtime.md`](desktop-runtime.md) (2 569 L) · [`spark-stateless-compute.md`](spark-stateless-compute.md) (1 027 L) · [`spark-architecture-review-2026-07-25.md`](spark-architecture-review-2026-07-25.md) (712 L) · [`spark-p0-spike.md`](spark-p0-spike.md) (300 L) |
| Stance | Adversarial. Correctness of the design is **not** assumed |
| Deployment assumption | Production, thousands of enterprise users, multi-year lifetime |
| Findings | **104** — 12 Critical · 34 High · 41 Medium · 17 Low |
| Relationship to the 2026-07-25 review | That review asked *"what is missing?"*. This one asks *"what is wrong, and what breaks in production?"*. Items already open there are **not** re-listed unless this review changes their severity or finds the proposed fix inadequate |

Findings carry stable IDs (`GM-3`, `KV-7`) so they can be tracked in issues. Priorities use the
existing scale: **P0** blocks implementation, **P1** blocks beta, **P2** is post-GA.

---

## 1. GPU memory management

The short answer to *"is GPU memory management complete?"* is **no, and it is not merely
incomplete — its central claim is unenforceable as architected.** Nine of the twelve findings below
follow from that one structural fact.

### GM-1

**Severity: Critical**

**Problem.** [§3.4](spark-gpu-os.md#34-the-gpu-resource-manager) states: *"One allocator, one
ledger, no exceptions. Every byte of device memory is requested from the GRM, including runner
activations."* No mechanism exists by which this can be true.

**Why it happens.** [§2.2](spark-gpu-os.md#22-container-topology) puts **one container per runner**.
Each runner is a separate OS process with its own CUDA context and its own framework-level caching
allocator (PyTorch's `CUDACachingAllocator`, or llama.cpp's `ggml` backend buffers). When vLLM calls
`cudaMalloc`, the driver does not consult a userspace ledger in a different container. The GRM can
*record* intentions; it cannot *deny* an allocation. It is advisory bookkeeping wearing the costume
of an allocator.

**Real-world consequence.** Every downstream guarantee is void. The 6 GB safety margin is
[*"Never allocated"*](spark-gpu-os.md#33-the-memory-layout) only if all runners voluntarily respect
a number they cannot see. Admission control answers *"will this OOM in 200 ms?"* from a model of
memory, not memory. The first time a runner's allocator grows a segment the ledger did not predict,
the box OOMs while the dashboard shows headroom. On unified memory with swap disabled
([risk 12](spark-gpu-os.md#15-risks-bottlenecks-and-failure-modes)) the Linux OOM killer selects the
largest-RSS process — the runner holding **every user's KV** — and thirty conversations die at once.

**Suggested fix.** Choose one and write it into the design as binding:

1. **Single-process engine.** One runner process hosts all models; the GRM is in-process and
   allocation genuinely routes through it. Simplest, and it makes the elastic pool of
   [§3.3](spark-gpu-os.md#33-the-memory-layout) real. Costs the container isolation of §2.2.
2. **A GPU Memory Broker** owning physical memory via the CUDA VMM API (`cuMemCreate` /
   `cuMemMap` / `cuMemSetAccess`), exporting shareable handles to runners, which map broker-owned
   memory rather than allocating their own. Preserves process isolation *and* central ownership.
   This is the only option that satisfies both stated goals — see [RM-1](#rm-1).
3. **Accept advisory** and rewrite every guarantee in the document as an estimate, add hard cgroup
   memory limits per runner, and raise the safety margin substantially.

**Complexity.** Option 1: medium. Option 2: high (VMM plumbing, per-framework integration).
Option 3: low, but it downgrades the product's reliability story.

**Priority: P0.** Nothing else in the memory design can be validated until this is settled.

### GM-2

**Severity: Critical**

**Problem.** Unloading a model does **not** release all GPU memory, and the design assumes it does.
[§3.3](spark-gpu-os.md#33-the-memory-layout) marks weights *"SEMI-ELASTIC — shrinks when models
evict"* and the KV pool as *"absorbs all freed space."*

**Why it happens.** Enumerating what survives a `Release()`:

| Retained after unload | Typical size | Why |
|---|---:|---|
| CUDA primary context | 300–500 MB | Destroyed only at process exit |
| Framework caching-allocator segments | 0.5–4 GB | PyTorch returns memory to *its* pool, not the driver. `empty_cache()` frees only fully-unfragmented segments |
| **CUDA graph memory pools** | 0.2–2 GB | A captured graph owns its private mempool. Graphs must be destroyed *before* the pool can be released; ordering bugs here are a known vLLM issue class |
| cuBLAS / cuBLASLt workspaces | 64–512 MB | Per-stream, allocated lazily, freed at handle destruction |
| cuDNN benchmark cache + workspace | 100–800 MB | Persists across model lifetimes in-process |
| FlashAttention workspace + softmax LSE scratch | 0.1–1 GB | Sized to max seen batch × seqlen; high-water, never shrinks |
| `cudaHostRegister`'d pinned buffers | 0.1–1 GB | Explicit unregister required |
| mmap'd weight pages in page cache | **up to full weight size** | [§4.1](spark-gpu-os.md#41-should-everything-stay-resident) relies on page cache; reclaim is lazy and kernel-controlled, not commandable |

**Real-world consequence.** The eviction ladder is a fiction. At the 93 % watermark the system
evicts a 15 GB model and recovers perhaps 8 GB — then evicts another, and another, degrading service
while never reaching its target. Because [§3.3's layout sums to exactly 128 GB with zero slack](#gm-4),
the shortfall has nowhere to come from.

**Suggested fix.** Make **model unload equal runner-process termination**. It is the only operation
that reliably returns everything. This has a design consequence the document must absorb: the
`Release(session_id)` ABI method frees KV, but *model* unload is a container lifecycle event, not an
ABI call — so the hot-swap sequence in [§4.4](spark-gpu-os.md#44-the-model-plugin-abi) must start a
new container and stop the old one, which it already does. For page cache, call
`posix_fadvise(POSIX_FADV_DONTNEED)` on weight files at unload and verify with `mincore`. Measure
actual reclaim in the P0 spike; do not model it.

**Complexity.** Low-to-medium — mostly deleting an assumption and adding a verification step.

**Priority: P0.**

### GM-3

**Severity: Critical**

**Problem.** Zeroization is claimed as a privacy control and is not specified anywhere.
[§3.5](spark-gpu-os.md#35-eviction-the-honest-answer) calls TTL *"a privacy control"*;
[§14.2](spark-gpu-os.md#142-memory-ownership) says KV is *"zeroized"*;
[§4.4's ABI](spark-gpu-os.md#44-the-model-plugin-abi) has `Release()` *"Free KV blocks, zeroize,
confirm."* No policy states **when** (on free or on allocate), **who** performs it, or what it costs.

**Why it happens.** A paged allocator returns freed blocks to a free list. Bytes persist until
overwritten. Without an explicit `cudaMemsetAsync`, tenant B's freshly allocated block contains
tenant A's plaintext KV. This is the same class of bug as uninitialized-page disclosure in an OS.

**Real-world consequence.** The product's foundational claim — that the server forgets — fails in
the most literal way: another customer's conversation is sitting in your freshly allocated block.
Discovered during a security audit, this loses enterprise deals; discovered by a customer, it is a
breach notification.

Measured cost of doing it properly on this hardware:

| Operation | Bytes | Bandwidth cost |
|---|---:|---:|
| Zero one 8k session | 0.29 GB | 1.1 ms |
| Zero one 32k session | 0.81 GB | 3.0 ms |
| Zero one 200k session | 4.47 GB | **16.4 ms** — one full decode step |
| Zero the entire pool | 55 GB | 201 ms |

**Suggested fix.** **Zero on allocate, not on free.** You then pay only for blocks actually reused,
the cost is amortized into the prefill that needed them, and an idle system does no work. Fold the
memset into the first kernel that writes the block where possible. Add a conformance test to the
runner suite that allocates, writes a canary, frees, reallocates, and asserts the canary is gone —
this is exactly the kind of invariant that regresses silently.

**Complexity.** Low to implement, medium to verify across runners.

**Priority: P0.**

### GM-4

**Severity: High**

**Problem.** The memory layout in [§3.3](spark-gpu-os.md#33-the-memory-layout) sums to
**exactly 128 GB**: 10 + 6 + 6 + 38 + 10 + 3 + 55. Zero bytes unallocated.

**Why it happens.** The table was built by filling the nominal capacity rather than by budgeting
against *usable* capacity. Three deductions are missing. **(a)** Marketing "128 GB" is very likely
128 GiB or 128 GB decimal with a firmware/display carveout; either way the figure the kernel reports
is smaller than the figure in the table. **(b)** The 38 GB of weights are `mmap`'d
([§4.1](spark-gpu-os.md#41-should-everything-stay-resident)), so they **live in page cache** — the
same page cache the table separately allots 10 GB. Either the 38 GB is double-counted or the 10 GB
line must be redefined as "page cache *excluding* weights", which leaves nothing for the OCR tmpfs
scratch the design mandates, container overlay filesystems, or ordinary file I/O. **(c)** No
allowance for allocator overhead, THP fragmentation, or the driver's own reserve.

**Real-world consequence.** The system is planned to 100.0 % of a capacity it does not have. The
first real workload discovers this as an OOM, and the 6 GB safety margin — the only slack — is
consumed by accounting error rather than by safety.

**Suggested fix.** Re-derive the table from `MemTotal` measured on real hardware during the P0
spike, not from the datasheet. State explicitly that mmap'd weights are page cache and give the
"other page cache + tmpfs" line its own measured budget. Target ≤ 90 % of usable, not 100 % of
nominal.

**Complexity.** Trivial arithmetic; the work is measuring.

**Priority: P0** — it is an input to every other capacity number.

### GM-5

**Severity: High**

**Problem.** Activation memory is modelled as a per-model constant in the manifest
(`activation_high_water_bytes: 2_147_483_648`) but called as a function of request shape in the
admission predicate (`m.activation_high_water(req.chunk_width)`). Both appear in
[§3.4](spark-gpu-os.md#34-the-gpu-resource-manager) and
[§4.4](spark-gpu-os.md#44-the-model-plugin-abi).

**Why it happens.** Activations scale with batch width × chunk width × active sequence count, and
for vision with tile count and resolution. A scalar cannot express that.
[§21.9 item 4](spark-gpu-os.md#219-smaller-gaps-in-severity-order) already admits vision activations
are unbounded, but treats it as a vision-specific issue rather than a modelling error.

**Real-world consequence.** Admission under-reserves whenever batch width exceeds the shape the
constant was measured at. Since the batch manager *maximizes* batch width within its grant, this is
the common case, not the edge case. The 10 GB activation region is exceeded during exactly the
high-load moments when the safety margin is already thin.

**Suggested fix.** Make the manifest declare **coefficients**, not a constant:
`act_bytes = base + per_seq × n_seq + per_prefill_token × chunk_width (+ per_image_tile × tiles)`.
Require `Load()` to report measured values at the warmup shapes so the GRM can fit and validate the
declared coefficients, in the same spirit as the existing declared-vs-actual weight reconciliation.

**Complexity.** Low.

**Priority: P0.**

### GM-6

**Severity: High**

**Problem.** [§3.5](spark-gpu-os.md#35-eviction-the-honest-answer) proposes *"an opportunistic
compactor that runs during decode bubbles, coalescing a sequence's blocks toward contiguity"* and
calls it a free performance optimization.

**Why it happens.** The proposal reasons about compaction as a compute-cheap pointer exercise. On
this machine, moving KV is a **bandwidth** operation, and bandwidth is the scarcest resource in the
system — the document establishes this itself in
[§3.4](spark-gpu-os.md#34-the-gpu-resource-manager). Compacting a 200k session costs 8.94 GB of
read-plus-write traffic, 32.7 ms — very nearly a whole decode step stolen from every user on the
box. And a bandwidth-saturated machine has no "decode bubbles" by definition; bubbles exist only
when the machine is idle, which is when compaction has no value.

**Real-world consequence.** Either the compactor never runs (harmless, but then block-table sprawl
is unmitigated and the section is decoration), or it runs under load and becomes a self-inflicted
latency spike attributed to nothing visible.

**Suggested fix.** Delete the compactor. Address block-table sprawl at its source: allocate blocks
for a sequence from a per-sequence arena hint so they are born approximately contiguous. If sprawl
is later *measured* to cost more than a few percent, revisit — but gate it on measurement, and give
it a bandwidth budget from the same ledger as everything else.

**Complexity.** Low (removal).

**Priority: P1.**

### GM-7

**Severity: High**

**Problem.** Fragmentation is dismissed:
[risk 6](spark-gpu-os.md#15-risks-bottlenecks-and-failure-modes) rates KV fragmentation *Low* with
mitigation *"PagedAttention eliminates external frag"*, and
[§3.5](spark-gpu-os.md#35-eviction-the-honest-answer) repeats it *"by construction"*.

**Why it happens.** PagedAttention eliminates external fragmentation **inside a homogeneous pool of
uniform blocks**. Three fragmentation sources survive, and
[§21.5](spark-gpu-os.md#215-the-kv-pool-is-heterogeneous-which-the-allocator-design-glosses-over)
identifies the first without connecting it back to the risk rating:

1. **Heterogeneous block sizes.** `kv_bytes_per_token` differs per model, so a 26B block is not a 4B
   block. §21.5 recommends a common 512 KB granularity but the recommendation is never folded into
   §3.3's layout or the risk table.
2. **Arena-level fragmentation.** The pool coexists with weights that grow and shrink and
   activations that spike. External fragmentation moves up one level rather than disappearing.
3. **Host-side THP fragmentation.** On unified memory, transparent huge pages degrade over uptime.
   Losing 2 MB pages raises TLB pressure on a workload that is *already* bandwidth-bound — a silent
   5–15 % throughput loss that appears as "the box got slower after three weeks" with no
   corresponding metric.

**Real-world consequence.** Allocation failures at 70 % reported utilization, and a slow-motion
performance decay across uptime that no dashboard explains.

**Suggested fix.** Adopt §21.5's third option as binding, and propagate it into §3.3 and the risk
table. Set `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` (the actual mitigation for caching
allocator fragmentation, currently unmentioned). Reserve huge pages at boot rather than relying on
THP. Add a `time_since_boot` dimension to throughput dashboards and re-rate the risk to Medium.

**Complexity.** Medium.

**Priority: P1.**

### GM-8

**Severity: Medium**

**Problem.** Image tokens are never priced. Admission computes
`kv_bytes = req.max_tokens × kv_bytes_per_token + kv_seq_const_bytes`, which assumes text.

**Why it happens.** The vision projector converts an image into a substantial number of embedding
tokens that occupy ordinary KV. A 12-page document at 2880 px produces thousands of them, and
`req.max_tokens` — a text-token field supplied by the client — does not describe them.

**Real-world consequence.** Multimodal requests systematically under-reserve KV. Combined with
[GM-5](#gm-5)'s unbounded vision activations, the OCR and vision paths are the two most likely
triggers of an unplanned OOM.

**Suggested fix.** Require the client to declare image count and resolution; make the manifest
declare `kv_tokens_per_image_tile`; price both terms at admission.

**Complexity.** Low.

**Priority: P1.**

### GM-9

**Severity: Medium**

**Problem.** [§21.8](spark-gpu-os.md#218-speculative-decoding-the-optimization-the-design-omitted)
recommends speculative decoding as *"the single largest performance lever available"* and budgets no
memory for it.

**Why it happens.** Spec decode needs the drafter's own KV for the draft window, verification
activations at **4× the normal width** for a 4-token window, and rollback buffers for rejected
tokens. None appear in the 10 GB activation region or the 55 GB pool.

**Real-world consequence.** Enabling the biggest advertised optimization pushes the box into the
safety margin. The likely field outcome is that spec decode gets switched off after an incident and
the 2–3× is never realized.

**Suggested fix.** Add `speculative: {draft_model, window, act_multiplier, kv_overhead_bytes}` to
the manifest; make spec decode an admission-priced feature that the controller can disable under
pressure — it is a genuinely good degradation lever, since turning it off frees memory and costs
only speed.

**Complexity.** Medium.

**Priority: P1.**

### GM-10

**Severity: Medium**

**Problem.** LoRA adapters are absent from the manifest, the GRM, the scheduler and the ABI.

**Why it happens.** `AGENTS.md` records a deliberate no-custom-finetunes policy, so the omission is
intentional. But the ABI is frozen at `min_abi: v1` with five methods and no adapter lifecycle, so
adding LoRA later is a **breaking ABI change** requiring every runner to be revised.

**Real-world consequence.** The first enterprise customer who wants a house-style or
domain-terminology adapter — a routine ask in Japanese enterprise deployments — triggers an ABI
migration across the plugin ecosystem the design exists to enable.

**Suggested fix.** Reserve the surface now without implementing it: add optional
`LoadAdapter/UnloadAdapter/ListAdapters` to ABI v1 as no-ops a runner may decline, and an
`adapters:` block to the manifest schema. Costs nothing today; avoids a migration later.

**Complexity.** Low now, high later. That asymmetry is the whole argument.

**Priority: P2** (but the ABI reservation is **P0**, because ABI freezes are expensive to undo).

### GM-11

**Severity: Medium**

**Problem.** No memory profiler, no allocation-site attribution, no leak detection.
[§19](spark-gpu-os.md#19-monitoring) tracks occupancy and utilization but never answers *"which
component grew?"*

**Why it happens.** Aggregate metrics are easier to collect and sufficient for capacity dashboards.
They are useless for diagnosis.

**Real-world consequence.** A slow leak in one runner presents as gradually worsening admission
rejections. With unified memory, `nvidia-smi` per-process attribution is unreliable, so the usual
first diagnostic tool lies. Mean time to diagnosis is measured in days.

**Suggested fix.** Per-runner RSS and CUDA-reserved trends with linear-regression leak alerting;
periodic allocator snapshots (`torch.cuda.memory_snapshot()` equivalent) retained for the last N
hours; a `memory_by_owner` metric fed by the GRM ledger and reconciled against measured totals —
**the divergence between ledger and reality is itself the single most valuable metric in the
system**, because it directly measures whether [GM-1](#gm-1) is under control.

**Complexity.** Medium.

**Priority: P1.**

### GM-12

**Severity: Low**

**Problem.** No guard pages, no allocation poisoning, no debug allocator mode.

**Why it happens.** Normal for a first design; worth stating because KV blocks are shared
copy-on-write across sequences, so a refcount error is a **cross-tenant data disclosure**, not a
crash.

**Real-world consequence.** The worst bug class in the system is also the one with no detection
mechanism, and it fails silently and plausibly.

**Suggested fix.** A debug mode that poisons freed blocks with a tenant-tagged pattern and validates
on allocate; a refcount fuzzer in CI that randomly shares and diverges prefixes and asserts
isolation. See [KV-3](#kv-3).

**Complexity.** Low.

**Priority: P1** — cheap, and it guards the highest-consequence failure.

---

## 2. Model lifecycle

The state machine in [§4.2](spark-gpu-os.md#42-the-residency-state-machine) is well-formed on paper.
It is not safe under concurrency.

### ML-1

**Severity: Critical**

**Problem.** Two simultaneous model loads can deadlock or double-commit. The design says only that
*"a `LOADING` transition reserves its weight bytes from the GRM before it starts"* and *"if the
reservation fails, the load is queued behind an eviction."*

**Why it happens.** No atomicity, no lock ordering, no single-flight, no deadlock detector.

*Double-commit sequence:* 30 GB free. Operator A enables a 20 GB model; operator B enables another
20 GB model. Both call `reserve()`; if reservation is not a single atomic compare-and-swap against
the ledger, both observe 30 GB free and both succeed. The second load OOMs the box.

*Deadlock sequence:* Load X needs 20 GB and queues behind an eviction of model M. Load Y needs 15 GB
and queues behind an eviction of model N. M cannot evict because it has an in-flight request routed
by an alias that Y's completion would retire; N is symmetric. Both loads wait forever with no
timeout and no cycle detection.

*Duplicate-load sequence:* thirty desktops upload images simultaneously. The vision 9B is COLD.
Thirty requests each observe COLD and each trigger a load. Without single-flight, the design admits
thirty concurrent loads of the same 5.5 GB model.

**Real-world consequence.** OOM under exactly the conditions the reservation exists to prevent, or a
permanently wedged control plane requiring restart — which [§21.9 item 3](spark-gpu-os.md#219-smaller-gaps-in-severity-order)
notes costs ~30 s of dropped in-flight work.

**Suggested fix.** Serialize all load/unload through a single **Model Lifecycle Coordinator** with:
one global load mutex; atomic reserve-or-fail against the ledger; **single-flight by model digest**
so concurrent demand for the same model joins one load; a total order on eviction candidates to
prevent cycles; and a load deadline after which the reservation is released and the request fails
cleanly.

**Complexity.** Medium.

**Priority: P0.**

### ML-2

**Severity: High**

**Problem.** `DRAINING → COLD: in-flight requests complete` has no timeout.

**Why it happens.** The transition assumes in-flight requests terminate. [§21.9 item 2](spark-gpu-os.md#219-smaller-gaps-in-severity-order)
already establishes they may not — a hard client crash leaves the GPU *"generating into the void"*.

**Real-world consequence.** One orphaned sequence pins a model in DRAINING indefinitely. Its memory
is unreclaimable, its alias flip never completes, and a hot-swap hangs. The operator sees a model
stuck "draining" with no recourse but a restart.

**Suggested fix.** A drain deadline (default 120 s) after which remaining sequences are cancelled
and their clients receive an explicit `SEQUENCE_TERMINATED_DRAIN` error. Pair with the orphan reaper
§21.9 already recommends, and promote that reaper from "a fix" to a named component with an owner.

**Complexity.** Low.

**Priority: P0.**

### ML-3

**Severity: High**

**Problem.** Declared-versus-actual reconciliation happens **after** the memory is allocated.
*"`Load` reports actual bytes rather than trusting the manifest, and the GRM reconciles the two — a
plugin that under-declares by more than 5 % is quarantined."*

**Why it happens.** The check is placed at the end of a successful load, which is the one path where
it has no protective value.

**Real-world consequence.** A plugin declaring 8 GB and actually consuming 30 GB OOMs the box during
load. It is then dutifully quarantined — after taking down every active session. The control that
exists to prevent *"a single bad model OOMs the whole box"* runs strictly after the OOM.

**Suggested fix.** Monitor allocation growth **during** load against the reservation and abort at
110 % of declared. Load into a cgroup with a hard memory limit set to the reservation so the kernel
enforces the ceiling and kills only the loading container. Keep post-hoc reconciliation as a
secondary signal for quarantine decisions.

**Complexity.** Low-to-medium.

**Priority: P0.**

### ML-4

**Severity: High**

**Problem.** Direct contradiction on when CUDA graphs are captured.
[§4.2](spark-gpu-os.md#42-the-residency-state-machine): *"WARM → ACTIVE: **first request**, CUDA
graphs captured."* [§5.4](spark-gpu-os.md#54-cuda-graphs): *"Capture during warmup, **never on the
request path**."*

**Why it happens.** Two sections written against two mental models of when a model becomes active.

**Real-world consequence.** If §4.2 governs, the first user after any WARM→ACTIVE transition pays
full graph capture for a ladder of seven batch widths — plausibly several seconds of TTFT, attributed
to nothing the user did. Since ACTIVE→WARM happens on a 10-minute idle timer, this fires several
times a day per model and looks like random latency spikes.

**Suggested fix.** §5.4 is correct. Add an explicit `WARMING` state between WARM and ACTIVE in which
graphs are captured against synthetic warmup prompts and **no user traffic is routed**. Only on
completion does the alias point at the runner.

**Complexity.** Low.

**Priority: P0.**

### ML-5

**Severity: High**

**Problem.** Alias resolution is not pinned for the lifetime of a request.
[§4.4](spark-gpu-os.md#44-the-model-plugin-abi) describes an *"atomic alias flip"* and relies on
draining, but a request that resolved `shinrai-genius` → digest X and has not yet dispatched can
arrive at a runner that has already stopped.

**Why it happens.** Atomicity of the pointer flip is confused with atomicity of the
resolve-then-dispatch sequence, which is not atomic.

**Real-world consequence.** A window of 503s on every model upgrade. Small, but upgrades are exactly
when operators are watching, and it undermines the *"0 dropped requests"* claim the sequence diagram
makes explicitly.

**Suggested fix.** Resolve alias → digest **once**, at admission, and carry the digest through the
request. Refcount digests; a runner stops only when its refcount reaches zero *and* it is draining.

**Complexity.** Low.

**Priority: P1.**

### ML-6

**Severity: Medium**

**Problem.** Missing states: no `WARMING` (see [ML-4](#ml-4)); no `UNHEALTHY` distinct from `FAILED`
(a model that loaded and later fails its readiness probe has nowhere to go); no `QUIESCED` for
planned maintenance; no path out of `QUARANTINED` after an operator fixes the manifest; and
`EVICTED → COLD: pages reclaimed` inverts the natural direction — EVICTED should return to
`REGISTERED`, since a COLD model is by definition one whose manifest is validated and whose weights
are on NVMe, which is also true of EVICTED. The distinction as drawn carries no information.

**Real-world consequence.** Operators hit states with no legal transition and resort to restarts,
which cost in-flight work.

**Suggested fix.** Add `WARMING`, `UNHEALTHY`, `QUIESCED`; make `QUARANTINED → VALIDATING` legal on
operator re-validation; merge `EVICTED` into `COLD` or give it a distinguishing property.

**Complexity.** Low.

**Priority: P1.**

### ML-7

**Severity: Medium**

**Problem.** No zeroization on model unload, and no statement about what happens to KV blocks
belonging to sessions on a model being drained.

**Why it happens.** [§4.2](spark-gpu-os.md#42-the-residency-state-machine) says
`ACTIVE → WARM ... KV drained` without defining "drained" — returned to the pool, or zeroed and
returned?

**Real-world consequence.** Compounds [GM-3](#gm-3): a model unload is precisely the moment when a
large volume of KV is freed at once, so it is the highest-yield moment for a stale-data disclosure.

**Suggested fix.** Fold into the zero-on-allocate policy of GM-3, and state explicitly that model
unload releases blocks through the same path as session release.

**Complexity.** Trivial once GM-3 is settled.

**Priority: P1.**

### ML-8

**Severity: Medium**

**Problem.** Anti-thrash uses fixed timers (`idle_timeout` 10 min, `evict_timeout` 60 min, 5-minute
residency floor) and a `model_thrash_ratio` alert, but the timers are not adaptive and the alert has
no automatic response.

**Real-world consequence.** A workload whose period sits near the timer boundary — an hourly batch
job, a lunchtime lull — oscillates. The alert fires; a human must retune. Across a fleet of customer
deployments with different rhythms, this is unbounded operational toil.

**Suggested fix.** Make demotion hysteresis adapt from observed inter-arrival distribution: hold a
model resident while `P(next request < reload_cost)` exceeds a threshold. This is the same
cost-aware machinery [MR-1](#mr-1) argues for, applied to timing.

**Complexity.** Medium.

**Priority: P2.**

---

## 3. Model residency

[§3.5](spark-gpu-os.md#35-eviction-the-honest-answer) already rejects pure TTL/LRU/LFU and layers
four mechanisms. The layering is right; the **victim-selection function** is wrong.

### MR-1

**Severity: High**

**Problem.** Victim choice is *"Within the evictable set, oldest-touched first"* — pure LRU. Reload
cost never enters the decision.

**Why it happens.** LRU is the correct default for *KV blocks*, where all blocks cost the same to
recreate per byte. It is the wrong default for *models*, where recreate cost varies by two orders of
magnitude: from a 0.5 s WARM promotion to a 15 s COLD load.

**Real-world consequence.** LRU will evict a 15 GB pinned-adjacent model touched 61 minutes ago in
preference to a 1 GB model touched 59 minutes ago, then pay 15 s to reload it two minutes later. The
system optimizes the wrong quantity and the user sees it as an unexplained multi-second stall.

**Suggested fix.** Adopt a **GreedyDual-Size** eviction score, the standard result for
heterogeneous-cost caching:

```text
value(model) = P(reuse within horizon) × reload_cost_seconds / bytes
evict argmin(value)
```

`P(reuse)` starts as a decaying frequency estimate and improves as [MR-2](#mr-2) lands.
`reload_cost_seconds` is measured at load and stored — the system already has the observation.

**Complexity.** Low. This is roughly thirty lines and it is the highest value-per-line change in the
GPU document.

**Priority: P1.**

### MR-2

**Severity: Medium**

**Problem.** No predictive loading. Warm pool size is *"driven by observed p99 concurrency over a
trailing hour"* — reactive, and trailing-hour data is useless for the transition that matters.

**Why it happens.** The design treats demand as unpredictable. For this product it is unusually
predictable, and the signals are already in hand:

| Signal | Already available | Predicts |
|---|---|---|
| Wall clock + weekday | Free | The 09:00 Monday burst [§23.2](spark-gpu-os.md#232-correlated-arrival-9-am-monday) already models |
| Agent workflow DAG | [§11](spark-gpu-os.md#11-agent-runtime) — planner emits the plan | Exactly which models the next N steps need |
| Desktop user activity | Desktop knows the app was focused and a file was dropped | An OCR + embed burst, seconds ahead |
| Per-tenant historical profile | Trivially derivable | Which models this customer actually uses |

**Real-world consequence.** Cold-start latency is paid on every first-use of the day, fleet-wide,
simultaneously — the worst possible correlation. [§22.6](spark-gpu-os.md#226-warm-predictively-using-human-think-time)
already recognizes think-time prewarming for KV but does not extend it to models.

**Suggested fix.** A **Predictive Loader** consuming those four signals. The agent-DAG one is nearly
free and strictly correct: when a planner emits a plan that will call vision at step 4, start
loading vision at step 1.

**Complexity.** Low for the DAG and clock signals; medium for behavioral profiles.

**Priority: P1** for DAG-driven prefetch, **P2** for the rest.

### MR-3

**Severity: Medium**

**Problem.** Memory pressure is the *"only thing that starts eviction"*, but startup latency and SLO
attainment never feed residency.

**Real-world consequence.** A model whose SLO is being missed because it keeps demoting to WARM has
no way to escalate its own residency. The system has the telemetry and does not close the loop.

**Suggested fix.** Feed measured `p95_first_token` per model back into tier policy: a model missing
its declared `slo_p95_first_token_ms` is promoted a tier if the budget allows, and this is logged as
an automatic policy change rather than a silent one.

**Complexity.** Low.

**Priority: P2.**

### MR-4

**Severity: Low**

**Problem.** Residency policy is per-model; no model **dependency graph** exists.

**Why it happens.** A grounded turn needs {embed, rerank, 26B} co-resident; a document turn needs
{OCR, vision, embed, 26B}. Admitting a request whose *first* model is resident says nothing about
whether the rest of the chain is.

**Real-world consequence.** A request admitted on the strength of the 26B being ACTIVE stalls
mid-pipeline for 4 s while vision loads — latency attributed to the wrong stage, and admission
control that reasoned about one-seventh of the actual requirement.

**Suggested fix.** Declare workflow → model-set bundles; admit against the whole bundle; let the
Predictive Loader warm bundles rather than models.

**Complexity.** Low.

**Priority: P2.**

---

## 4. Scheduler

The two-level structure is sound and correctly argued. Three findings are structural.

### SC-1

**Severity: Critical**

**Problem.** DRF runs over **two** resources — (bandwidth, KV bytes) — and the machine has **four**
scarce resources. Prefill compute and Grace CPU are unpriced.

**Why it happens.** [§6.3](spark-gpu-os.md#63-fairness-drf-over-two-resources) identifies bandwidth
and KV as the contended pair. But [§5.3](spark-gpu-os.md#53-chunked-prefill-is-mandatory-here)
establishes prefill is compute-bound and **quadratic in context**, and
[§21.6](spark-gpu-os.md#216-the-grace-cpu-budget-has-no-headroom) shows CPU at 19 of 20 cores. A
fairness algorithm that ignores two of four dominant resources is not fair.

**Real-world consequence.** Quantified against the document's own cost model:

| Tenant | Workload | Charged by DRF | Actually consumes |
|---|---|---|---|
| X | 10 × 100k prefills per minute | ~nothing — no sustained KV, minimal per-step bandwidth | **189 s of GPU prefill per 60 s wall clock** — over 3× the machine's entire prefill capacity |
| Y | 4 × 8k grounded chats | 1.16 GB/step of KV bandwidth — a large dominant share | 211 TFLOP total, ~3 s |

Tenant X starves everyone while DRF reports it as the light user. This is not a theoretical
adversary: an analyst re-running a report over a large document set produces exactly this profile.

**Suggested fix.** Extend DRF to **(bandwidth, KV bytes, prefill FLOPs, CPU-seconds)**. Prefill
FLOPs must be priced with the quadratic term §5.3 already derives — the formula exists in the
document and simply is not wired into the fairness function.

**Complexity.** Medium.

**Priority: P0.** Without it, one user can starve a floor of analysts and the fairness dashboard
will exonerate them.

### SC-2

**Severity: High**

**Problem.** Deadlines are declared and never enforced. The class table in
[§6.3](spark-gpu-os.md#63-fairness-drf-over-two-resources) gives every class a deadline (TTFT 1.2 s,
rerank 300 ms, and so on), but the scheduling function is DRF + deficit + aging. Deadlines appear
in no decision. EDF is used only for `speech.stream`.

**Real-world consequence.** Weighted fair sharing distributes *throughput*; it does not meet
*deadlines*. Under load every class degrades proportionally, so the rerank on a user's critical path
misses 300 ms by the same ratio as a bulk embed misses its best-effort target. The SLOs are
aspirations with no mechanism.

Worse, the interactive deadline is self-contradictory: 1.2 s TTFT is declared for a class that
[§8.1](spark-gpu-os.md#81-eight-users-one-gpu-the-worst-case-traced) admits will take **50–100 s**
for a 200k cold context. The same class cannot hold both.

**Suggested fix.** Make the scheduler **deadline-aware**: within a class's fair share, order by
earliest deadline. Add an SLO attainment controller that measures per-class deadline-miss rate and
feeds it back to admission — when a class is missing its SLO, admission stops accepting *new* work
for that class rather than degrading everyone already in it. And split the interactive class by
context length so each subclass has an achievable deadline.

**Complexity.** Medium.

**Priority: P0.**

### SC-3

**Severity: High**

**Problem.** L1 grants are stale for up to 50 ms — ten decode steps — and grants are not
work-conserving.

**Why it happens.** [§6.1](spark-gpu-os.md#61-why-hierarchical-rather-than-global-or-per-model)
sets L1 at ~50 ms and L2 at ~5 ms and states *"L1 hands each runner a bandwidth budget and a
concurrency ceiling for the next window."* Nothing lets L2 use bandwidth that another runner's grant
left unused.

**Real-world consequence.** Sequences finish continuously. A runner granted 8 GB/step whose
sequences complete at step 1 leaves that bandwidth idle for 49 ms while another runner queues. On a
machine where bandwidth is *the* binding constraint, systematically wasting it in 50 ms quanta is a
material throughput loss — plausibly 10–20 % at moderate load.

**Suggested fix.** Make grants **work-conserving**: L1 issues a guaranteed floor plus an
opportunistic ceiling; L2 may consume up to the ceiling when a shared atomic counter shows the
machine below its bandwidth target. Publish unused grant as a reclaimable pool.

**Complexity.** Medium.

**Priority: P1.**

### SC-4

**Severity: High**

**Problem.** A preempted sequence is punished twice. [§6.4](spark-gpu-os.md#64-preemption) treats
preemption as *"a routine tool"* because the desktop holds the tokens, but on resume the re-prefill
re-enters the queue as new work with no priority boost and no credit for the work already lost.

**Real-world consequence.** Under sustained pressure the same unlucky sequence is repeatedly
preempted and re-queued, each time paying full re-prefill and each time landing behind newer
arrivals. This is livelock: the deficit counters track *tenants*, not *sequences*, so a tenant with
one long-running sequence accumulates deficit slowly while its sequence never completes. The user
experience is a request that never finishes while the system reports fairness.

**Suggested fix.** Track wasted work per sequence; on resume, add it to the sequence's effective
priority so a twice-preempted sequence outranks a fresh arrival. Cap preemption count per sequence
(default 2), after which it becomes non-preemptible or is failed honestly.

**Complexity.** Low.

**Priority: P0** — livelock that presents as a hang is among the worst user-visible failures.

### SC-5

**Severity: Medium**

**Problem.** Two control points set the same knob. [§5.3](spark-gpu-os.md#53-chunked-prefill-is-mandatory-here)
fixes the mix at *"2048 prefill tokens per step alongside up to 48 decode tokens"*, exposed as a
live-tunable. [§6.1](spark-gpu-os.md#61-why-hierarchical-rather-than-global-or-per-model) has L1
emit `prefill_budget` per runner per window. Which wins is unstated.

**Real-world consequence.** Classic dual-controller instability: an operator tunes the static ratio,
L1 overrides it dynamically, the tuning appears to have no effect, and the operator tunes harder.

**Suggested fix.** L1 owns it. The static value becomes a bootstrap default and a clamp range only.

**Complexity.** Trivial.

**Priority: P1.**

### SC-6

**Severity: Medium**

**Problem.** No congestion control between server and desktop fleet. Shedding returns
`retry_after`; [§21.9 item 8](spark-gpu-os.md#219-smaller-gaps-in-severity-order) adds jitter. That
is the entire mechanism.

**Why it happens.** Retry-after with jitter prevents *synchronized* retries. It does not prevent
*sustained oversubscription*, because clients have no signal telling them to slow their offered load
— only when to try again.

**Real-world consequence.** During a Monday burst, 100 desktops each retry with jitter, keeping the
queue permanently full. Goodput collapses while every client is technically well-behaved. This is
congestion collapse, and it is the failure mode that motivated TCP's congestion window.

**Suggested fix.** Server-issued **token buckets**: admission returns the client's current rate
allowance alongside every response, and the desktop scheduler ([§17 of the desktop
doc](desktop-runtime.md)) honours it as a first-class input to its own priority classes. This is
also the missing link that makes the desktop's P0–P4 classes and the server's classes one system
rather than two.

**Complexity.** Medium.

**Priority: P1.**

### SC-7

**Severity: Medium**

**Problem.** The control plane has no CPU reservation. L1 collects telemetry from all runners every
50 ms over gRPC on a box that [§21.6](spark-gpu-os.md#216-the-grace-cpu-budget-has-no-headroom)
shows at 19/20 cores committed.

**Real-world consequence.** Under exactly the load where scheduling matters most, the scheduler is
starved of CPU, its 50 ms period stretches, grants go stale, and admission decisions are made on old
state. The control plane degrades precisely when it is needed — and the symptom, per §21.6, will
present as mysterious GPU underutilization.

**Suggested fix.** Pin the control plane to a dedicated `cpuset` with reserved cores; account for
them in the §21.6 budget (which currently allocates none); alert on `cpu_runqueue_latency` for that
cpuset specifically.

**Complexity.** Low.

**Priority: P0** — cheap, and it protects everything else.

### SC-8

**Severity: Low**

**Problem.** Micro-batch windows are specified as latency (10 ms embed, 5 ms rerank) but the real
wait is window **plus** time to the next step boundary, and steps are 28–77 ms under load.

**Real-world consequence.** A rerank with a "5 ms window" actually waits up to 82 ms. The 300 ms
rerank deadline is still met, so the impact is modest — but the latency budget in
[§22](spark-gpu-os.md#22-latency-engineering) understates these stages, and budgets that
understate get optimized in the wrong place.

**Suggested fix.** Express micro-batch windows in the latency budget as `window + E[step_boundary]`
and measure both.

**Complexity.** Trivial.

**Priority: P2.**

---

## 5. KV cache

The KV design is the strongest part of the GPU document — the iSWA two-term model is correctly
derived and honestly corrected. Two findings are nonetheless severe, and the first is a correctness
bug.

### KV-1

**Severity: Critical**

**Problem.** Prefix hashes do not include the model weights digest. The desktop salts by workspace
([desktop §11.4](desktop-runtime.md)); the GPU OS salts by tenant
([§21.3](spark-gpu-os.md#213-the-re-prefill-tax-and-the-missing-delta-resume-protocol)). Neither
binds the identity of the model that produced the KV.

**Why it happens.** The delta-resume protocol was designed to answer *"is this the same
conversation prefix?"* and correctly answers it. But KV tensors are only valid for the exact weights
that produced them. A hot-swap ([§4.4](spark-gpu-os.md#44-the-model-plugin-abi)) or an A/B alias
split changes the weights while the block table still matches on token content.

**Real-world consequence.** After a model upgrade, a returning user's warm KV is reused across a
weights boundary. The model generates from key/value tensors computed by a *different model*. This
does not crash and does not error — it produces subtly wrong output, in a system whose entire value
proposition is trustworthy grounded answers, at the exact moment (post-upgrade) when nobody would
attribute a quality change to caching. It is the single most dangerous defect in either document.

**Suggested fix.** The cache key must be
`H(salt ‖ model_digest ‖ tokenizer_hash ‖ prompt_template_hash ‖ block_tokens)`. A model swap must
invalidate all warm KV for that alias, and the invalidation must be **explicit and immediate**, not
left to TTL. Add a conformance test: swap a model mid-session and assert zero prefix hits carry
across.

**Complexity.** Low — it is one hash input.

**Priority: P0.**

### KV-2

**Severity: Critical**

**Problem.** The first rung of the degradation ladder is the most expensive operation in the system.
[§7.2](spark-gpu-os.md#72-admission-control) offers, in priority order: *"route to the 4B instead of
the 26B · compress context via the Distiller · reduce `max_tokens` · lower KV quantization · queue
with an honest ETA."*

**Why it happens.** Rerouting an *existing* session to a different model discards its KV entirely —
KV is model-specific — and requires a full re-prefill on the target. The ladder was ordered by
perceived quality impact, not by cost.

**Real-world consequence.** Measured against the document's own prefill model:

| Session context | KV discarded | Re-prefill on the 4B | Effect |
|---:|---:|---:|---|
| 32k | 0.81 GB | ~3.7 s of GPU | Marginal |
| 100k | 2.29 GB | **~18.9 s of GPU** | Adds load during overload |
| 200k | 4.47 GB | **~59.6 s of GPU** | Catastrophic |

The system's response to memory pressure is to consume a minute of the scarcest resource to produce
a worse answer. Under sustained pressure this is a positive feedback loop: degradation increases
load, which triggers more degradation. [§21.4](spark-gpu-os.md#214-degradation-must-be-capability-aware-or-it-will-silently-damage-quality)
already argues against small-model routing on *quality* grounds; it is also wrong on *cost* grounds,
which is the stronger argument because it applies even to English.

**Suggested fix.** Reorder the ladder by cost-to-apply, cheapest first:

1. Lower KV quantization on new blocks — free, immediate, ~24 % memory recovered.
2. Reduce `max_tokens` — free.
3. Queue with an honest ETA — free.
4. Context distillation — costs a small model call, but *reduces* subsequent prefill.
5. Route to a smaller model — **only for new sessions**, never mid-conversation, and never for
   JA-tagged or correctness-critical work per §21.4.

**Complexity.** Trivial — it is a reordering plus one guard.

**Priority: P0.**

### KV-3

**Severity: High**

**Problem.** Copy-on-write block sharing across sequences is the isolation-critical mechanism and
has no verification.
[§3.2](spark-gpu-os.md#32-pagedattention-block-tables-and-the-allocator) describes
*"sequences with identical prefixes share physical blocks with a refcount"*, and
[§3.2](spark-gpu-os.md#32-pagedattention-block-tables-and-the-allocator) notes deduplicating persona
across 100 sessions saves ~20 GB.

**Why it happens.** Refcounting is easy to describe and easy to get wrong: a premature decrement
frees a block another sequence is reading; a missed copy-on-write lets one tenant's write land in
another's context.

**Real-world consequence.** Cross-tenant content disclosure with no error, no log line, and no
crash. Note also that [§3.2](spark-gpu-os.md#32-pagedattention-block-tables-and-the-allocator)'s
example shares *persona and tool schemas*, but [desktop §10.2](desktop-runtime.md) puts
**project instructions** in the stable prefix — which are user content. If the sharing rule is
"share the stable prefix" rather than "share only globally registered system prompts", the design
shares user data across tenants.

**Suggested fix.** Restrict sharing to a **registry of globally known prefixes** (system prompt,
tool schemas) identified by content hash and explicitly marked shareable — never to
whatever happens to be identical. Enforce it structurally: shareable blocks come from a separate
arena that user content cannot enter. Add a CI fuzzer that randomly forks, diverges and frees
shared prefixes under concurrency and asserts isolation.

**Complexity.** Medium.

**Priority: P0.**

### KV-4

**Severity: High**

**Problem.** KV ownership is split across three named owners.
[§3.3](spark-gpu-os.md#33-the-memory-layout) assigns the pool to "KV Manager";
[§3.4](spark-gpu-os.md#34-the-gpu-resource-manager) says the GRM owns every byte;
[§14.2](spark-gpu-os.md#142-memory-ownership) lists warm KV under "KV Manager" and the pool under
the same. Meanwhile physical allocation happens in the runner ([GM-1](#gm-1)).

**Real-world consequence.** Ambiguous ownership means ambiguous responsibility for reclaim after a
runner crash. If the pool lives inside the runner process, blocks die with it (acceptable). If it is
broker-owned, a crashed runner's blocks leak until something notices, and a *zombie* runner that
resumes after being declared dead can write into blocks that have been reallocated to another
tenant.

**Suggested fix.** One owner, stated once. Add **generation/epoch fencing**: every block handle
carries an epoch; a runner declared dead has its epoch retired; writes with a stale epoch are
rejected. This is the standard fix for zombie writers in distributed storage and it applies exactly.

**Complexity.** Medium.

**Priority: P0.**

### KV-5

**Severity: High**

**Problem.** Warm KV is described as privacy-safe: *"warm KV is still RAM, still TTL-bound, still
zeroized, still never written to disk"* ([§3.1](spark-gpu-os.md#31-what-kv-cache-is-and-where-it-lives-on-gb10)).

**Why it happens.** The statement is true and also incomplete in a way that matters commercially.
Warm KV means **the full plaintext-derived tensor state of a user's 200k-token conversation is
retained in server RAM for 15 minutes after they stop typing**. That is a defensible engineering
choice with a large latency payoff. It is not "stateless", and a customer's security reviewer will
read `spark-stateless-compute.md`'s claim that the server stores *"not caches"* and conclude they
were misled.

**Real-world consequence.** A failed security review late in an enterprise sales cycle, on a
technicality that could have been disclosed cheaply up front.

**Suggested fix.** Rename the guarantee to what it is — **"no persistent user state; bounded
in-memory retention with a published TTL"** — and publish the retention table (warm KV 15 min,
prefix cache TTL, in-flight request lifetime) as a customer-facing artifact. Make the TTL
configurable per deployment so a customer can trade latency for retention. Then add a memory-dump
threat: warm KV means a core dump or a swap-on (risk 12) exposes conversations, so disable core
dumps on runners too, which the design does not currently say.

**Complexity.** Low — mostly honesty and one config knob.

**Priority: P0** for the disclosure, P1 for the knob.

### KV-6

**Severity: Medium**

**Problem.** No KV migration path of any kind — between runners, between models, or between
quantization levels.

**Why it happens.** The design assumes discard-and-recompute is always acceptable because the
desktop holds tokens. That is true for correctness and false for cost, as [KV-2](#kv-2) quantifies.

**Real-world consequence.** Every event that would benefit from migration instead pays full
re-prefill: model upgrade, runner restart, degradation, rebalancing. "Lower KV quantization" is
listed as a degradation option, but requantizing existing blocks is itself a migration the design
does not describe — so in practice the option applies only to newly allocated blocks, which the
document does not say.

**Suggested fix.** Explicitly scope it: state that KV is non-migratable, that quantization changes
apply to new blocks only, and price every event that discards KV in the admission model. If
migration is later wanted, q8→q4 requantization in place is the one case that is cheap enough to be
worth building.

**Complexity.** Low (documenting the constraint).

**Priority: P1.**

### KV-7

**Severity: Medium**

**Problem.** Can KV become the bottleneck? **Yes, in a way the capacity planning does not surface.**
The constant term `C = 115.9 MB` per sequence imposes a hard ceiling of **475 concurrent sequences**
regardless of how short they are. Cross-referenced against the per-tenant quota of 4 concurrent
sequences, 100 tenants can claim 400 sequences consuming **46.4 GB — 84 % of the pool — holding
essentially zero tokens.**

**Why it happens.** [§3.1's warning](spark-gpu-os.md#31-what-kv-cache-is-and-where-it-lives-on-gb10)
correctly identifies this (*"a thousand idle 500-token sessions are not free"*) and correctly
recommends evicting on sequence count. But the **quota table** in
[§7.2](spark-gpu-os.md#72-admission-control) was not revised to match: it caps per-tenant *KV bytes*
at 12 GB and *sequences* at 4, with no global sequence budget.

**Real-world consequence.** A hundred users each with four browser tabs open exhausts the pool
before anyone has a long conversation. Admission sheds — but DRF penalizes the long-context user
(large dominant KV share) over the many-short-session user, so the system sheds the wrong tenant.

**Suggested fix.** Add a **global concurrent-sequence budget** derived from `pool × utilization / C`
and make DRF's KV dimension charge `max(bytes, C)` so a session's floor cost is visible to the
fairness function.

**Complexity.** Low.

**Priority: P0.**

---

## 6. GPU Resource Manager and the Memory Broker question

### RM-1

**Severity: Critical**

**You asked directly whether a dedicated GPU Memory Broker should exist. Yes — and it is the
resolution to [GM-1](#gm-1), not an optional refinement.**

**The argument.** The GRM as designed conflates two responsibilities that have different
requirements:

| Responsibility | Needs | Correct home |
|---|---|---|
| **Policy** — should this be admitted? is this tenant within quota? what should be evicted? | Global view, ~50 ms latency tolerance, complex logic, restartable | GRM (control plane) |
| **Mechanism** — hand out physical memory, enforce the ceiling, reclaim on death | Sub-millisecond, in the allocation path, cannot be bypassed, must survive client crashes | **Memory Broker** (data plane) |

Putting mechanism in the control plane is what makes the GRM advisory. The broker owns physical
memory via the CUDA VMM API — `cuMemCreate` to reserve physical pages, `cuMemMap` into a runner's
address space, `cuMemSetAccess` to grant it — and hands runners **handles, not permission**. A
runner cannot exceed its allocation because it was never given the memory.

This buys four things the current design cannot have at any price:

1. **The safety margin becomes real.** Unallocatable because it is unmapped, not because everyone
   agreed not to touch it.
2. **The elastic pool becomes real across processes.** Today, freeing 10 GB in runner A cannot give
   it to runner B, because the framework allocator retains it ([GM-2](#gm-2)). A broker reclaims and
   reissues.
3. **Reclaim on runner death is deterministic.** The broker holds the physical pages; a dead
   runner's mappings are torn down and pages returned, with epoch fencing against zombies
   ([KV-4](#kv-4)).
4. **The ledger stops being a model and becomes the truth**, which collapses an entire class of
   drift bugs and makes [GM-11](#gm-11)'s ledger-versus-reality metric unnecessary.

**Cost, stated honestly.** VMM integration must be done per runner framework. vLLM's allocator is
pluggable; llama.cpp's is not, and would need patching — which interacts with the unresolved
engine choice in [P0 spike Q1](spark-p0-spike.md). This is real work, and it is why option 1 in
[GM-1](#gm-1) (single-process engine) is a legitimate alternative that gets most of the benefit for
much less effort.

**Suggested fix.** Decide between single-process and broker **before implementation starts**, and
make the P0 spike measure the broker's feasibility on the chosen engine. Do not start with advisory
and plan to harden later — the guarantees the product sells are downstream of this choice, and
retrofitting an allocator under a running system is among the most expensive refactors available.

**Complexity.** High.

**Priority: P0.**

### RM-2

**Severity: Medium**

**Problem.** Even with a broker, the GRM has no **reservation lifecycle**: no lease, no expiry, no
reconciliation sweep. A reservation taken by a load that then fails ([ML-1](#ml-1)) or a client that
vanishes ([§21.9 item 2](spark-gpu-os.md#219-smaller-gaps-in-severity-order)) is held forever.

**Real-world consequence.** Slow capacity erosion. The box reports 80 % utilization with 30 %
genuinely idle, and only a restart recovers it.

**Suggested fix.** All reservations are **leases** with expiry and renewal. A periodic reconciler
compares the ledger against broker-reported physical state and reclaims orphans, logging every
discrepancy — discrepancies are bugs, and they should be loud.

**Complexity.** Low.

**Priority: P1.**

---

## 7. Multi-user

### MT-1

**Severity: High**

**Problem.** Per-tenant quotas do not compose into a global budget. Quotas are 4 sequences / 12 GB
KV / 120 rpm per tenant. Nothing limits `Σ tenants`.

**Real-world consequence.** As [KV-7](#kv-7) quantifies, 100 tenants within quota can exceed the
pool. Every individual is compliant; the aggregate is impossible. Admission then sheds
opportunistically, so *which* tenant gets refused is determined by arrival order rather than policy
— the least defensible form of unfairness for an enterprise customer to discover.

**Suggested fix.** Admission-time global budget check preceding the per-tenant check, plus a stated
**oversubscription ratio** (`Σ quotas ÷ capacity`) that operators can tune with an understood
meaning.

**Complexity.** Low.

**Priority: P0.**

### MT-2

**Severity: High**

**Problem.** No isolation between **devices of one user**, and no isolation between **workflows of
one agent run**. [§21.9 item 9](spark-gpu-os.md#219-smaller-gaps-in-severity-order) notes the
device case; [§23.8](spark-gpu-os.md#238-agentic-workflows-defeat-per-request-fairness) notes the
workflow case. Both remain open and they compound: a user on three machines running agent workflows
gets 3 × N × the fair share while every individual request is compliant.

**Real-world consequence.** One power user degrades an entire floor, and per-request fairness
metrics show nothing wrong.

**Suggested fix.** Hierarchical quota: user → device → workflow → request, with each level's budget
apportioned from its parent. This is the standard cgroup hierarchy model and it is the right shape
here.

**Complexity.** Medium.

**Priority: P1.**

### MT-3

**Severity: High**

**Problem.** Mixed-workload failure: bulk embedding *"never sheds — it backpressures"*
([§7.1](spark-gpu-os.md#71-queue-topology)), justified because dropping reindex work corrupts the
desktop's index view.

**Why it happens.** The justification is sound for correctness and creates an unbounded liability
for capacity. [§21.7](spark-gpu-os.md#217-cold-start-onboarding-is-a-multi-day-event-nobody-planned-for)
computes that 100 users onboarding 10 GB each is ~92 GPU-hours. That work is un-sheddable by policy.

**Real-world consequence.** During onboarding the machine carries a permanent, non-sheddable
backlog. Interactive work still wins on weight (1 vs 10), but bulk embedding holds memory, occupies
batch slots, and keeps the machine at high utilization for days — turning every interactive latency
into a p99 outlier.

**Suggested fix.** Distinguish *shedding* from *deferring*. Bulk embed should never be **dropped**
but must be **pausable**: an onboarding campaign is an admitted, scheduled, resumable job with a
declared deadline (e.g. "complete within 14 days"), not an unbounded queue. Give it an explicit
campaign object with progress, pause/resume, and an operator-visible ETA.

**Complexity.** Medium.

**Priority: P1.**

### MT-4

**Severity: Medium**

**Problem.** No QoS classes exposed to customers. Internally there are weights; externally every
tenant is equal.

**Real-world consequence.** An enterprise buyer will ask for guaranteed capacity for a critical team
and there is no mechanism, so the answer becomes a second Spark — a hardware answer to a scheduling
question.

**Suggested fix.** Expose two or three tiers (guaranteed / burstable / best-effort) mapping to DRF
weights and admission floors. The scheduler already supports this; only the product surface is
missing.

**Complexity.** Low.

**Priority: P2.**

### MT-5

**Severity: Medium**

**Problem.** Starvation freedom is claimed via deficit round-robin — *"a tenant's deficit grows
monotonically until served, which bounds worst-case wait"*. The bound holds for **tenants**, not for
**sequences** ([SC-4](#sc-4)) and not for **classes** whose deadline is never enforced
([SC-2](#sc-2)).

**Real-world consequence.** The guarantee as stated is narrower than a reader will assume.

**Suggested fix.** State the guarantee precisely, and extend deficit accounting to sequences.

**Complexity.** Low.

**Priority: P1.**

### MT-6

**Severity: Low**

**Problem.** Tenant identity is contested across documents:
[`spark-stateless-compute.md`](spark-stateless-compute.md) argues the server *"does not need tenant
identity at all"*, while the GPU OS runs per-tenant DRF, per-tenant quotas and tenant-salted prefix
caches.

**Real-world consequence.** Implementers will build one of the two and discover the other was
assumed.

**Suggested fix.** Settle on **device identity** (from the mTLS client certificate) as the
scheduling principal, with an optional user identity for cross-device quota
([§21.9 item 9](spark-gpu-os.md#219-smaller-gaps-in-severity-order)). Purge "tenant" from the
stateless document or define it as device.

**Complexity.** Trivial.

**Priority: P1.**

---

## 8. Plugin runtime

### PL-1

**Severity: High**

**Problem.** Model plugins have load-time validation and **no runtime enforcement**. Signature,
manifest, arch and ABI are checked at load; after that a runner is trusted indefinitely.

**Real-world consequence.** A runner that leaks, over-allocates, ignores cancellation or spins on
CPU has no containment. [§4.4](spark-gpu-os.md#44-the-model-plugin-abi) states that a runner
ignoring cancellation *"cannot be scheduled fairly, so the conformance suite tests exactly this"* —
but a conformance suite tests the plugin you submitted, not the one you shipped.

**Suggested fix.** Per-runner cgroup limits (memory, CPU, pids); a watchdog that kills a runner
exceeding its declared bytes by >10 %; cancellation-latency measured continuously in production and
fed to a per-plugin health score that can demote a plugin from its alias automatically.

**Complexity.** Low-to-medium.

**Priority: P0.**

### PL-2

**Severity: High**

**Problem.** Runner crash recovery is under-specified in the one dimension that matters. The
rehearsal in [§15](spark-gpu-os.md#15-risks-bottlenecks-and-failure-modes) says *"the desktop holds
every turn; on reconnect the client replays history and re-prefills. The user sees a pause, not a
loss."*

**Why it happens.** The analysis is per-user and the failure is per-machine.

**Real-world consequence.** Quantified: when a runner holding 30 sessions dies, all 30 desktops
reconnect and re-prefill simultaneously.

| Population | Serialized re-prefill | Time until the last user sees a token |
|---|---:|---:|
| 30 × 8k | 21 s | ~0.4 min |
| 30 × 32k | 110 s | **~1.8 min** |
| 8 × 100k | 151 s | **~2.5 min** |

The recovery is a worse outage than the crash, and it is self-inflicted by uncoordinated retry. It
also arrives as a correlated burst into a system whose admission control will shed most of it,
producing a retry storm on top ([SC-6](#sc-6)).

**Suggested fix.** **Staggered readmission**: the server assigns each reconnecting client a
reconnect slot with jittered backoff proportional to its context length, and returns queue position
so the UI can show honest progress. Prioritize short contexts first — it maximizes the number of
users served per second and is the same "let short turns overtake" principle
[§23.2](spark-gpu-os.md#232-correlated-arrival-9-am-monday) already applies to Monday mornings.

**Complexity.** Low.

**Priority: P0.**

### PL-3

**Severity: High**

**Problem.** CPU-bound MCP tool plugins (CadQuery, OpenSCAD) have a concurrency cap and no sandbox.
[§21.6](spark-gpu-os.md#216-the-grace-cpu-budget-has-no-headroom) allocates them 2 cores;
[§17.3](spark-gpu-os.md#173-sandboxing-and-secrets) discusses sandboxing generally.

**Why it happens.** They are treated as a CPU-budget problem rather than a security boundary.

**Real-world consequence.** These are geometry kernels — large C++ codebases with a long history of
memory-safety issues — parsing untrusted CAD input on the machine that holds every user's KV. A
malformed STEP file is a plausible RCE vector, and the blast radius is the whole box.

**Suggested fix.** Run CPU tool plugins in a hardened sandbox (gVisor or a microVM), read-only
rootfs, no network, strict wall-clock and memory limits, output size caps. Treat CAD input as
hostile by default.

**Complexity.** Medium.

**Priority: P0.**

### PL-4

**Severity: Medium**

**Problem.** No GPU isolation between plugins. All runners share one GPU with no MPS partitioning,
no time-slice enforcement and no per-plugin GPU accounting. GB10 has no MIG.

**Real-world consequence.** A plugin issuing pathological kernels — a long-running kernel without
preemption points — stalls the GPU for every model. There is no mechanism to detect or bound this,
and it will present as a whole-machine hang.

**Suggested fix.** Per-plugin CUDA streams with priorities; a kernel-duration watchdog; require
plugins to declare a maximum kernel duration and validate it in conformance. Full isolation is not
achievable on this hardware — say so explicitly rather than leaving it implied.

**Complexity.** Medium; partial mitigation only.

**Priority: P1.**

### PL-5

**Severity: Medium**

**Problem.** Plugin resource consumption is not billed to any tenant. A tool call's CPU and GPU time
is unattributed, so it escapes DRF entirely.

**Real-world consequence.** An agent workflow that calls CAD render forty times consumes real
capacity that the fairness system never sees — compounding [MT-2](#mt-2).

**Suggested fix.** Every tool invocation carries the originating workflow and device ID; charge its
CPU-seconds to that principal's DRF account. This requires the CPU dimension from
[SC-1](#sc-1).

**Complexity.** Low, once SC-1 lands.

**Priority: P1.**

### PL-6

**Severity: Low**

**Problem.** No plugin version pinning per tenant, and no staged rollout beyond the 10 % A/B
mentioned for aliases. A bad plugin reaches everyone at once or is A/B'd without a defined
statistical stopping rule.

**Suggested fix.** Canary cohorts by device ID hash; automatic rollback on eval-metric regression
against the recorded baselines the document already names (Recall@5 90.3 %, citation accuracy
91.5 %).

**Complexity.** Low.

**Priority: P2.**

---

## 9. Desktop runtime memory management

**Direct answer: desktop memory management is substantially *weaker* than server memory
management, and the gap is larger than the documents suggest.**

The server has an admission controller, a watermark ladder, preemption, a bandwidth ledger and a
reserved safety margin. Its worst outcome is a shed request. The desktop has heap flags that do not
bound RSS, unbounded memory mappings, no admission control on ingestion, no preemption, and its
"eviction" is a 60-minute idle timer. Its worst outcome is an OS OOM kill of the whole application.

| Dimension | Server | Desktop | Verdict |
|---|---|---|---|
| Central ownership | GRM ledger (advisory — [GM-1](#gm-1)) | None; V8, SQLite, Rust and mmap allocate independently | **Desktop weaker** |
| Enforcement | Watermarks + admission | `--max-old-space-size`, which bounds V8 old space only | **Desktop much weaker** |
| Mapped memory | Page cache under kernel control, budgeted | Unbounded; 576 MB at 500k chunks, excluded from budget | **Desktop weaker** |
| Eviction | Four-mechanism ladder | LRU workspace suspend after 60 min | **Desktop weaker** |
| Backpressure | Admission returns QUEUE/DEGRADE/SHED | None; ingestion accepts whatever the user drops | **Desktop absent** |
| Failure mode | Shed one request | OOM kill of the app | **Desktop worse** |
| Recovery | Client re-prefills | Crash recovery under 800 ms (unvalidated at 500k) | Comparable |

### DT-1

**Severity: High**

**Problem.** [Desktop §1.5 and §25](desktop-runtime.md) state RSS targets (≤ 260 MB idle, ≤ 420 MB
one workspace, 1.6 GB hard ceiling) and enforce them with V8 heap flags.

**Why it happens.** `--max-old-space-size` caps V8 old space. It does not cap ArrayBuffers, native
Rust allocations, SQLite page cache (20 MB per connection) or `mmap_size` (256 MB per catalog
connection), Chromium's compositor and image-decode memory, or GPU memory in the renderer. In
Electron, renderer RSS routinely exceeds V8 heap by hundreds of megabytes.

**Real-world consequence.** The CI gate asserts heap caps and passes; the fleet exceeds the RSS
targets. On the stated 8 GB minimum machine, with the app plus Chrome plus Office, this is an OOM
kill during ingestion — the longest and least interruptible operation.

**Suggested fix.** Measure and gate on **RSS**, not heap. Add native-allocation accounting for the
Rust addon. Budget SQLite `mmap_size` and page cache explicitly per open workspace. Raise the
minimum spec to 16 GB or reduce the default `mmap_size` substantially.

**Complexity.** Medium.

**Priority: P0.**

### DT-2

**Severity: Critical**

**Problem.** No concurrency protocol between mmap'd vector readers and the compaction writer.
[Desktop §8.3](desktop-runtime.md) says compaction *"rewrites the matrix and remaps rowids in one
transaction with the index"* and runs *"in the background"*.

**Why it happens.** SQLite's transaction covers the database; it does not cover the separate
`vectors.i8` file that queries have mapped.

**Real-world consequence.** A query holding a mapping while compaction truncates or rewrites the
file takes **SIGBUS** on Linux and macOS, or a structured exception on Windows. This is a hard crash
of the index worker, and with 20 % tombstone triggering and weekly compaction on enterprise corpora
it will happen in the field. If the crash lands mid-rewrite, recovery finds a truncated matrix.

**Suggested fix.** Never mutate a mapped file. Compaction writes `vectors.i8.new`, fsyncs, updates a
generation counter in `manifest.json`, atomically renames, and readers re-map on generation change.
Old mappings stay valid until their holders release them — this is copy-on-write at file
granularity and it is the standard solution.

**Complexity.** Low.

**Priority: P0.**

### DT-3

**Severity: High**

**Problem.** The document's central invariant — *"exactly one process holds a write handle per
store"* — is violated by its own component table: the index worker writes `index.db` and the vector
files, `cache.db` is owned by *"Core + index worker"*, and the blob manager is *"Core + ingest
workers"*.

**Real-world consequence.** `SQLITE_BUSY` under concurrent writes, lost LRU accounting in the cache,
and the reintroduction of exactly the multi-writer class the law exists to prevent. The recovery
path is worse: recovery runs in Core and deletes orphaned chunks from `index.db`, which means the
one moment the system is repairing itself is also the moment two processes touch the same store.

**Suggested fix.** Restate the law per **store**, not per process: `catalog.db` → Core only;
`index.db` + vectors → index worker only; `cache.db` → one owner (index worker); blobs → ingest
worker writes, Core reads. Recovery must **RPC the owner**, never open the store directly.

**Complexity.** Low.

**Priority: P0.**

### DT-4

**Severity: High**

**Problem.** Missing cache-invalidation edges. `index_epoch` bump rules are undefined; extraction
receipts and vision descriptions are *"never"* invalidated; prefix-hash invalidation omits
conversation compaction, project-instruction changes and tool-schema changes.

**Real-world consequence.** Three distinct wrong-answer paths. **(a)** Metadata-only edits in
`catalog.db` leave the retrieval cache serving results ranked against a stale corpus view.
**(b)** An app update that improves OCR or changes chunk boundaries does not invalidate receipts
keyed on content hash alone, so re-ingest is skipped and citations point at wrong spans.
**(c)** A project-instruction change alters the stable prefix without invalidating the prefix-hash
chain, so delta-resume matches a prefix the server computed under different instructions.

**Suggested fix.** Enumerate the invalidation graph explicitly and test it. Key extraction receipts
on `content_hash ‖ extractor_version ‖ chunker_version`. Include project instructions and tool
schemas in the prefix hash — which is the same fix as [KV-1](#kv-1) and should be done once.

**Complexity.** Low-to-medium.

**Priority: P0.**

### DT-5

**Severity: High**

**Problem.** `index.db` — the full plaintext of every chunk of every document — is **unencrypted**.
Only `catalog.db` uses SQLCipher.

**Real-world consequence.** The corpus is readable by any process running as the user, by any MDM
backup of `%LOCALAPPDATA%`, and by anyone with the disk if full-disk encryption is off or the
machine is suspended. For a product whose thesis is "your documents never leave your device", the
on-device copy being plaintext is the weakest link, and it is the one an enterprise security
questionnaire asks about directly.

**Suggested fix.** SQLCipher `index.db` too, or accept the performance cost knowingly and document
it. Vectors are less sensitive but are still invertible to approximate content — encrypt or
explicitly justify. Measure the cost during the platform spike; FTS5 over an encrypted database is
the risky part.

**Complexity.** Medium (the interaction of SQLCipher, WAL and mmap is already flagged as a spike
item).

**Priority: P0.**

### DT-6

**Severity: High**

**Problem.** Stale-write race between the watcher, ingest and index workers. A file edited twice
inside the debounce window produces the same idempotency key (`path + mtime + size`), so the second
ingest is dropped as a duplicate. Separately, an in-flight embed for an old extraction can complete
*after* a new extraction has replaced the chunks, with no document-level generation counter and no
cancel-in-flight.

**Real-world consequence.** Silent index corruption: vectors attached to the wrong chunks, citations
pointing at text that is no longer there. Nothing errors, and the user has no way to detect it short
of noticing a wrong answer.

**Suggested fix.** Include a content hash in the idempotency key. Add a monotonic `doc_generation`;
every write carries the generation it was computed under and is rejected if stale. Cancel in-flight
work on re-ingest.

**Complexity.** Low.

**Priority: P0.**

### DT-7

**Severity: High**

**Problem.** Job leases have no fencing token. A worker whose lease expires (slow GPU call, machine
sleep) is not stopped; the job is requeued and a second worker runs it while the first is still
running and will still write.

**Real-world consequence.** Duplicate vectors, duplicate server extraction cost, and — where the job
is a workflow step with side effects — duplicate outbound actions. The document claims exactly-once
semantics in several places that this defeats.

**Suggested fix.** Monotonic fencing token per lease; every write carries it; the store rejects
writes with a stale token. This is the standard lease-fencing pattern and it is the only correct
solution.

**Complexity.** Low.

**Priority: P0.**

### DT-8

**Severity: Medium**

**Problem.** Scale arithmetic omits the dominant term. At 500k chunks the document budgets 576 MB of
mapped vectors, but does not account for `index.db` itself: roughly 750 MB of chunk text plus
375–750 MB of FTS5 index for CJK — **1.1–1.5 GB**, two to three times the vector budget it does
count. The float32 tier at 500k is a further ~2 GB on disk.

**Real-world consequence.** Disk footprint is understated by several gigabytes; the claimed 80 ms
open and 220 ms warm-open figures were derived at 50k and are not credible at 500k; and the stated
10 GB free-disk minimum is inadequate for the stated 500k target.

**Suggested fix.** Recompute the footprint table at 500k including `index.db` and FTS5; measure open
and recovery time at 500k rather than extrapolating; raise the disk minimum; state whether the
target hardware requires an SSD (the retrieval latency claims assume ~8 GB/s and collapse by 10–50×
on a hard disk).

**Complexity.** Low (arithmetic and measurement).

**Priority: P1.**

---

## 10. Architecture consistency

Contradictions found across the five documents. The first four are the ones that change
implementation decisions.

### CX-1 — "Stateless" is the wrong word, and it is load-bearing

**Severity: Critical · Priority: P0**

`spark-stateless-compute.md` asserts the server stores *"not documents, not chats, not embeddings,
not metadata, **not caches**."* The GPU OS abstract claims *"no user byte ever survives a request."*
Both are contradicted throughout the same corpus: warm KV retained 15 minutes past a user's last
token; a cross-session prefix cache; session handles with TTL; a warm pool; extraction receipts.

The engineering is defensible. The **claim** is not, and it will be read by a security reviewer as a
misrepresentation. Fix the vocabulary once, everywhere: **"no persistent user state; bounded,
published, configurable in-memory retention."** Then publish the retention table. See
[KV-5](#kv-5).

### CX-2 — One elastic pool versus one container per runner

!!! success "Resolved in practice (E-10, 2026-08-02)"
    Feasibility **B1** single-engine topology as implemented in Phase 2 makes *"both cannot be
    true"* moot for the LLM plane: one resident LLM engine owns the KV slots. Non-LLM kinds remain
    process-scoped residents.

**Severity: Critical · Priority: P0**

[§3.3](spark-gpu-os.md#33-the-memory-layout) promises a KV pool that *"absorbs all freed space"*
across models. [§2.2](spark-gpu-os.md#22-container-topology) puts each runner in its own container.
[§3.1's own warning](spark-gpu-os.md#31-what-kv-cache-is-and-where-it-lives-on-gb10) concedes that
running multiple vLLM engines *"is static partitioning, exactly what we just argued against."*
[§21.5](spark-gpu-os.md#215-the-kv-pool-is-heterogeneous-which-the-allocator-design-glosses-over)
adds that blocks are not even the same size across models. The 2026-07-25 review already flags this
as an open P0 (*"both cannot be true"*) and it remains open. It cannot survive into implementation:
it determines the process model, the allocator, and whether [RM-1](#rm-1) is needed.

### CX-3 — Interactive SLO versus long-context reality

!!! success "Ruled (OAD-4, 2026-08-02)"
    **Accept the board's own remedy:** split the class by context length and give each an achievable
    deadline. Phase-2-frozen `WorkloadClass` is **not** amended in Phase 3; S3-M3 parameters stay as
    shipped. Implementing the split is a follow-on (desktop / scheduler), not a Phase 3 leftover.
    See [OAD closure](../implementation/spark-phase3-oad-closure-2026-08-02.md).

**Severity: High · Priority: P0**

Interactive chat carries a 1.2 s TTFT deadline. The same document's worst-case trace gives a 200k
cold context 50–100 s. One class, two irreconcilable numbers. Split the class by context length and
give each an achievable deadline; then [SC-2](#sc-2)'s enforcement has something meaningful to
enforce.

### CX-4 — Graph capture timing

**Severity: High · Priority: P0**

Covered as [ML-4](#ml-4). §4.2 captures on first request; §5.4 forbids it. Resolve to §5.4.

### CX-5 — GRM owns every byte versus per-process allocators

**Severity: Critical · Priority: P0**

Covered as [GM-1](#gm-1).

### CX-6 — Activation budget: scalar versus function

**Severity: High · Priority: P0**

Covered as [GM-5](#gm-5).

### CX-7 — "Never evict an actively-decoding sequence" versus the 93 % watermark

**Severity: Medium · Priority: P1**

[§3.5](spark-gpu-os.md#35-eviction-the-honest-answer) states the rule absolutely; §6.4 permits
preemption of a mid-answer sequence at ≥ 93 %. The intent is reconcilable but the absolute phrasing
will be implemented literally by someone.

### CX-8 — Fragmentation rated Low while §21.5 describes its cause

**Severity: Medium · Priority: P1**

Covered as [GM-7](#gm-7). Re-rate the risk and propagate §21.5's recommendation into §3.3.

### CX-9 — Degradation to the 4B: forbidden, recommended, and expensive

**Severity: High · Priority: P0**

§7.2 makes 4B routing the *first* degradation. §21.4 forbids it for JA and correctness-critical
work. [KV-2](#kv-2) shows it costs up to 59.6 s of prefill. Three positions, one ladder. Reorder per
KV-2.

### CX-10 — Chunking has three owners

**Severity: Medium · Priority: P1**

`desktop-runtime.md` puts chunking on Spark inside `/extract`; `spark-stateless-compute.md` marks
the existing `chunker.py` as *"replace"* superseded by a semantic chunking service; the GPU OS
describes deterministic chunking on the desktop after OCR returns. Chunk boundaries determine
citation spans, so three authorities means three citation behaviours. Pick one.

### CX-11 — Context compression: lossy on the server, reversible on the desktop

**Severity: Medium · Priority: P1**

`spark-stateless-compute.md` classifies Hermes's context compressor as SERVER STATELESS;
`desktop-runtime.md` argues server-side compression is lossy and irreversible while desktop-side
compression is a reversible view, and makes that a design principle. Both cannot be the policy.

### CX-12 — Offline capability table contradicts the rerank cache

**Severity: Low · Priority: P2**

The desktop offline table says rerank is unavailable offline; the cache table says rerank results
are cached for an hour. A repeated query offline could be served from cache. Harmless, but it
indicates the two tables were not cross-checked, which is worth doing generally.

Beyond these, the cross-document sweep found **numeric disagreements** that should be reconciled to
a single source of truth: query-embed latency quoted as 5 ms, 9 ms and 10–20 ms in three documents;
the KV constant as 115.9 MB and 116 MB; concurrency as "8 simultaneous turns" against a per-tenant
cap of 4 sequences; and P0-spike results tables that are **empty** while other documents cite their
projected values as decided. That last one matters most: **no number in this corpus has been
measured on the target hardware.** See [§15](#15-final-verdict).

---

## 11. Missing production components

Assessment of the eleven you named, plus twelve more this review found missing.

| # | Component | Present? | Why it must exist | Local/Remote | Own service? | Priority |
|---|---|---|---|---|---|---|
| 1 | **GPU Memory Broker** | **No** | The only way to make GRM ownership real across process boundaries — [RM-1](#rm-1) | Server | Yes — data plane, in the allocation path | **P0** |
| 2 | **Predictive Loader** | No | Cold-start is paid fleet-wide simultaneously; agent DAGs already declare future model needs — [MR-2](#mr-2) | Server | No — a module in the Model Manager | P1 |
| 3 | **Memory Defragmenter** | Described, unworkable | The proposed compactor costs 32.7 ms of the scarcest resource — [GM-6](#gm-6) | Server | No — **delete it** | P1 (removal) |
| 4 | **Background Memory Cleaner** | **No** | Zeroization has no owner; without it, freed blocks leak plaintext across tenants — [GM-3](#gm-3) | Server | No — in the block allocator | **P0** |
| 5 | **Memory Profiler** | **No** | Unified memory makes `nvidia-smi` per-process attribution unreliable; leaks are undiagnosable — [GM-11](#gm-11) | Both | No — a library plus retention | P1 |
| 6 | **GPU Telemetry Service** | Partial | §19 has aggregates but no per-process attribution, no DCGM, no ledger-vs-reality divergence metric | Server | Yes — sidecar | P1 |
| 7 | **Cost-aware Eviction Engine** | **No** | Victim choice is pure LRU; reload cost varies 30× across models — [MR-1](#mr-1) | Server | No — a scoring function | P1 |
| 8 | **Resource Prediction Engine** | No | Admission decides on instantaneous state with no queue forecast; bursts are foreseeable | Server | No — in admission | P2 |
| 9 | **Model Dependency Graph** | **No** | Admission reasons about one model when a turn needs four — [MR-4](#mr-4) | Server | No — manifest metadata | P2 |
| 10 | **Workflow Predictor** | No | The agent planner already emits the DAG; using it is nearly free — [MR-2](#mr-2) | Both | No | P1 |
| 11 | **Dynamic Admission Predictor** | No | Static thresholds oscillate; needs queue-drain-rate forecasting | Server | No — in admission | P2 |
| 12 | **Model Lifecycle Coordinator** | **No** | Concurrent loads can double-commit or deadlock — [ML-1](#ml-1) | Server | Yes | **P0** |
| 13 | **Orphan Reaper** | Mentioned as a fix, not a component | Orphan sequences pin models in DRAINING forever — [ML-2](#ml-2) | Server | No — in the session manager | **P0** |
| 14 | **Congestion Controller** | **No** | `retry_after` + jitter does not prevent congestion collapse — [SC-6](#sc-6) | Both | No — protocol-level | P1 |
| 15 | **SLO Error-Budget Manager** | **No** | Deadlines are declared and never enforced or measured — [SC-2](#sc-2) | Server | No — in the scheduler | **P0** |
| 16 | **Zero-Persistence Auditor** | **Named, never specified** | Cited as the enforcement of the product's core privacy claim, with no design | Server | Yes — CI + runtime | **P0** |
| 17 | **KV Integrity Verifier** | **No** | Refcount bugs in COW block sharing are silent cross-tenant disclosure — [KV-3](#kv-3) | Server | No — CI fuzzer + debug mode | **P0** |
| 18 | **Drain Controller** | Partial | No drain deadline; control-plane upgrades cost 30 s of dropped work | Server | No | P1 |
| 19 | **Reconnect Coordinator** | **No** | Runner crash recovery is a 2.5-minute self-inflicted outage — [PL-2](#pl-2) | Server | No — in admission | **P0** |
| 20 | **Onboarding Campaign Manager** | **No** | 92 GPU-hours of un-sheddable work with no object, progress or deadline — [MT-3](#mt-3) | Both | Yes | P1 |
| 21 | **Tokenizer & Template Registry** | Partial | Prefix cache correctness depends on tokenizer and template identity — [KV-1](#kv-1) | Both | No — registry metadata | **P0** |
| 22 | **Desktop Memory Governor** | **No** | Desktop has budgets and no enforcement — [DT-1](#dt-1) | Desktop | No — in Core | **P0** |
| 23 | **Chaos / Fault Injection Harness** | **No** | Every failure rehearsal in the documents is manual and hypothetical | Both | Yes — CI | P1 |

The two most consequential omissions are **#1** (without it the memory architecture is aspirational)
and **#16** (a component named as the enforcement mechanism for the product's central promise, with
no specification whatsoever — it currently exists only as a phrase).

---

## 12. Bottlenecks

Ordered by how soon each binds under growth. The first three are already established in the
documents; the rest are not.

| # | Bottleneck | Ceiling | Binds at | Status |
|---|---|---|---|---|
| 1 | **Memory bandwidth** | 273 GB/s; ~20 GB/step before ITL > 70 ms | ~8 grounded users at 32k | Documented and correctly analysed |
| 2 | **Grace CPU** | 19 of 20 cores committed at design time; control plane unbudgeted | Immediately — [SC-7](#sc-7) | Documented, not budgeted |
| 3 | **Prefill compute** | ~75 TFLOPS effective; quadratic in context | One tenant can consume 3× capacity — [SC-1](#sc-1) | Costed, but unpriced by the scheduler |
| 4 | **KV constant term** | 475 concurrent sequences absolute, regardless of length | 100 users × 4 tabs = 84 % of pool — [KV-7](#kv-7) | Identified in §3.1, not reflected in quotas |
| 5 | **Network ingress** | Onboarding 100 users × 10 GB ≈ 1 TB; concurrent with inference | Rollout week | **Not analysed anywhere** |
| 6 | **Embedding return payload** | 1024-dim float32 = 4 KB/chunk; a 2 000-page PDF ≈ 65 MB returned | Bulk ingest | **Not analysed.** Return int8 and let the desktop hold float32 only where needed |
| 7 | **Page cache contention** | Weights are mmap'd, so they *are* page cache; loading a cold model evicts another's pages | Any multi-model workload | **Not analysed** — see [GM-4](#gm-4) |
| 8 | **Scheduler period** | 50 ms grants, stale for up to 10 decode steps | Moderate load — [SC-3](#sc-3) | Partially addressed in §22 |
| 9 | **mTLS termination** | 4 cores for ~100 streams | ~150 concurrent streams | Budgeted, untested |
| 10 | **Model load I/O** | 15 GB from NVMe ≈ 3 s at 5 GB/s, plus page-cache displacement | Every cold start | Underestimated — displacement cost ignored |
| 11 | **Desktop disk I/O** | Retrieval latency claims assume ~8 GB/s SSD | Any HDD machine — 10–50× slower | **Not analysed** — [DT-8](#dt-8) |
| 12 | **Desktop FTS5 on CJK** | 1.1–1.5 GB index at 500k chunks | Large corpora | **Not analysed** |
| 13 | **Single Spark** | No HA; total outage on failure | Hardware failure | Documented as risk 11, unmitigated |
| 14 | **Streaming fan-out** | 100 streams × 20–30 tok/s ≈ 3 000 messages/s | Comfortable | Not a bottleneck — noted for completeness |

Items 5, 6, 7, 11 and 12 are genuine gaps: **no document analyses network or storage as a capacity
dimension at all.** For a system whose rollout moves a terabyte of documents through one NIC, that
is a planning gap on the critical path of the first customer deployment.

---

## 13. Failure scenarios

Each traced against the mechanisms the documents actually specify.

**FS-1 · Model load storm.** Thirty desktops upload images; vision 9B is COLD. *Designed behaviour:*
one load, others queue. *Actual behaviour:* no single-flight is specified, so thirty loads are
attempted, each reserving 5.5 GB. If reservation is not atomic, several succeed and the box OOMs.
**Gap:** [ML-1](#ml-1). **Fix:** single-flight by digest.

**FS-2 · GPU OOM.** *Designed behaviour:* the safety margin is never allocated, so OOM cannot occur;
admission sheds at 97 %. *Actual behaviour:* the margin is advisory ([GM-1](#gm-1)), the ledger
drifts from reality ([GM-2](#gm-2)), swap is disabled, and the Linux OOM killer selects the
largest-RSS process — the runner holding every session's KV. **Thirty conversations die at once and
the control plane reports healthy.** This is the single worst outcome in the system and the
documents state it cannot happen.

**FS-3 · Fragmented allocator.** After weeks of uptime, THP fragmentation plus caching-allocator
segment sprawl causes allocation failures at ~70 % reported utilization. *Designed behaviour:* none
— fragmentation is rated Low and considered solved. **Gap:** [GM-7](#gm-7). Presents as "the box got
slower and now rejects work", with no metric explaining it.

**FS-4 · Scheduler collapse.** Under peak load the control plane is starved of CPU
([SC-7](#sc-7)); the 50 ms period stretches; grants go stale; admission decides on old state and
over-admits; over-admission increases load. **Positive feedback.** *Designed behaviour:* none. Fix
is a dedicated cpuset — cheap and currently absent.

**FS-5 · KV exhaustion by many small sessions.** 100 users × 4 tabs = 400 sequences × 116 MB =
84 % of the pool holding no tokens ([KV-7](#kv-7)). Admission sheds, but DRF's KV dimension
penalizes the long-context user over the many-short-session user, so **the system sheds the wrong
tenant** and the person doing real work is refused.

**FS-6 · Admission overload / retry storm.** A burst is shed with jittered `retry_after`. Clients
retry; the queue stays full; goodput collapses while every client behaves correctly.
**Gap:** [SC-6](#sc-6) — no congestion signal, only a retry hint.

**FS-7 · Plugin crash.** A CAD tool segfaults on malformed input. *Designed behaviour:* blast radius
is one container. *Actual behaviour:* the tool is not sandboxed ([PL-3](#pl-3)) and runs on the box
holding all KV. A memory-safety bug in a geometry kernel is a plausible RCE with maximum blast
radius.

**FS-8 · Runner crash.** Thirty sessions lost; all reconnect simultaneously. **110 seconds of
serialized re-prefill at 32k contexts; 151 seconds at 100k.** The recovery is a worse outage than
the crash, and it collides with FS-6. **Gap:** [PL-2](#pl-2) — no staggered readmission.

**FS-9 · Memory leak.** A runner leaks 200 MB/hour. Ledger and reality diverge; admission gradually
over-commits; rejections rise. No per-process trending, and unified memory makes the obvious
diagnostic unreliable. **Time to diagnosis: days.** **Gap:** [GM-11](#gm-11).

**FS-10 · Workload spike (Monday 09:00).** Analysed in
[§23.2](spark-gpu-os.md#232-correlated-arrival-9-am-monday) — the best-handled scenario in the
corpus.

**FS-11 · Update + Monday, compounded. (Not analysed anywhere.)** An auto-update ships Sunday night.
Monday at 09:00, every desktop has a new prompt template or tokenizer version, so **every prefix
hash in the fleet misses simultaneously.** Warm KV is worthless, delta-resume is worthless, and 100
users each pay full cold prefill in the same ten minutes — the correlated-arrival scenario with its
one mitigation removed. **Fix:** never ship template or tokenizer changes with an auto-update
without a staged rollout; pre-warm the new template's prefix before flipping.

**FS-12 · Model swap with warm KV. (Not analysed anywhere.)** A hot-swap flips the alias. Returning
users hit warm KV computed by the previous weights ([KV-1](#kv-1)). No crash, no error — **subtly
wrong answers, fleet-wide, attributed to nothing.** This is the highest-severity failure in the
system precisely because it is silent.

**FS-13 · Desktop OOM during ingest. (Not analysed.)** A user on the 8 GB minimum drops a
2 000-page PDF while Chrome and Office are open. Budgets are not enforced ([DT-1](#dt-1)); the OS
kills the app mid-ingest. Crash recovery must reconcile a partial ingest across two stores with
split ownership ([DT-3](#dt-3)) and no fencing tokens ([DT-7](#dt-7)).

**FS-14 · Compaction SIGBUS. (Not analysed.)** Background compaction rewrites a mapped vector matrix
while a query holds the mapping. Index worker dies with SIGBUS ([DT-2](#dt-2)); if mid-rewrite, the
matrix is truncated and recovery must rebuild it.

---

## 14. Component scores

Scored against **production readiness for thousands of enterprise users**, not against the quality
of the thinking. Several components score low on readiness while representing genuinely good design
work — the gap is between analysis and specification.

| Component | Score | Justification |
|---|:---:|---|
| **Desktop Runtime** | **6 / 10** | Storage durability classes, the rowid invariant, tiered vectors and the moat port are excellent. Undermined by unenforceable memory budgets, a violated single-writer law, missing mmap concurrency control, plaintext `index.db`, and races in the watcher/ingest/lease paths. Strong design, unsafe in the details |
| **GPU OS** | **7 / 10** | The best document in the corpus. iSWA KV model correctly derived and honestly corrected; bandwidth ledger is the right central insight; §21 and §23 are unusually candid self-criticism. Loses points for an unenforceable allocator and for numbers that remain unmeasured |
| **Scheduler** | **5 / 10** | Two-level structure and DRF choice are correct. But DRF covers two of four scarce resources, deadlines are declared and never enforced, grants are not work-conserving, and preempted sequences can livelock |
| **Memory Manager** | **3 / 10** | The weakest component. The central claim is unenforceable, unload does not free, zeroization is unspecified, the layout sums to 100 % of nominal capacity, activations are mis-modelled, and the defragmenter would cost more than it saves |
| **Model Manager** | **5 / 10** | Excellent plugin ABI, manifest and hot-swap design — genuinely production-shaped. Loses heavily on concurrency: no single-flight, no atomic reservation, no drain deadline, post-hoc reconciliation, contradictory graph-capture timing |
| **Resource Manager** | **3 / 10** | Correct concept, no mechanism. Scores above zero only because the ledger design and the bandwidth dimension are right — it needs the broker to become real |
| **KV Cache** | **7 / 10** | Best-analysed subsystem: the two-term model, the correction of the 48 KB error, and the warm-tier insight are first-rate. Held back by the missing model digest in prefix hashes (a correctness bug), unverified COW sharing, and split ownership |
| **Security** | **5 / 10** | Strong: the moat, HKDF key separation, zero-trust channel, description pinning, UNTRUSTED fencing. Weak: plaintext `index.db`, unspecified zeroization, unsandboxed CPU tool plugins, no revocation story, and a "stateless" claim that a reviewer will treat as misleading |
| **Scalability** | **4 / 10** | Honest about the ~30-concurrent-user ceiling, which is worth a lot. But quotas do not compose into a global budget, there is no HA story, no multi-Spark path beyond a sketch, and network/storage capacity is entirely unanalysed |
| **Maintainability** | **7 / 10** | Genuinely good: the plugin ABI, alias indirection, eval gates on model promotion, and durable versioning are all long-horizon thinking. Reduced by contradictions across five documents that will be implemented inconsistently |
| **Production Readiness** | **3 / 10** | **No number in the corpus has been measured on the target hardware.** The P0 spike results tables are empty while other documents cite their projections as settled. Twelve Critical findings remain open |

**Weighted overall: 5 / 10** — an unusually thoughtful architecture that is not yet an
implementable specification.

---

## 15. Final verdict

**Would I approve this for implementation? No — not in its current form.**

Not because the thinking is poor. It is well above average: the bandwidth-ledger insight, the iSWA
KV derivation, the honesty of §21 and §23, the local-first preemption dividend, and the desktop
durability model are all things most teams get wrong. Two prior self-reviews already found and
corrected real errors, which is a good sign about the process.

The problem is a consistent pattern: **the documents analyse correctly and then specify a mechanism
that cannot deliver what the analysis requires.** The GRM analysis is right and the GRM cannot
enforce. The eviction analysis is right and unload does not free. The fairness analysis is right and
DRF covers half the resources. The privacy analysis is right and zeroization is unspecified. Each is
individually fixable; together they mean the corpus is a **design study, not a specification**.

And one fact overrides everything else: **nothing has been measured.** The P0 spike defines the
right questions and its results tables are blank, while other documents cite the projections as
decisions. Approving implementation now means committing engineering years to a memory model, an
engine choice, and a capacity plan derived from one 2026-06-07 measurement of a different model on
different hardware.

### Gate 1 — Measure before designing further

The [P0 spike](spark-p0-spike.md) runs to completion on real DGX Spark hardware. **No implementation
begins until its results table is populated.** Add to its scope: usable `MemTotal` versus nominal
([GM-4](#gm-4)); actual memory released on model unload ([GM-2](#gm-2)); zeroization bandwidth cost
([GM-3](#gm-3)); and CUDA VMM feasibility on the chosen engine ([RM-1](#rm-1)).

### Gate 2 — Twelve Critical findings closed on paper

| ID | Must be resolved | Why it blocks |
|---|---|---|
| [GM-1](#gm-1) / [RM-1](#rm-1) / [CX-2](#cx-2-one-elastic-pool-versus-one-container-per-runner) | Single-process engine, or memory broker, or documented advisory | Determines process model, allocator, and every guarantee |
| [GM-2](#gm-2) | Unload = process termination | Eviction ladder is otherwise fictional |
| [GM-3](#gm-3) | Zero-on-allocate policy | Cross-tenant plaintext disclosure |
| [GM-4](#gm-4) | Re-derive the layout from usable capacity | Every capacity number depends on it |
| [GM-5](#gm-5) | Activation coefficients, not a constant | Systematic under-reservation at load |
| [ML-1](#ml-1) | Load coordinator: atomic, single-flight, deadlock-free | OOM or wedged control plane |
| [ML-3](#ml-3) | Enforce memory ceiling *during* load | The control runs after the failure it prevents |
| [SC-1](#sc-1) | DRF over four resources | One tenant starves a floor, undetected |
| [SC-4](#sc-4) | Preemption credit and cap | Livelock presenting as a hang |
| [KV-1](#kv-1) | Model digest in the prefix hash | **Silent wrong answers after every model upgrade** |
| [KV-2](#kv-2) | Reorder the degradation ladder by cost | Overload response consumes a minute of GPU to answer worse |
| [KV-3](#kv-3) | Restrict block sharing to a registered prefix arena | Cross-tenant disclosure via user content in the stable prefix |
| [DT-2](#dt-2) | Copy-on-write file generations for vector compaction | Reproducible SIGBUS crash |
| [DT-5](#dt-5) | Encrypt `index.db` or justify plaintext | The corpus is plaintext on disk |

### Gate 3 — Vocabulary and disclosure

Rename "stateless" to "no persistent user state" across the corpus and publish the in-memory
retention table ([CX-1](#cx-1-stateless-is-the-wrong-word-and-it-is-load-bearing),
[KV-5](#kv-5)). This is a day of work and it prevents a failed enterprise security review.

### Gate 4 — Reconcile the corpus

Five documents contain conflicting numbers for the same quantities and conflicting owners for the
same capabilities. Establish one source of truth per quantity and one owner per capability
([§10](#10-architecture-consistency)). Implementers will otherwise build both sides of every
contradiction.

### What I would approve today

The **desktop storage layer** (durability classes, catalog schema, blob content addressing, job
store) subject to [DT-2](#dt-2), [DT-3](#dt-3), [DT-6](#dt-6) and [DT-7](#dt-7) — it is the most
implementation-ready part of the corpus and it is on the critical path for everything else. Starting
there while Gate 1 runs is the right sequencing, because it is the component least sensitive to what
the spike discovers.

---

## Appendix — findings by priority

**P0 (24).** GM-1 · GM-2 · GM-3 · GM-4 · GM-5 · GM-10 (ABI reservation only) · ML-1 · ML-2 · ML-3 ·
ML-4 · SC-1 · SC-2 · SC-4 · SC-7 · KV-1 · KV-2 · KV-3 · KV-4 · KV-5 (disclosure) · KV-7 · RM-1 ·
MT-1 · PL-1 · PL-2 · PL-3 · DT-1 · DT-2 · DT-3 · DT-4 · DT-5 · DT-6 · DT-7 · CX-1 · CX-2 · CX-3 ·
CX-4 · CX-5 · CX-6 · CX-9 · plus missing components 1, 4, 12, 13, 15, 16, 17, 19, 21, 22

**P1 (38).** GM-6 · GM-7 · GM-8 · GM-9 · GM-11 · GM-12 · ML-5 · ML-6 · ML-7 · MR-1 · MR-2 (DAG) ·
SC-3 · SC-5 · SC-6 · KV-6 · RM-2 · MT-2 · MT-3 · MT-5 · MT-6 · PL-4 · PL-5 · DT-8 · CX-7 · CX-8 ·
CX-10 · CX-11 · plus missing components 2, 3, 5, 6, 7, 10, 14, 18, 20, 23

**P2 (17).** GM-10 (implementation) · ML-8 · MR-2 (behavioural) · MR-3 · MR-4 · SC-8 · MT-4 · PL-6 ·
CX-12 · plus missing components 8, 9, 11
