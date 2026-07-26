---
title: Spark architecture review — production readiness gap analysis
description: >-
  Principal-level production architecture review of the SHINRAI Spark compute plane.
  Identifies every missing subsystem, service, container, manager, scheduler, cache,
  lifecycle and operational concern before implementation begins — with a concrete
  remediation for each and a P0/P1/P2 sequencing plan.
date: 2026-07-25
last_updated: 2026-07-25
---

# Spark architecture review — production readiness gap analysis

!!! abstract "What this document is"
    A **gap analysis**, not a redesign and not a summary. It reviews the Spark architecture as
    if implementation started tomorrow, and asks of every subsystem: is it complete, is it
    production-ready, what is missing, what breaks, and **what specifically do we do about it**.

    Every finding carries a remediation. Nothing is listed as a problem without an answer.

!!! warning "Follow-up review, 2026-07-26"
    This review asked *"what is missing?"*. A second, adversarial pass asked *"what is wrong?"* and
    found **104 defects, 12 of them Critical** — including several where a remediation proposed here
    turns out to be insufficient. Its verdict downgrades this document's *conditional go* to **not
    approved**. See [Architecture Review Board 2026-07-26](spark-desktop-review-board-2026-07-26.md).

| Review metadata | |
|---|---|
| **Review date** | 2026-07-25, 23:00 JST |
| **Review type** | Pre-implementation production architecture review |
| **Artifacts reviewed** | [Spark stateless compute](spark-stateless-compute.md) · [Spark GPU OS](spark-gpu-os.md) · [P0 platform spike](spark-p0-spike.md) |
| **Target platform** | One NVIDIA DGX Spark · GB10 · 128 GB unified LPDDR5X · 273 GB/s · 20 Grace ARM cores |
| **Deployment model** | Local-first desktop owns permanent state; Spark is a compute plane |
| **Verdict** | **Conditional go.** The core serving design is sound. 22 P0 items must close before implementation begins, one of which is a blocking premise conflict |

---

## 0. Blocking finding: the BF16 premise does not close

The brief specifies **Gemma 4 26B in BF16** resident alongside 12B, 4B, vision, OCR, embedding,
reranker and ASR. That budget was already derived in
[GPU OS §1.1](spark-gpu-os.md#11-the-finding) and it does not fit:

| Component | BF16 |
|---|---:|
| 26B + 12B + 4B | 84.0 GB |
| Vision 9B + OCR 3B | 24.0 GB |
| Embed + rerank + ASR | 3.8 GB |
| **Total weights** | **111.9 GB** |
| Allocatable after OS, CUDA runtime, safety margin | 106.0 GB |
| **Remaining for KV cache** | **−5.9 GB** |

This does not degrade under load. It fails to start, with zero tokens of context.

**Solution.** Adopt the int4-QAT residency plan already specified in
[GPU OS §1.2](spark-gpu-os.md#12-the-same-workload-quantized), which your production stack already
ships and against which your recorded Japanese quality bar was measured. Then make the constraint
unavoidable in code: the **Model Manager refuses any manifest whose declared weights exceed the
residency budget**, so BF16 cannot be reintroduced by configuration drift or by a well-meaning
engineer who reads "full precision" as "better".

!!! danger "This must be settled before anything else"
    Raise it explicitly with whoever is funding the implementation. If BF16 is a hard product
    requirement, the answer is not an architecture — it is a second machine or a smaller model set.
    Every estimate in every other document assumes quantization.

---

## 1. Architecture strengths

Stated precisely, because the gaps only mean something against what is genuinely solid.

**Bandwidth as a first-class admission dimension.** Most single-node serving stacks admit on memory
capacity and discover latency collapse empirically. Pricing admission in GB-per-decode-step is
correct, and it is what makes the eight-user worst case tractable rather than aspirational.

**Preemption is genuinely safe**, for a non-obvious reason the design gets right: because the
desktop owns the tokens, the server may discard any sequence at any moment. That turns preemption
from a correctness problem into a pure performance decision, which stateful architectures cannot do.

**The model plugin ABI** — OCI artifacts, declared resources, reconciliation against actuals,
readiness gating — is production-grade, as is the residency state machine with hysteresis and a
minimum residency floor.

**Chunked prefill treated as mandatory** rather than as an optimization, which the quadratic-prefill
correction only strengthens.

**The KV model is solved rather than assumed** — fitted to a live measurement with 0.6 % residual.
That is a materially better foundation than the datasheet arithmetic most capacity plans rest on.

---

## 2. Critical missing components

The five that would stop sign-off on implementation start.

### 2.1 There is no desktop architecture `P0`

**Problem.** The design allocates ~2,900 lines to the server and a four-row responsibility table to
the desktop. Under local-first the desktop owns all permanent state, the vector and FTS indexes,
hybrid retrieval, context assembly, token budgeting, workflow durability, the approval store, crypto
key management, schema migrations, and all offline behaviour. **It is the more complex half of the
system and it has no process model, no storage schema, no concurrency model, and no upgrade story.**

!!! success "Closed 2026-07-25"
    [Desktop Runtime](desktop-runtime.md) now specifies this in full. It also resolves two defects
    found while writing it: `SHINRAI_MOAT_SECRET` currently doubles as the KEK for OAuth tokens, and
    conversation history has two owners (`chat_turns` and Hermes `state.db`).

**Solution.** Write `docs/architecture/desktop-runtime.md` before implementation, covering: process
and thread model; the local store schema with a forward-only migration framework and pre-migration
snapshots; the index maintenance plan; the retrieval and context-assembly pipeline; the durable
workflow store; key management and lease renewal; the offline state machine; the update and rollback
mechanism; and the minimum machine specification. Treat it as a peer document to the GPU OS, not an
appendix. Staff it as a parallel workstream with its own owner.

### 2.2 The server is not stateless, and the design has not admitted it `P0`

**Problem.** Warm KV and the prefix cache are session-affine ephemeral state. That is a defensible
design, but it is not statelessness, and three consequences go unfollowed: multi-Spark routing
([GPU OS §18.2](spark-gpu-os.md#182-routing)) must become session-affine rather than round-robin;
losing a node loses warm state for its sessions specifically; and "stateless" in the customer-facing
security narrative is a stronger claim than the architecture supports.

**Solution.** Rename the property to **"no persistent user state"** everywhere, which is both true
and still a strong guarantee. Then re-derive the two things that depend on it: routing becomes
affinity-based with a documented failover cost, and the security narrative distinguishes *ephemeral
session-affine state, zeroized and TTL-bound* from *persistent storage, which does not exist*.

### 2.3 Workload class is client-declared, with no classifier `P0`

**Problem.** [GPU OS §6.3](spark-gpu-os.md#63-fairness-drf-over-two-resources) defines classes with
weights, deadlines and preemptibility, but nothing decides which class a request belongs to. If the
desktop asserts it, every client claims `interactive` and the entire fairness apparatus is advisory.

**Solution.** A **Workload Classifier** in the gateway, with two stages. A cheap deterministic stage
classifies on observable request shape — model, prompt length, `max_tokens`, whether it is a tool
call, whether it is an ingest job. An escalation stage uses the resident 4B for genuinely ambiguous
cases, reusing the Conductor pattern already proven in your product. Critically, add
**verification**: a request declaring `interactive` and then submitting 180k of prefill is
reclassified mid-flight, not trusted. Class becomes a server-side judgement the client may hint at
but not decide.

### 2.4 There is no rate limiter `P0`

**Problem.** Quotas and admission control are not rate limiting. Admission answers "is there room
right now"; a rate limiter answers "has this identity had more than its share over the last minute".
Without one, a retry loop after a network blip issues thousands of individually-admissible small
requests and starves the machine while every single admission decision is correct.

**Solution.** Token-bucket rate limiting in the gateway at three scopes — per user, per device, per
workflow — with limits expressed in **GPU-seconds and tokens**, not request counts, so a cheap
request and a 200k prefill are not priced the same. Return `429` with jittered `retry_after`. This
sits in front of admission control, not inside it: the two answer different questions.

### 2.5 There is no test or load-generation harness `P0`

**Problem.** Every number in the design is a projection. There is no synthetic load generator, no
reproducible eight-user scenario runner, no soak test, no chaos harness. Admission control,
fairness, preemption and the worst-case table cannot be validated, which means the scheduler will be
tuned by anecdote.

**Solution.** Build the harness **before** the scheduler. It needs: a scenario file format
describing per-user arrival patterns, context lengths and model mixes; the eight-user worst case and
the Monday-morning burst as committed scenarios; a soak mode for multi-day fragmentation and thermal
behaviour; and a chaos mode that kills runners, exhausts the pool, and partitions the network. Wire
it into CI so a scheduler change that regresses p95 fails the build.

---

## 3. Missing services

For each: why it is needed, where it runs, whether it needs its own container, its resource class,
its state posture, and its lifecycle.

| Service | Problem it solves | Local / remote | Own service | Own container | Communication | GPU / CPU | State | Lifecycle | Pri |
|---|---|---|---|---|---|---|---|---|---|
| **Workload Classifier** | Untrusted class declaration (§2.3) | Remote | Yes, logically | No — inside gateway | In-process; escalates to 4B over gRPC | CPU, occasionally GPU | Stateless | Per request | P0 |
| **Rate Limiter** | Retry storms, share enforcement (§2.4) | Remote | Yes, logically | No — inside gateway | In-process | CPU | Ephemeral counters only | Sliding window, no persistence | P0 |
| **Load Generator** | Validates every projection (§2.5) | Dev / CI side | Yes | Yes | gRPC as a client would | None | Scenario files, results | CI and pre-release | P0 |
| **Model Build & Signing Pipeline** | Reproducible int4 artifacts; supply chain | Offline | Yes | Yes | Publishes to OCI registry | GPU for quantization | Artifact registry | Per model release | P1 |
| **Canary Evaluator** | Silent regression on hot-swap | Remote | Yes | Yes | Reads from registry, drives a spare runner | GPU | Eval results only, no user data | Per model promotion | P1 |
| **Audit Logger** | Enterprise compliance: who accessed what | Split | Yes | Yes — separate trust domain | Append-only sink over gRPC | CPU | **Deliberate persistent exception, content-free** | Retention-bound | P1 |
| **Config Service** | Change scheduler weights without redeploy | Remote | Yes, logically | No — control plane | Watch + push to components | CPU | Versioned config | Hot reload with rollback | P1 |
| **Boot Orchestrator** | Dependency-ordered startup, boot SLO | Remote | Yes, logically | No — control plane | Drives Model Manager | CPU | None | Once per boot | P1 |

---

## 4. Missing containers

The topology in [GPU OS §2.2](spark-gpu-os.md#22-container-topology) covers runners, gateway and
control plane. Absent:

- **Canary runner** — a spare runner slot for evaluating a candidate model against live-shaped
  traffic without touching the serving alias. **Solution:** reserve its budget explicitly in the
  memory ledger; a canary with no reserved memory is a canary that never runs under load, which is
  when you need it. `P1`
- **Audit sink** — separate trust domain from the gateway so a gateway compromise cannot rewrite
  history. **Solution:** append-only container, write-only credentials from the gateway. `P1`
- **Load generator** — outside the serving trust boundary, on the network as a real client is. `P0`

### 4.1 An unresolved contradiction in the existing topology `P0`

**Problem.** [GPU OS §4](spark-gpu-os.md#4-model-residency-and-the-plugin-runtime) implies
multi-model residency inside one address space via vLLM `sleep_mode`.
[GPU OS §2.2](spark-gpu-os.md#22-container-topology) draws one container per runner. **Both cannot
be true**, and the difference decides whether the elastic shared KV pool — the central memory idea
in the whole design — is implementable at all. Separate containers means separate CUDA contexts and
separate pools, which is the static partitioning the design explicitly argues against.

**Solution.** Resolve during the P0 spike, and treat it as a first-class spike question. The
likely answer is a **hybrid**: one multi-model runner container for the Gemma family sharing one
pool and one allocator, plus separate containers for architecturally-different services (OCR,
vision, ASR, embed, rerank) that get bounded per-service budgets. Document which models share a pool
and which do not, because that single decision constrains the allocator, the GRM, and eviction.

---

## 5. Missing runtime components

### 5.1 Batch composition policy `P0`

**Problem.** Continuous batching is specified; *what goes into a batch* is not. Batching a 200k
sequence with a 1k sequence paces the whole step at the slowest member, so short requests inherit
long requests' latency. Tail latency becomes a lottery.

**Solution.** **Bucket by context length** — for example under 8k, 8–64k, over 64k — and prefer
batching within a bucket. Allow cross-bucket batching only when a bucket is starved, and cap the
ratio between the longest and shortest sequence in a batch. Expose `batch_span_ratio` as a metric so
the effect is observable rather than inferred.

### 5.2 Constrained / structured decoding `P0`

**Problem.** Your product depends heavily on `response_format: json_object` — `AGENTS.md` records it
as the fix for the 26B deliberating indefinitely. Guided decoding costs CPU per token, interacts
badly with CUDA graphs, and usually disables speculative decoding. None of this appears in the
design, and on a box with one spare CPU core it is not a detail.

**Solution.** Treat structured decoding as a **declared request capability** that changes admission:
requests using it are charged extra CPU, excluded from speculative decoding, and batched separately
from unconstrained requests so graph replay is not invalidated. Measure grammar-compilation cost and
cache compiled grammars by schema hash.

### 5.3 Prefix cache is conflated with KV cache `P1`

**Problem.** They have different economics — a prefix block is shareable and cheap to retain, a
sequence block is exclusive — and different privacy properties. One eviction policy serves both.

**Solution.** Separate budgets and separate eviction, plus **cache-aware routing** so requests
sharing a prefix land on the runner holding it. Evict prefix blocks on a sharing-weighted LRU
(blocks shared by many sessions are worth more), and sequence blocks on the re-prefill-cost rule
from [§23.1](spark-gpu-os.md#231-warm-kv-and-hundreds-of-users-are-mutually-exclusive).

### 5.4 Warm-up is mentioned but is not a readiness gate `P1`

**Problem.** `warmup_prompts: 3` appears in the manifest, but nothing forbids a model entering the
serving alias before PTX JIT, kernel autotuning and CUDA graph capture complete. A model marked
ready that is 3× slow on first real traffic produces the class of latency spike that takes days to
attribute.

**Solution.** Make readiness conditional on warm-up completion **and** on the warm-up's own latency
falling within the model's declared envelope. A model that fails its warm-up SLO stays out of the
alias and raises an alert rather than serving degraded.

### 5.5 Cancellation propagation `P1`

**Problem.** Only client-side cancellation is described. A cancelled turn must also stop prefill,
release KV, cancel in-flight MCP tool calls, and abort downstream retrieval.

**Solution.** A cancellation token carried on the request context and honoured at every await point,
with tool calls receiving an explicit cancel over MCP. Add `orphaned_work_seconds` to monitoring —
if it is ever non-zero, propagation is broken somewhere.

---

## 6. Missing managers

| Manager | Problem | Solution | Pri |
|---|---|---|---|
| **Session Manager** | No session object exists, yet warm KV, prefix entries and delta-resume tokens are all session-scoped state with no owner, no TTL authority and no quota. This is the missing abstraction that the warm-KV contradiction is really about | Introduce a first-class session with a state machine (created → active → idle → warm → evicted → closed), an owning tenant, a memory quota, a TTL, and lifecycle events published to the desktop so it can react to eviction | P0 |
| **Context / Token Budget Manager** | Nothing specifies how persona, tool schemas, history, chunks and output reserve are fitted into the window, what is dropped first, or who enforces it. It will be reimplemented inconsistently in three places | One desktop-side component owning the budget algorithm, with a declared drop order (oldest history → lowest-ranked chunks → tool schemas for unused toolsets) and a hard output reserve that is never encroached | P1 |
| **Memory Manager (defragmentation)** | The common block granularity prevents external fragmentation but not slab drift over 30-day uptime | Track `allocatable_vs_free_ratio`; add scheduled compaction during low-load windows and a documented restart cadence as the backstop | P1 |
| **Cache Manager** | No unified hierarchy — see §8 | A single component owning all cache budgets, so caches compete under one policy rather than independently consuming the pool | P1 |
| **Key Manager (desktop)** | Local encryption keys, lease renewal, Shamir shares, rotation — named as requirements in the worst-case analysis, owned by nobody | Part of the desktop architecture (§2.1); must exist before the local store has a schema, because key handling determines the storage format | P0 |

---

## 7. Missing schedulers

**Aging and anti-starvation** `P0` — DRF gives proportional fairness, not liveness. A batch job
behind sustained interactive load can starve indefinitely.
**Solution:** explicit priority aging with a bounded worst-case wait per class, and promote
[§23.7](spark-gpu-os.md#237-one-upload-can-consume-25-minutes-of-gpu)'s guaranteed minimum batch
share from a recommendation to a scheduler invariant with a test.

**Retrieval scheduler** `P1` — embed and rerank sit on the interactive critical path and compete for
the same bandwidth as decode, but are not a scheduled class.
**Solution:** admit them as a class with their own deadline, and give single interactive queries a
batch-1 lane that never waits for a batching window
([§22.5](spark-gpu-os.md#225-delete-the-fixed-overheads)).

**Tool scheduler** `P1` — MCP CPU tools contend with GPU feeder threads on a box with one spare
core, and "cap concurrency" is currently advice.
**Solution:** a CPU-core budget enforced by cgroup, with tool admission against it, so starving the
feeder threads becomes impossible rather than merely discouraged.

**Ingest scheduler** `P1` — a 25-minute OCR job needs admission, progress and partial-availability
semantics, not just a queue class.
**Solution:** treat ingest as a job with checkpointing, per-page progress, and results published
incrementally so pages become searchable as they complete.

---

## 8. Missing caches

Only the prefix cache exists. Two of the others are absent for a reason that must be **decided and
written down** rather than left implicit.

| Cache | Status | Problem and solution | Pri |
|---|---|---|---|
| **Prefix / prompt** | Present | Needs its own budget and eviction (§5.3) | P1 |
| **OCR result** | Missing | Fifty employees ingesting the same 200-page policy PDF costs 50 × 2 minutes of GPU. Content addressing eliminates it — **but a cache hit is an oracle revealing that another tenant holds the same document.** *Solution:* offer three modes and make it an explicit deployment choice — no cache (default, maximum privacy); tenant-scoped cache (safe, still eliminates intra-team duplication); admin-blessed shared-corpus cache for documents IT designates organization-wide (maximum saving, no inference about private holdings) | P1 |
| **Embedding** | Missing | Identical trade-off, identical three-mode solution | P1 |
| **Retrieval result** | Missing | Desktop-side, no privacy issue. *Solution:* simple LRU keyed on query plus index version | P2 |
| **Response** | Missing | Should be a documented **non-goal** — nondeterministic and privacy-hostile. *Solution:* state it explicitly, or someone will add it as an optimization | P2 |
| **Vision** | Missing | Same content-addressed question as OCR | P2 |

---

## 9. Missing lifecycles

**Session lifecycle** `P0` — see §6.

**Desktop store schema lifecycle** `P0` — migrations run on end-user machines with no DBA, no
rollback, and no guaranteed backup at migration time. On a local-first product a failed migration is
unrecoverable data loss.
**Solution:** forward-only migrations, a mandatory pre-migration snapshot that is verified before the
migration runs, a tested rollback path, and a refusal to migrate when free disk is insufficient for
the snapshot.

**Embedding model lifecycle** `P0` — the one nobody has worked through. Changing the embedding model
invalidates every vector in every user's local index, and re-embedding runs on the server. A model
upgrade therefore triggers a fleet-wide re-ingest storm that at measured throughput is a multi-day,
GPU-saturating event. **As designed, the embedding model can never be upgraded.**
**Solution:** version the embedding namespace so old and new vectors coexist; support dual-index
operation where queries hit both during migration; re-embed lazily on access plus opportunistically
during idle windows; and rate-limit fleet-wide migration so it cannot saturate the box. Design this
now — retrofitting a versioned namespace after users have indexes is far worse.

**Prompt template lifecycle** `P1` — a template change invalidates every cached prefix fleet-wide and
changes answers.
**Solution:** version templates, pin a version per conversation, and treat a template change as a
model promotion subject to canary evaluation.

**Certificate and credential lifecycle** `P1` — mTLS rotation across a hundred desktops, and expiry
while offline.
**Solution:** overlapping validity windows, rotation well before expiry, and a clear offline-expiry
UX that distinguishes "cannot reach server" from "credentials expired".

---

## 10. Missing failure handling

**OOM despite admission control** `P0` — the design prevents OOM by never allocating the safety
margin, but allocation can still fail from fragmentation drift or an activation spike exceeding its
declared high-water mark. There is no handler.
**Solution:** a defined OOM path — fail the triggering request with a retryable error, emergency-
preempt the lowest-priority sequence, and if allocation still fails, restart the runner with
in-flight draining. Alert on any occurrence, because each one means a declared high-water mark is
wrong and the manifest needs correcting.

**Idempotency is asserted but not specified** `P0` — keys are mentioned twice with no scope, dedup
window, storage, or in-flight-collision behaviour. For agent workflows with side effects this is
correctness.
**Solution:** define key scope (tenant + workflow + step), a dedup window comfortably longer than
max request duration, an in-memory dedup table with the window as its TTL, and explicit semantics
for a retry arriving while the original is in flight — attach to the existing result, never start a
second execution.

**Partial workflow failure** `P1` — a workflow completing three of five steps has no compensation and
no resumption.
**Solution:** durable workflow state (§15) with per-step checkpoints, plus declared compensation for
steps that have external effects. The moat protects sends; it does not protect a half-finished task.

**Circuit breakers and dependency health** `P1` — a wedged runner absorbs requests until timeout, and
the timeout is the user's latency.
**Solution:** per-runner breakers that open on consecutive failures or latency-SLO breach, with
health propagated to admission so a degraded runner stops receiving work before users notice.

**Split brain on reconnect** `P1` — the desktop retries after a partition while the server is still
generating.
**Solution:** the idempotency key resolves it — the retry attaches to the in-flight generation and
resumes the stream rather than starting a second one.

---

## 11. Missing monitoring

[GPU OS §19](spark-gpu-os.md#19-monitoring) and
[§22.8](spark-gpu-os.md#228-what-to-instrument) cover metrics well. Absent:

| Gap | Solution | Pri |
|---|---|---|
| **Continuous profiling** | Always-on sampling profiler with kernel attribution, retained for days. On a single node with no A/B capability, retrospective profiling is the only way to answer "why did p99 move on Tuesday" | P1 |
| **SLOs with error budgets** | Convert TTFT and ITL targets into SLOs with a measurement window, a burn rate, and a defined action on breach — otherwise they are aspirations | P1 |
| **Correctable ECC trend** | Named as a leading indicator of GPU failure; add it to the metric set and alert on rate-of-change, not absolute count | P1 |
| **CPU saturation** | `cpu_runqueue_latency` and per-cgroup saturation must survive into implementation — CPU starvation on this box presents as GPU underutilization and sends you to the wrong layer | P1 |
| **Fleet telemetry** | Zero visibility into desktop version distribution, index size, local error rates or migration status. Add content-free fleet health reporting, opt-in and aggregated | P1 |

---

## 12. Missing security

**Model artifact signing** `P0` — hot-plug from a registry with no signature verification is a
supply-chain hole; the manifest carries a license field but no signature.
**Solution:** sign artifacts in the build pipeline, verify at load, refuse unsigned or
unknown-signer artifacts, and ship an SBOM per artifact.

**MCP tool poisoning / rug-pull** `P0` — an MCP server can change a tool's description after
approval, and the model reads descriptions as instructions.
**Solution:** pin tool descriptions by hash at approval time; any change requires explicit
re-approval, and the diff is shown to the user.

**Retrieved chunks are not fenced as untrusted** `P0` — covered as a worst case
([§23.5](spark-gpu-os.md#235-indirect-prompt-injection-through-retrieved-documents)); it belongs
here as a control.
**Solution:** apply the same UNTRUSTED fencing used for web content, carry provenance through to the
approval UI so the human sees when a draft derives from externally-received material, and flag
instruction-like patterns in retrieved text.

**No authorization model beyond tenancy** `P1` — authentication is specified; authorization is
`perUserTenant()`. No roles, no admin/user distinction, no delegation, no service accounts.
**Solution:** a minimal RBAC layer now — user, admin, service — sized so it can grow, because
retrofitting authorization after the API surface is fixed is expensive.

**Prefix-cache timing side channel** `P1` — sharing only registered system prompts limits exposure;
the residual risk is timing revealing whether another tenant holds a prefix.
**Solution:** per-tenant salting of prefix hashes, stated as a requirement rather than implied.

**No secrets rotation, key hierarchy, or TPM/HSM consideration** `P1` for desktop key storage.
**Solution:** part of the desktop architecture; bind the local key to platform secure storage where
available (TPM on Windows, Secure Enclave on macOS).

---

## 13. Missing retrieval features

!!! danger "The finding to lead with"
    Your measured numbers are **Recall@5 = 90.3 %** and **answer accuracy = 31.3 %**. Retrieval
    finds the evidence nine times in ten and the system is still wrong two times in three.
    **That 59-point gap is not a retrieval problem — it is a synthesis, prompting and verification
    problem.** [GPU OS §13](spark-gpu-os.md#13-retrieval-fixing-the-quality-problem) invests in
    multi-round retrieval and context distillation, which might move recall from 90 to 93. Nothing
    in that section can close a 59-point gap.

**Solution, and it is the highest-value action in this entire review:** before building a single
retrieval feature, run a **failure attribution** over the 68.7 % of wrong answers, classifying each
as *evidence absent*, *evidence present but not used*, *evidence present and misread*, or
*evidence present and correctly used but the question was ambiguous*. With 90 % recall the second
and third categories will dominate — and if they do, the P0 investment is answer verification,
faithfulness checking and prompt work, not query expansion. This is one day of analysis that
redirects a quarter of engineering.

| Feature | Status and remediation | Pri |
|---|---|---|
| Query rewrite / expansion / multi-query | Absent, and **correctly so** — your own C1 evaluation measured multi-query as a regression (hit@1 0.70 → 0.65) at 8× latency. *Solution:* keep it out; add only **adaptive** expansion triggered when first-round confidence is low | P2 |
| Hybrid retrieval | Present, desktop-side | — |
| Adaptive retrieval | Sufficiency gate exists; the policy does not. *Solution:* define the confidence threshold and the second-round budget | P1 |
| Evidence verification | Present in design, unspecified in mechanism. *Solution:* specify the model, the prompt contract, and the eval that gates it | P1 |
| Context compression / ranking | Present | — |
| Prompt assembly | **Missing as an owned component** — see the Context Budget Manager in §6 | P1 |
| Citation verification | Exists in the product (citation ladder), not integrated into the Spark design. *Solution:* carry it across explicitly | P1 |
| **Hallucination detection** | **Missing entirely**, and given the 59-point gap this is the single highest-value addition. *Solution:* a grounded-faithfulness check over the produced answer against the retrieved evidence, eval-gated before it goes live | P0 |
| **Retrieval eval as a merge gate** | **Missing.** The 31.3 / 90.3 baseline exists but nothing gates changes against it. *Solution:* wire the corpus into CI; any retrieval or prompt change that regresses either number fails the build | P0 |

**Does retrieval deserve its own architecture?** Yes — but an **answer-quality architecture** in
which retrieval is one stage and the verification stages after it carry equal weight.

---

## 14. Missing MCP features

[GPU OS §9](spark-gpu-os.md#9-mcp-architecture)'s three-plane model with a policy engine is a good
skeleton. Missing:

| Feature | Problem | Solution | Pri |
|---|---|---|---|
| **Tool result size limits** | A tool returning 50 MB blows both the context window and the memory budget | Hard cap per result with truncation plus an explicit "truncated" marker the model can see | P0 |
| **Tool call idempotency** | Retries double-execute side effects | Idempotency keys propagated into tool invocation (§10) | P0 |
| **Description pinning** | Rug-pull (§12) | Hash-pin at approval; re-approve on change | P0 |
| **Capability negotiation** | No protocol-version handshake between client, broker and server | Version handshake at session start; refuse incompatible peers cleanly | P1 |
| **Dependency resolution and versioning** | No story for tools requiring other tools, or version conflicts | Declare dependencies in the tool manifest; resolve at registration, not at call time | P1 |
| **Timeout and cancellation propagation** | Cancelling a turn must cancel in-flight tools | Cancellation token through the MCP call path (§5.5) | P1 |
| **Per-tool egress policy** | Sandboxing is general; per-tool network allowlists are not specified | Per-tool network policy in the manifest, enforced by the sandbox | P1 |
| **Tool cost accounting** | Tool consumption must charge the workflow budget | Meter CPU and GPU per tool call against the workflow ID (§15) | P1 |
| **Streaming tool results** | Long-running tools produce nothing until completion | Streaming responses for tools that declare support | P2 |

---

## 15. Missing agent features

[GPU OS §11](spark-gpu-os.md#11-agent-runtime) splits orchestration sensibly. Absent:

**Durable workflow state** `P0` — the vendored Hermes `delegate_task` is explicitly synchronous and
not durable; its own documentation says so and recommends cron or background terminal for anything
outliving a turn. Your ADR-0002 calls for durable workflows with DAG IR and nonce idempotency, and
that has not been carried into this design. **Today, closing the laptop kills a multi-step
workflow with no resumption.**
**Solution:** a desktop-side durable workflow store with per-step checkpoints, a resumable state
machine, and replay on restart. This is desktop work, which is another reason §2.1 blocks.

**A real DAG with parallel branches** `P1` — the current shape is sequential steps.
**Solution:** a workflow graph with fan-out/fan-in and a concurrency cap, so independent steps run in
parallel and the agent stops paying serial latency for independent work.

**Verifier** `P1` — deliberately omitted, and the evidence supported that: `llmSelfCorrect` measured
net-negative and was removed. But a **grounded-faithfulness verifier is a different thing from
reflexion**, and the 59-point accuracy gap justifies re-testing it.
**Solution:** re-evaluate on the eval corpus with a hard latency cap; adopt only on measured gain.

**Tool selection at scale** `P1` — with a large MCP registry, tool-schema tokens dominate the prompt
and selection accuracy falls.
**Solution:** retrieval over tool descriptions to subset the schema set per turn.

**Workflow-level budget and fairness** `P1` — see
[§23.8](spark-gpu-os.md#238-agentic-workflows-defeat-per-request-fairness).

**Human-in-the-loop resumption across restart** `P1` — an approval pending when the app closes.
**Solution:** approvals persist in the durable workflow store and re-present on restart.

---

## 16. Production risks

Beyond the 30 in [GPU OS §15](spark-gpu-os.md#15-risks-bottlenecks-and-failure-modes) and the 12 in
[§23](spark-gpu-os.md#23-worst-case-scenarios):

| Risk | Why it matters | Solution |
|---|---|---|
| **Runner topology contradiction** | Decides whether the central memory design is buildable | Resolve in the P0 spike (§4.1) |
| **Embedding model is effectively frozen** | A retrieval improvement needing a better embedder cannot ship | Versioned embedding namespace (§9) |
| **Grace CPU has one core of slack; ASR moved to GPU without revisiting the table** | ASR pre/post-processing is unaccounted | Re-itemize the CPU budget with ASR included, before committing to concurrency targets |
| **`sm_121` is new silicon** | Kernel maturity and library support unknown; Blackwell paths are less exercised than Hopper | The P0 spike is the mitigation — do not commit vLLM-dependent headcount before Q1 answers |
| **No capacity model for the sales conversation** | ~31 sustained conversations at 32k versus any promise of "hundreds" | Publish the context-dependent capacity table as the commercial reference |

---

## 17. Hidden bottlenecks

- **Rerank at ~180 ms on the interactive critical path**, unscheduled → give it a class and a
  batch-1 lane.
- **Batch composition** → length bucketing (§5.1).
- **The gateway is a single process** terminating mTLS for ~100 streams on 4 ARM cores — an
  unexamined serialization point and the natural home of head-of-line blocking → load-test the
  gateway independently of the GPU.
- **NVMe read bandwidth at boot** — 38 GB of weights with concurrent loads contending → model the
  boot budget and stage loads by priority.
- **Desktop vector search at scale** — brute-force exact search is right at thousands of vectors, as
  your DB decision records; a power user with 500k chunks is a different regime → define the
  crossover and the fallback before someone hits it.
- **Structured decoding CPU cost** on a box with one spare core (§5.2).

---

## 18. Hidden assumptions

| Assumption | Reality | Action |
|---|---|---|
| "The server is stateless" | Warm KV and prefix cache are session-affine state | Rename and re-derive (§2.2) |
| Arrivals are independent | Enterprise arrivals are strongly correlated | Pre-warm the burst |
| Every desktop can run the app | No minimum spec for a machine now hosting the entire data plane | Publish a minimum spec |
| One user, one device | Unaddressed | Decide: declare single-device or build sync |
| Effective prefill 50–100 TFLOPS | Unmeasured; the long-context story depends on it | P0 spike Q2 |
| Spec-decode acceptance 60–80 % | Unmeasured, and llama.cpp already failed to engage it | P0 spike Q5 |
| Users tolerate 60 s TTFT once | An untested product assumption presented as an engineering one | Test with real users before committing to 200k as a feature |
| The eval corpus represents production | 31.3 % measured on `text_reports`; real tenant documents unmeasured | Add a customer-representative corpus |

---

## 19. Future scaling risks

**Multi-Spark requires session affinity** once warm KV exists, which the current routing does not
assume. Affinity plus a single-node failure domain means losing a node loses its sessions' warm
state — acceptable, but designed rather than discovered.
**Solution:** specify affinity routing and the failover cost now, even if the second node is a year
away, because it changes the session abstraction.

**Specialization beats replication** is right, and it implies a cross-node model registry, cross-node
admission and a distributed bandwidth ledger — none of which exist. The step from one Spark to two is
larger than the document implies.
**Solution:** design the ledger as a distributable component even in the single-node build.

**Fleet management at 100+ desktops** has no plane at all, and local-first makes it the operational
centre of gravity rather than a side concern.
**Solution:** treat fleet management as a first-class product surface in the desktop architecture.

**The 128 GB ceiling is fixed** — you cannot add memory, so growth means a second machine. The
multi-node path is not a future concern; it is the only growth path.
**Solution:** validate the two-node story at design time, not when the first customer outgrows one box.

---

## 20. Implementation risks

- **Building the scheduler before the load generator** guarantees it is tuned to intuition.
  *Solution:* reverse the order; make the harness the first deliverable.
- **P0 spike answers arrive after commitments.** *Solution:* no vLLM-dependent headcount is committed
  before Q1 is answered.
- **Desktop and server teams diverge** without a written desktop architecture and a versioned
  protocol contract. *Solution:* both exist before parallel work starts.
- **The privacy guarantee erodes from inside** during the first hard support escalation.
  *Solution:* ship the sanctioned diagnostic path
  ([§23.9](spark-gpu-os.md#239-you-cannot-debug-what-you-are-not-allowed-to-see)) before beta.
- **Nobody owns the contradictions.** Three exist today — runner topology, warm-KV versus
  concurrency, and stateless versus session-affine. Each looks fine locally and fails when composed.
  *Solution:* assign a single owner for cross-document consistency.

---

## 21. Priority list

### P0 — must be resolved before implementation begins

| # | Item | Where |
|---|---|---|
| 1 | Accept int4-QAT, or stop: BF16 does not fit | [§0](#0-blocking-finding-the-bf16-premise-does-not-close) |
| 2 | Write the desktop architecture | [§2.1](#21-there-is-no-desktop-architecture-p0) |
| 3 | Resolve runner topology: multi-model process vs container-per-model | [§4.1](#41-an-unresolved-contradiction-in-the-existing-topology-p0) |
| 4 | Rename "stateless"; re-derive routing and failover | [§2.2](#22-the-server-is-not-stateless-and-the-design-has-not-admitted-it-p0) |
| 5 | Session Manager with an explicit lifecycle | [§6](#6-missing-managers) |
| 6 | Warm-KV versus concurrency: stated budget policy | [§23.1](spark-gpu-os.md#231-warm-kv-and-hundreds-of-users-are-mutually-exclusive) |
| 7 | Workload classifier plus class verification | [§2.3](#23-workload-class-is-client-declared-with-no-classifier-p0) |
| 8 | Rate limiter | [§2.4](#24-there-is-no-rate-limiter-p0) |
| 9 | Load generator and scenario runner | [§2.5](#25-there-is-no-test-or-load-generation-harness-p0) |
| 10 | Batch composition policy | [§5.1](#51-batch-composition-policy-p0) |
| 11 | Constrained decoding design | [§5.2](#52-constrained-structured-decoding-p0) |
| 12 | Anti-starvation aging | [§7](#7-missing-schedulers) |
| 13 | OOM-in-practice handler | [§10](#10-missing-failure-handling) |
| 14 | Idempotency specification | [§10](#10-missing-failure-handling) |
| 15 | Embedding model upgrade path | [§9](#9-missing-lifecycles) |
| 16 | Desktop migration, snapshot and rollback | [§9](#9-missing-lifecycles) |
| 17 | Desktop key manager | [§6](#6-missing-managers) |
| 18 | Model artifact signing | [§12](#12-missing-security) |
| 19 | MCP result caps, idempotency, description pinning | [§14](#14-missing-mcp-features) |
| 20 | Durable workflow state | [§15](#15-missing-agent-features) |
| 21 | **Failure attribution on the 59-point accuracy gap, before any retrieval work** | [§13](#13-missing-retrieval-features) |
| 22 | Fence retrieved chunks as untrusted; provenance to approval | [§12](#12-missing-security) |

### P1 — before beta

Canary evaluator · audit logger · config service · boot orchestrator · prefix-cache separation and
cache-aware routing · warm-up as a readiness gate · cancellation propagation · context and token
budget manager · defragmentation policy · retrieval, tool and ingest schedulers · OCR and embedding
cache decision · prompt-template and certificate lifecycles · partial-workflow compensation ·
circuit breakers · continuous profiling · SLOs with error budgets · fleet telemetry · authorization
model · prefix-cache salting · secrets rotation · adaptive retrieval · hallucination detection ·
retrieval eval as a merge gate · MCP capability negotiation, versioning, timeouts, egress policy and
cost accounting · agent DAG, verifier re-evaluation, tool selection, workflow budget, HITL resumption

### P2 — can be added later

Retrieval, vision and response cache decisions · backpressure signalling · model-store IO budget ·
streaming tool results · multi-LoRA

---

## 22. Remediation plan

The 22 P0 items are not a backlog to grind through — they cluster into six workstreams, four of
which can run in parallel. This is the order that unblocks the most work soonest.

```mermaid
graph TD
    W0["W0 · Decisions<br/>BF16 · topology · naming<br/>2 days, no code"]
    W1["W1 · Desktop architecture<br/>doc + migrations + keys<br/>2 weeks"]
    W2["W2 · Measurement<br/>load generator + P0 spike<br/>2 weeks"]
    W3["W3 · Answer quality<br/>failure attribution first<br/>1 day, then scoped"]
    W4["W4 · Server control plane<br/>classifier · limiter · session mgr<br/>3 weeks"]
    W5["W5 · Safety<br/>signing · fencing · idempotency<br/>1 week"]
    W0 --> W1 & W2 & W4
    W2 --> W4
    W3 -.->|"redirects scope"| W1
    W1 & W2 & W4 & W5 --> GATE{"Implementation<br/>gate"}
    W3 --> GATE
```

| Workstream | Contains | Depends on | Why this order |
|---|---|---|---|
| **W0 — Decisions** | Items 1, 3, 4 | Nothing | Three decisions, no code, two days. Every other workstream is mis-scoped until they are made. Do these this week |
| **W1 — Desktop architecture** | Items 2, 16, 17, 20 | W0 | Longest lead time and the largest unknown. Start immediately after W0; it gates all desktop work and half the agent work |
| **W2 — Measurement** | Items 9 plus the [P0 spike](spark-p0-spike.md) | W0 | The harness and the spike answer the questions that tune everything else. Building the scheduler first means tuning it blind |
| **W3 — Answer quality** | Item 21, then 15 | Nothing | **One day of failure attribution can redirect a quarter of engineering.** Highest value-per-hour item in the plan; run it now, in parallel, at negligible cost |
| **W4 — Server control plane** | Items 5, 6, 7, 8, 10, 11, 12, 13, 14 | W0, informed by W2 | The scheduler and admission work. Needs the harness to be tunable, so it follows W2's first deliverable |
| **W5 — Safety** | Items 18, 19, 22 | Nothing | Small, independent, and each is a security hole that gets harder to close later. Fit around the others |

!!! tip "If you can only do three things this week"
    1. **Settle BF16** (§0) — everything downstream is wrong if this is not accepted.
    2. **Run the failure attribution** (§13) — one day, and it likely redirects the retrieval quarter.
    3. **Start the desktop architecture** (§2.1) — longest lead time, largest gap, blocks the most.

### Exit gate for implementation start

Implementation begins when: the three W0 decisions are recorded in `docs/DECISIONS`; the desktop
architecture document exists and has been reviewed; the load generator runs the eight-user and
Monday-burst scenarios end to end; the P0 spike has answered Q1 and Q4; and the failure attribution
has been completed so that retrieval scope is set by evidence rather than by assumption.

---

## Related

- [Desktop Runtime](desktop-runtime.md) — the missing half, written in response to
  [§2.1](#21-there-is-no-desktop-architecture-p0)
- [Spark GPU OS](spark-gpu-os.md) — the serving architecture under review
- [Spark stateless compute](spark-stateless-compute.md) — component classification and port registry
- [P0 platform spike](spark-p0-spike.md) — the measurement plan that answers W2
- [Corporate RAG results](../evaluation/corporate-rag-results-2026-07-25.md) — the 31.3 % / 90.3 %
  baseline that motivates [§13](#13-missing-retrieval-features)
