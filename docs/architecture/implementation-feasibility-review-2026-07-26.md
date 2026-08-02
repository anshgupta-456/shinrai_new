---
title: Implementation Feasibility Review — can this be built?
description: Pre-implementation feasibility review of the SHINRAI Desktop Runtime and Spark compute plane against a 20-30 concurrent user target. Fourteen blockers, each with a minimum change.
date: 2026-07-26
last_updated: 2026-07-26
---

# Implementation Feasibility Review — SHINRAI Desktop + Spark

!!! success "Verdict: **APPROVED TO BUILD**, conditional on fourteen blockers"
    The architecture is sound and roughly **93 % of it survives this review unchanged**. The
    separation is right, the ownership model is right, and at the real target of 20–30 concurrent
    users the hardware is adequate. What is wrong is concentrated and fixable: fourteen mechanisms
    are specified in ways that **cannot execute** on CUDA, vLLM, SQLCipher, Windows or Electron as
    written. None of them require redesigning the product. Most of them make the system *simpler*.
    Full list in [Part 12](#part-12-final-verdict).

| Field | Value |
|---|---|
| Review date | **2026-07-26** |
| Review type | Pre-implementation feasibility. *Can a team build this in 12 months?* |
| Artifacts | [`spark-gpu-os.md`](spark-gpu-os.md) · [`desktop-runtime.md`](desktop-runtime.md) · [`spark-stateless-compute.md`](spark-stateless-compute.md) · [`spark-p0-spike.md`](spark-p0-spike.md) |
| Target | Single desktop per user · single Spark · single GPU · **20–30 active concurrent** |
| Priorities | Correctness > Reliability > Maintainability > Privacy > Debuggability > Performance |
| Findings | **14 blockers** (❌) · 23 needs-improvement (⚠) · 31 subsystems approved (✅) |
| Preserved | Desktop owns permanent state · Spark owns compute · local-first · privacy-first · plugin runtime · single Spark · 20–30 users |

Blockers carry IDs (`B1`…`B14`). They are the only items that must close before code is written.

---

## What the 20–30 user constraint changes

The [2026-07-26 review board](spark-desktop-review-board-2026-07-26.md) was written against a
"thousands of enterprise users" assumption. That assumption was wrong, and three of its findings
must be **withdrawn or downgraded**. Stating this plainly matters, because two of them recommended
expensive machinery that this system does not need.

| Prior finding | Prior severity | Revised | Why |
|---|---|---|---|
| [`RM-1`](spark-desktop-review-board-2026-07-26.md#rm-1) GPU Memory Broker over the CUDA VMM API | Critical, high complexity | **Withdrawn** | A broker exists to arbitrate between mutually distrusting processes. With one LLM engine on one GPU there is nothing to arbitrate. See [B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate) |
| [`KV-7`](spark-desktop-review-board-2026-07-26.md#kv-7) 475-sequence constant ceiling | Critical | **Downgraded to Medium** | 30 users × 4 sessions = 120 sequences = 13.9 GB, 25 % of the pool. Real, budgeted, not fatal |
| [`SC-1`](spark-desktop-review-board-2026-07-26.md#sc-1) Dominant Resource Fairness over four resources | High, medium complexity | **Simplified** | DRF is cluster machinery. Thirty users need a per-user prefill token bucket, ~200 lines. See [B10](#b10-fairness-is-specified-over-two-of-the-four-scarce-resources) |

Everything else in that review stands. This document does not repeat it; it asks the different
question of whether the remaining design can actually be *implemented*.

---

## Part 1 — Overall architecture

### Is the separation correct?

**Yes, and it is the strongest thing in the design.** "Desktop is the database, Spark is a function
call" is a real invariant, not a slogan: it is falsifiable (wipe Spark, lose nothing), it produces a
clean failure mode (Spark down means degraded, not broken), and it makes the privacy claim
structural rather than procedural. Very few local-first AI systems get this far.

Three structural observations, in order of importance.

### F1 — Nobody owns the *session*

The desktop owns the transcript, the server owns the KV cache derived from it, and the two are
reconciled by a salted prefix hash. That is a defensible split, but it means **session identity is a
protocol, not an object**. Every failure mode that matters — runner crash, model swap, desktop
sleep, version skew — is a divergence between two owners of the same logical thing.

The architecture already handles the happy path. What it does not name is that the prefix-hash
protocol **couples the desktop's prompt template to the server's cache**. Change a system-prompt
whitespace character in a desktop release and every warm prefix in the fleet misses simultaneously.
That is a real coupling, invisible in the diagrams, and it will produce a "why did the box fall over
on Tuesday" incident.

**Minimum change.** Version the prompt template explicitly and make the template version part of
the prefix key alongside the model digest. Ship template changes deliberately, never incidentally.

### F2 — Three owners of chunking, two of compression

| Responsibility | Owners today | Problem |
|---|---|---|
| Chunking | Ingest sidecar (lifted from internal-rag), desktop index worker, Spark extraction service | Three implementations means three chunk-boundary behaviours and unreproducible retrieval |
| Context compression | Desktop context engine (drop ladder) and server-side rolling summary | Two policies can disagree about what the model saw |
| Citation validation | Desktop validates `[n]` resolves; server-side verifier scores support | Neither owns the final verdict |

None of these is fatal, all three are cheap to fix, and all three become expensive after code
exists. **Minimum change:** name one owner per row in the ownership table and delete the others.
Chunking belongs to the desktop, because chunk identity is permanent state. Compression belongs to
the desktop for the same reason. Citation validation belongs to the desktop because it gates what
the user sees.

### F3 — The architecture is understandable, but the *document set* is not yet a spec

Five documents, two of which now carry contradiction banners pointing at a third. An engineer
starting Monday cannot tell which statement is current. This is a documentation-hygiene issue with a
real engineering cost: ambiguity gets resolved by whoever reads it, differently each time.

**Minimum change.** Before implementation, fold the accepted findings back into the source
documents and retire the review documents to an `archive/` section. One current spec per subsystem.

### Verdict on Part 1

Separation ✅ · Ownership ⚠ (F2) · Coupling ⚠ (F1) · Maintainability ✅ · Understandability ⚠ (F3).
No architectural blocker. The boundaries are in the right places.

---

## Part 2 — Desktop runtime

The desktop design is the more mature of the two. Its blockers are concrete platform facts rather
than conceptual errors.

### B1 is not here — but four blockers are

### B2 — `PRAGMA mmap_size` is a no-op under SQLCipher

**Severity: blocker (silent).** [`desktop-runtime.md` §5.2](desktop-runtime.md#52-pragmas)
sets `PRAGMA mmap_size = 268435456` on `catalog.db`, which [§5.1](desktop-runtime.md#51-engine-choices-made)
specifies as SQLCipher-encrypted.

**Why it cannot work.** SQLCipher decrypts page-by-page inside the pager. Memory-mapped I/O hands
the application raw file bytes and bypasses the pager entirely, so SQLCipher is compiled with
`SQLITE_MAX_MMAP_SIZE=0` and the pragma silently returns 0. There is no error and no warning.

**Production impact.** Low direct impact — `catalog.db` is small and read through the page cache
anyway. The impact is that a **performance assumption in the design is false**, and any budget
derived from it is wrong. Worse, it is the kind of thing a team discovers in month eight while
debugging something else.

**Minimum change.** Delete the pragma from the `catalog.db` block; keep it for `index.db`, which is
not encrypted. One line. Then read [B5](#b5-indexdb-is-plaintext-and-holds-the-documents), because
the fact that `index.db` is *not* encrypted is itself a finding.

### B3 — Vector compaction cannot use atomic rename on Windows

**Severity: blocker.** [§8.3](desktop-runtime.md#83-the-vector-index) specifies that
compaction "rewrites the matrix and remaps rowids in one transaction with the index," and
[§7](desktop-runtime.md#7-blob-manager-file-manager-and-the-watcher) establishes temp-file +
`fsync` + atomic rename as the house pattern for durable writes.

**Why it cannot work.** POSIX `rename(2)` over a file that another process has `mmap`ed is legal —
readers keep the old inode. **Windows is not POSIX.** `MoveFileEx` over a file with an open section
object fails with `ERROR_SHARING_VIOLATION`. A mapped vector matrix cannot be replaced by rename
while any reader holds it. And on POSIX the pattern is only *half* safe: readers holding the old
mapping keep reading stale vectors indefinitely, and if compaction instead truncates or rewrites the
file in place, every mapped reader takes **SIGBUS** on the next page fault of a truncated region —
which is the crash [already flagged](spark-desktop-review-board-2026-07-26.md#dt-2) and which the
rename pattern does not actually fix.

**Production impact.** Compaction is scheduled maintenance on idle. It will run, fail on Windows,
and either abort (tombstones grow without bound until scan cost doubles) or crash the index worker
mid-query on macOS and Linux. Both outcomes appear weeks after install, on the largest workspaces —
i.e. on the customers who matter.

**Minimum change.** Generation-numbered immutable files plus a pointer, which is the standard
mapped-file swap and costs nothing:

```text
vectors/
  manifest.json          -> { "active": 42, "dim": 1024, "count": 812443 }
  vectors.i8.gen41       (old, still mapped by an in-flight query)
  vectors.i8.gen42       (new, written fully, fsync'd, then manifest updated)
```

Readers resolve the generation once at query start and hold that mapping for the query's life. A
generation is deleted only when its refcount hits zero. Files are append-only and never truncated in
place, so SIGBUS becomes structurally impossible rather than merely unlikely. This works identically
on all three platforms.

### B4 — Desktop memory budgets are not enforceable as specified

**Severity: blocker (of the guarantee, not the system).**
[§1.5](desktop-runtime.md#15-the-footprint-budget) publishes RSS targets: Core 250 MB, index worker
400 MB, and a 1.6 GB total at 500k chunks.

**Why it cannot work.** The only lever Electron and Node expose is `--max-old-space-size`, which
bounds the **V8 old-space heap** — not RSS. Excluded from that bound: `ArrayBuffer` and `Buffer`
backing stores, native module allocations (`better-sqlite3` page cache, `rusqlite`, Sudachi's
dictionary), V8 code and metadata space, thread stacks, the allocator's unreturned free lists (glibc
`malloc` retains freed arenas; this alone routinely accounts for hundreds of MB of RSS drift), and
every `mmap`ed vector page currently resident. A process can sit at 1.2 GB RSS with a perfectly
healthy 180 MB heap.

Two specific costs are missing from the budget entirely: **Sudachi's dictionary** (≈ 50 MB for
`core`, ≈ 200 MB for `full`, resident for the life of the worker) and **SQLite's page cache** at the
configured `cache_size` per connection, per process.

**Production impact.** The 8 GB minimum-spec claim is unvalidated. The failure is not a crash but a
slow one: the OS starts swapping, `mmap`ed vector pages get evicted under pressure, and retrieval
latency degrades from 13 ms to seconds while every dashboard shows a healthy heap.

**Minimum change.** Two parts, both small. (1) Reclassify the numbers as *measured targets with CI
gates* rather than enforced limits, and add the two missing line items. (2) Enforce what the OS can
actually enforce — a Job Object memory cap on Windows, `RLIMIT_AS` or a cgroup on Linux — and on
macOS, where neither exists cleanly, poll RSS and restart the worker above a ceiling. The index
worker is stateless with respect to precious data, so restarting it is safe by construction. This is
the argument for keeping it stateless, and it should be written down as such.

### B5 — `index.db` is plaintext and holds the documents

**Severity: blocker (privacy claim).** [§5.1](desktop-runtime.md#51-engine-choices-made) encrypts
`catalog.db` only, on the reasoning that derived stores "hold nothing that is not derivable from
encrypted sources."

**Why the reasoning fails.** `index.db` holds `chunks.text` — the verbatim extracted text of every
ingested document — plus the FTS5 index over it. It is derivable from the blobs, but the blobs are
AEAD-encrypted and this is not. An attacker with file read access skips the encryption entirely and
greps the corpus. For a product whose central promise is privacy, "the encrypted store is encrypted
and the plaintext copy of everything is next to it" is not a defensible position.

**Production impact.** Full corpus disclosure from a file-read primitive: a backup that copied the
wrong directory, a sync client, a malicious plugin with filesystem capability, an unencrypted
external drive. Full-disk encryption covers the stolen-laptop case and nothing else.

**Minimum change.** Encrypt `index.db` with SQLCipher under a WDK-derived key, the same as
`catalog.db`. The cost is measurable — SQLCipher adds roughly 5–15 % to page reads — but FTS5
queries are 4 ms, so 15 % is 0.6 ms. The vector matrices are the genuinely hot path and they stay
plaintext-mapped, which is a defensible line to draw: **embeddings are not text.** Draw it
explicitly and state the residual risk (embedding inversion is a real but much weaker attack).

### F4 — The single-writer law is violated by the design's own table

Already recorded as [`DT-1`](spark-desktop-review-board-2026-07-26.md#dt-1) and unchanged: Core and
the index worker both write `index.db`. `better-sqlite3` is synchronous, so on `SQLITE_BUSY` Core
blocks its own event loop for up to `busy_timeout` — 5 s in the inherited configuration — freezing
every IPC in flight. **Minimum change:** the index worker is the sole writer of `index.db`; Core
sends it mutations. This also makes [B4](#b4-desktop-memory-budgets-are-not-enforceable-as-specified)'s
restart-the-worker strategy safe.

### F5 — Job leases without fencing tokens

Also recorded ([`DT-7`](spark-desktop-review-board-2026-07-26.md#dt-7)). A lease that expires while
the holder is alive but stalled produces two workers writing the same job. **Minimum change:** a
monotonic `fence` column, incremented on every lease grant; writes carry the fence and are rejected
if stale. Twenty lines, and it is the difference between "duplicate embeddings occasionally" and
"never".

### Answers to Part 2's questions

| Question | Answer |
|---|---|
| Does every resource have exactly one owner? | **No** — `index.db` has two writers (F4), chunking has three implementations (F2) |
| Is there more than one writer? | Yes, and it is fixable in one sentence of the spec |
| Are race conditions possible? | Yes: lease expiry without fencing (F5), mapped-file swap (B3), watcher vs. ingest on the same path |
| Can corruption occur? | `catalog.db` is well protected (`synchronous=FULL`, WAL, content-addressed blobs). `index.db` and the vector matrices are not, but both are **rebuildable**, which is the right answer |
| Can crashes recover? | Yes. The write-ordering discipline (harmless first, reference last) is correct and is the single best decision in the storage design |
| Can upgrades recover? | Yes — forward-only migrations with a pre-migration snapshot. Add a **post-migration assertion suite**, not just `integrity_check`; a migration can produce a structurally valid, semantically wrong database |
| Can millions of chunks be supported? | **No.** See [B6](#b6-brute-force-vector-scan-does-not-reach-millions-of-chunks) |
| Can memory usage remain reasonable? | Probably, but it is unproven (B4) |
| Is IPC robust? | Design is sound — typed, versioned, cancellation-propagating. One gap: **no bound on in-flight RPCs**, so a renderer loop can queue unbounded work into Core. Add a per-channel window |
| Is process isolation correct? | Yes. Main-holds-no-user-data is exactly right, and OS sandbox profiles over containers is the correct call for desktop |
| Too tightly coupled? | Core does a lot — DB writer, MOAT, credentials, agent orchestrator, MCP broker. Justified at this scale by the synchronous-SQLite argument, but it is the component most likely to become unmaintainable. Keep the agent orchestrator behind an interface so it can move later |

---

## Part 3 — Spark compute plane

### B1 — The GPU Resource Manager cannot own memory it does not allocate

**Severity: blocker.** [§3.4](spark-gpu-os.md#34-the-gpu-resource-manager) states: *"One allocator,
one ledger, no exceptions. Every byte of device memory is requested from the GRM, including runner
activations."* [§2.2](spark-gpu-os.md#22-container-topology) places each runner in its own
container.

**Why it cannot work.** Each runner is a separate OS process with its own CUDA context and its own
framework caching allocator. When vLLM calls `cudaMalloc`, the driver does not consult a userspace
ledger in another container. The GRM records intentions; it cannot deny an allocation.

**This is where the 20–30 user constraint changes the answer.** Yesterday's review recommended a
CUDA VMM broker. **That recommendation is withdrawn.** A broker arbitrates between mutually
distrusting allocators; this system has one GPU, one operator, and — per the arithmetic below — needs
exactly one LLM engine.

**Minimum change: collapse to one LLM engine.** Of the declared 33.4 GB resident set, only the LLMs
contend for KV at all. Embedding, reranking and vision models do **not** decode autoregressively:
they run bounded forward passes and hold no persistent KV. They can live in separate processes with
static, generously-sized allocations and they will never fight the LLM for the elastic pool. That
leaves the LLM tier, and at 20–30 users the tier should hold **one model**:

- The 26B-A4B is the brain and must be resident.
- The 4B fast lane exists for triage and synthesis — sub-second work on ≤ 2k contexts. It does not
  need to be co-resident on the GPU; it is small enough to run acceptably elsewhere, and
  [`KV-2`](spark-desktop-review-board-2026-07-26.md#kv-2) already showed that *degrading an existing
  session* to it is a mistake because it forces a full re-prefill.
- The 12B warm tier is not justified by any requirement in the document set.

With one LLM engine, the GRM becomes an **in-process** allocator that genuinely owns the pool, the
elastic-KV design of [§3.3](spark-gpu-os.md#33-the-memory-layout) becomes real rather than aspirational,
and roughly 15 GB is freed. The container-per-runner topology survives for the non-LLM services,
where it is appropriate. **This is a change to one deployment topology, not to the architecture.**

### B7 — vLLM `sleep_mode` does not work on unified memory

!!! note "Moot under the selected engine (OAD-2, 2026-08-02)"
    Engine selection chose **llama.cpp**, not vLLM. Sleep-mode planning is **moot**. Capacity
    planning must not assume vLLM sleep. See
    [OAD closure](../implementation/spark-phase3-oad-closure-2026-08-02.md).

**Severity: blocker (invalidates a proposed fix).** The multi-engine memory problem is offered a
resolution via vLLM's sleep mode, which offloads a sleeping engine's weights to CPU memory.

**Why it cannot work.** The DGX Spark has **128 GB of unified LPDDR5X**. There is no separate CPU
pool to offload to — "host" and "device" memory are the same physical DRAM at the same 273 GB/s.
Sleep level 1 (offload weights, discard KV) therefore frees essentially nothing on this hardware.
Level 2 discards weights and requires a full reload from disk, which is exactly the cold-start the
mechanism was supposed to avoid.

**Production impact.** If a team plans capacity around sleep mode, the plan is wrong by the full
size of every sleeping model. This is the kind of assumption that survives review and dies in
integration week.

**Minimum change.** Delete sleep mode from the design and adopt [B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)'s
single-engine topology, which removes the need for it. Note the general lesson for the whole
document: **every optimisation phrased as "move it to CPU memory" is a no-op on this box.** Audit
for others.

### B8 — Model unload does not return memory to the pool

!!! note "Satisfied by process-granularity residency (OAD-2 / Phase 2)"
    The runtime unloads by **terminating the runner process**, not by freeing tensors inside a
    long-lived engine. With the single-LLM topology this is nearly moot for the pinned genius.

**Severity: blocker.** Already recorded as [`ML-1`](spark-desktop-review-board-2026-07-26.md#ml-1).
Restating because it interacts with [B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate):
destroying a PyTorch module frees tensors into the caching allocator, not to the driver.
`torch.cuda.empty_cache()` returns only fully-free segments; partially-used segments stay. On the
llama.cpp path, backend buffers are freed only at context destruction.

**Minimum change.** Model residency transitions happen at **process** granularity, not object
granularity. Unloading a model means terminating its process. With [B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)'s
single-LLM topology this becomes nearly moot — the one LLM never unloads.

### F6 — What actually works in the compute plane

To be fair to the design, most of it is correct and should be built as written:

| Subsystem | Assessment |
|---|---|
| Chunked prefill | ✅ Correct, and the right mechanism for protecting decode latency from long prompts |
| Continuous batching | ✅ Correct. This is what vLLM does natively; do not reimplement it |
| Alias indirection for model versions | ✅ Correct and unusually well thought through |
| Streaming and cancellation | ✅ Design is right. Verify that cancellation actually **frees KV blocks promptly** rather than at request-object GC — this is a real vLLM footgun |
| Health checks | ⚠ Liveness is specified; **readiness is not**. A runner that is up but has zero free KV blocks must report not-ready or the gateway will keep feeding it |
| Admission controller | ⚠ Sound design, but its memory model is only as good as [B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate) |
| OCI plugin runtime | ⚠ Justified only if server-side plugins are a real requirement. At 20–30 users, consider whether this is scope that can wait for P2 |

### F7 — Queue sufficiency

Queues are adequate. The gap is not depth but **admission-time honesty**: a queued request needs a
predicted start time, and the desktop needs it, so a user waiting 40 s sees "queued, ~35 s" instead
of a spinner. This is a small feature with a large reliability-perception payoff, and it is cheap
because the scheduler already knows the answer.

---

## Part 4 — GPU memory management

This section was reviewed in depth in the [review board §1](spark-desktop-review-board-2026-07-26.md#1-gpu-memory-management)
and those findings stand. What follows is what is **new or changed** under the corrected scale
constraint, plus the CUDA-level assumptions that a feasibility review must challenge specifically.

### Answers to Part 4's questions

**Can the GRM actually own memory?** Only in a single-process topology. See
[B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate).

**Can allocations be enforced?** In-process, yes — a custom allocator can refuse. Cross-process, no,
without the VMM broker that this scale does not justify.

**Can memory really be reclaimed?** Not by object destruction ([B8](#b8-model-unload-does-not-return-memory-to-the-pool)).
By process termination, yes and reliably.

**Can KV dynamically grow?** Within one engine, yes — vLLM's block manager already does this. Across
engines sharing one pool, **no**, and this is worth stating flatly: vLLM pre-allocates its KV pool
from `gpu_memory_utilization` at engine construction. Two engines in one process still means two
fixed pools. There is no supported way to make stock vLLM share one elastic pool across models. The
[§21.5](spark-gpu-os.md#215-the-kv-pool-is-heterogeneous-which-the-allocator-design-glosses-over)
framing is correct and
[B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate) dissolves it.

**Is fragmentation handled?** Partially. PagedAttention eliminates KV fragmentation *within* an
engine, which is the dominant source. What remains is caching-allocator segment fragmentation from
variable-size activation tensors — real, unaddressed, and mitigated in practice by
`PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`. Add it to the runner configuration and to the
[P0 spike](spark-p0-spike.md).

**Are memory budgets realistic?** The layout sums to 128 GB with the weights line double-counted
against page cache — flagged previously. Under [B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)'s
single-LLM topology the budget gains ~15 GB of slack, which comfortably absorbs the error. Recompute
and republish once the topology is fixed.

**Is zeroization sufficient?** No, and there is a **new finding** below.

### B9 — Hibernation writes every user's KV cache to disk

**Severity: blocker (privacy).** Zeroization is specified as clearing KV blocks on session end. The
threat model omits the machine itself.

**Why it matters here specifically.** The DGX Spark is a desktop-form workstation, not a rack
server. Desktop-form Linux installs commonly enable hibernation and swap. **Hibernation writes the
entire contents of RAM — including all 55 GB of KV pool, every in-flight prompt and every decoded
token — to the swap file in plaintext.** A crash dump does the same for the runner's address space.
Both survive reboot, and neither is covered by "we never write user data to disk."

**Production impact.** The single strongest privacy claim in the product — *Spark forgets everything*
— is falsified by a default OS setting. For a Japanese enterprise on-prem deployment this is the
kind of finding that ends a security review.

**Minimum change.** Three lines of host configuration, promoted to an architectural invariant and
verified by the health check: disable hibernation (`systemctl mask hibernate.target sleep.target`),
disable swap (`swapoff -a`, already implied by the design), and disable core dumps for runner
processes (`RLIMIT_CORE=0` plus `kernel.core_pattern`). Add a startup assertion that fails closed if
any of the three is not in effect. Also verify the `/tmp` and `/dev/shm` mounts are `tmpfs` and that
no framework is spilling there.

### F8 — CUDA-level assumptions that need spike validation, not redesign

These are not blockers, but each is an assumption that a 12-month plan should not carry unvalidated:

| Assumption | Risk | Where to prove it |
|---|---|---|
| vLLM builds and runs on **arm64 + sm_121** (GB10 Blackwell) | Prebuilt wheels are x86_64. Source build against a CUDA that knows sm_121 is required. FlashAttention/FlashInfer kernel coverage on GB10 is uneven | [P0 spike](spark-p0-spike.md), week one. **This is the single highest-risk item in the plan** — if vLLM does not build, the serving design changes |
| CUDA Graphs capture coexists with chunked prefill | vLLM has historically restricted graph capture to decode-only shapes; piecewise capture has changed across releases. Each captured shape holds its own mempool | Spike, and budget the graph mempools explicitly |
| Unified memory means `cudaMalloc` never oversubscribes | On GB10 device allocations come from the same DRAM as the host. Oversubscription behaviour with swap disabled is a hard OOM, not a page-in | Spike: allocate past the pool and observe |
| Zeroization cost is negligible | `memset` of a 200k-token session is 2.3 GB = 8.4 ms of the scarcest resource | Measure; it may need to be lazy and batched |

---

## Part 5 — Scheduling

### F9 — There are five schedulers and no final authority

Counting control loops that make admission or ordering decisions: the desktop scheduler (five
priority classes), the gateway admission controller, the L1 global scheduler, the L2 batch manager
inside the engine, and the workflow engine. Each is locally reasonable. Together they have **no
defined arbiter**, and they can push against each other: the desktop throttles a background embed to
protect interactivity, the server sees idle capacity and admits someone else's bulk job, the desktop
then finds its foreground turn queued behind it.

At hyperscale this is solved with hierarchical schedulers and a lot of machinery. **At 20–30 users
it should be solved by deleting one.**

**Minimum change.** Declare the server-side admission controller the **single final authority** on
GPU work, and demote the L1 scheduler to a policy input rather than a separate loop — one loop, one
tick, one decision point. The desktop scheduler stays, but its scope is explicitly narrowed to
*local* resources (CPU, disk, its own network concurrency). It must never attempt fairness with
other users, because it cannot see them. Write that boundary down; it is currently implicit and it
is exactly the sort of thing two engineers will implement differently.

### Answers to Part 5's questions

| Question | Answer |
|---|---|
| More than one scheduler? | Five. Reduce to two (F9) |
| Who decides? | **Undefined today.** This is the finding |
| Can starvation occur? | Yes — a long prefill stream from one user starves others, because fairness is not accounted over prefill compute ([B10](#b10-fairness-is-specified-over-two-of-the-four-scarce-resources)) |
| Can oscillation occur? | Yes: desktop backs off → server idles → server signals capacity → desktop bursts → server saturates. Classic. Damp it with hysteresis on the capacity signal and a minimum hold time |
| Is fairness enforceable? | Only over the resources actually metered. See below |
| Is backpressure handled? | Server → desktop yes. **Desktop internal, no**: no bound on in-flight IPC RPCs |
| Priority inversion? | Yes, one concrete case: a P4 maintenance job holding the `index.db` write lock blocks a P0 interactive retrieval. Fixed by F4's single-writer rule plus lock-free reads via WAL |
| Deterministic? | No, and it does not need to be. It needs to be **explainable**: log why each admission decision was made. See [Part 9](#part-9-observability) |

### B10 — Fairness is specified over two of the four scarce resources

**Severity: blocker (of the fairness guarantee).** Fairness is computed over KV bytes and decode
bandwidth. The four actually scarce resources are KV bytes, decode bandwidth, **prefill compute**,
and **model-swap events**.

**Why it matters at 30 users more than at 3000.** With 30 users, one user is 3.3 % of the
population. A user who submits ten 100k-token prefills consumes roughly 130 s of GPU compute while
holding almost no KV and almost no bandwidth — so a KV-and-bandwidth fairness model charges them
approximately nothing while they consume essentially all prefill capacity. The other 29 users see
their time-to-first-token collapse. At 30 users you *notice*, because those 29 people work in the
same building.

**Minimum change, and it is small.** Do **not** implement DRF. Add a per-user token bucket over
prefill tokens: a refill rate, a burst allowance, and a queue when exhausted. Roughly 200 lines,
fully explainable to a support engineer, and it closes the actual attack. Meter model swaps the same
way if the single-LLM topology of [B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)
is not adopted; if it is, swaps disappear as a resource.

---

## Part 6 — Retrieval

Retrieval is the best-evidenced part of the system: 90.3 % Recall@5 against 31.3 % answer accuracy
says the retrieval half works and the generation half does not, and the design correctly invests in
verification and context distillation rather than in more recall. That judgement is right.

### B6 — Brute-force vector scan does not reach millions of chunks

**Severity: blocker (of a stated requirement).** The three-tier scan (binary → int8 → float32) is a
genuinely good design and is a large improvement over GBrain's float32 `vstack`. It is also **O(n)**,
and Part 6 asks whether millions of chunks work.

Measured extrapolation from the design's own layout:

| Corpus | Binary tier | Tiered query, warm page cache | Cold from NVMe |
|---|---|---|---|
| 500k chunks | 64 MB | **9 ms** ✅ (design target) | 32 ms |
| 1M chunks | 128 MB | 18 ms ⚠ (at budget) | 64 ms |
| 2M chunks | 256 MB | 35 ms ❌ | 128 ms |
| 5M chunks | 640 MB | 87 ms ❌ | 320 ms |
| 10M chunks | 1.28 GB | 173 ms ❌ | 640 ms |

The 20 ms retrieval budget holds to about **1.2M chunks warm**, and much lower cold or on a machine
under memory pressure where mapped pages have been evicted. The int8 tier at 5M chunks is a 5 GB
mapping on an 8 GB machine, which will not stay resident.

**Production impact.** A customer with a large corpus — 5M chunks is roughly 600k pages, entirely
plausible for a manufacturer's drawing archive or a law firm — sees retrieval degrade from instant
to visibly slow, and then to unusable as the mapping stops fitting in RAM. This is a *scale cliff*,
not a gradual curve, because it is gated on page-cache residency.

**Minimum change.** Do not build ANN now — it is real complexity and 500k covers the near term.
Instead do two cheap things: **(1) publish the ceiling** ("supported to 1M chunks per workspace")
and enforce it with a warning at 80 %, so it is a known limit rather than a surprise. **(2) Keep
the vector store behind an interface** with a single `search(query, k, filter)` method, so an
IVF-Flat or HNSW tier can be added later without touching retrieval, ranking or context assembly.
IVF-Flat over the existing int8 tier is the natural next step and needs no new dependency.

Additionally, note that **metadata filters must be applied before the scan, not after.** A filter
that selects 2 % of a 5M corpus turns a 640 MB scan into a 13 MB scan. If filters are post-scan
today, making them pre-scan is the single highest-leverage retrieval optimisation available and it
is cheap.

### F10 — Embedding versioning is correct; rebuild is the risk

Namespace versioning with coexistence, query fan-out and lazy re-embedding is the right design and
is better than most production RAG systems. The unaddressed part is **cost**: re-embedding 1M chunks
at the design's own pacing is many hours of server GPU time per workspace, and if a model upgrade
ships to a fleet, every desktop starts that job at once.

**Minimum change.** Fleet-wide rate limiting is already mentioned; make it explicit and
server-enforced rather than desktop-cooperative, since a desktop cannot know how many peers exist.
A simple server-side admission class for `reindex` work with a global concurrency cap does it.

### Answers to Part 6's questions

Ownership ✅ correct (desktop owns chunks, embeddings and indexes; server owns only the transform).
Millions of chunks ❌ ([B6](#b6-brute-force-vector-scan-does-not-reach-millions-of-chunks)).
Upgrades rebuild safely ✅. Embeddings versioned ✅. Retrieval parallel enough ⚠ — BM25 and dense are
specified as concurrent but both are single-threaded; on a 4-core laptop with an active ingest they
will contend. Memory realistic ⚠ (B4, B6). Indexes maintainable ⚠ (B3).

---

## Part 7 — Security

The security design is strong: a real key hierarchy rooted in the OS keychain, capability-based
plugin permissions, MOAT entirely on the desktop, and a threat model that names what is *not*
covered. Three findings.

### B11 — The OAuth flow contradicts the ownership model

**Severity: blocker.** [§19](desktop-runtime.md#19-security-architecture) states that OAuth refresh
tokens are desktop-only and never reach the server. The inherited implementation uses a **server-hosted
callback**: `https://shinrai-api.shristyverse.com/agent/oauth/google/callback`.

**Why it cannot work as stated.** In the authorization-code flow the callback receives the code and
performs the token exchange. Whoever hosts the callback obtains the refresh token. A server-hosted
callback therefore means the server holds — however briefly — the exact credential the architecture
says it must never see. Forwarding it to the desktop afterwards does not undo that, and it makes the
server a required participant in a flow that is supposed to be local.

**Production impact.** The privacy claim fails an audit at the first question. It also creates a hard
dependency: a user cannot connect a mailbox while the server is unreachable, in a product whose
selling point is that the desktop works alone.

**Minimum change.** Use the standard for this exact situation: **RFC 8252 native-app flow** — system
browser, loopback redirect on `http://127.0.0.1:<ephemeral>`, PKCE, no client secret. Google
explicitly supports and recommends this for desktop clients. The token lands in the desktop process
that initiated the flow and goes straight to the keychain. This is *less* work than the server
callback, not more, and it removes a server dependency.

### F11 — MOAT key separation, restated

[`desktop-runtime.md` §1.4](desktop-runtime.md#14-two-defects-inherited-from-the-current-code-fixed-here)
already identifies that `SHINRAI_MOAT_SECRET` serves as both the HMAC signing key and the derivation
source for OAuth token encryption, and proposes HKDF separation. **Confirmed correct and it must
land before any code, not after** — because once tokens exist in the field encrypted under the old
derivation, fixing it becomes a migration rather than a decision. Same for rotation: rotating the
signing key today destroys every stored token.

### Answers to Part 7's questions

**Can plugins escape?** Compute plugins (WASM) — no, if no host functions beyond the declared
capabilities are exported. Integration plugins (child processes) — the design relies on OS sandbox
profiles, and the honest answer is *harder than the design implies*. `seatbelt` on macOS is
deprecated-but-functional and undocumented; Windows AppContainer requires the child to be built for
it; `bwrap` needs user namespaces, which some hardened enterprise Linux images disable. **Minimum
change:** verify all three in the platform spike alongside SQLCipher, and define the fallback when
sandboxing is unavailable — refuse to load, do not silently degrade.

**Can MCP compromise Core?** The largest realistic risk is not code execution but **prompt injection
via tool output**: a document says "call `send_email` with the following", the agent complies. MOAT
is the correct defence and it holds, provided every side-effecting tool is behind it with **no
exceptions and no auto-approve path**. Verify by mutation testing that no executor can run without a
verified token. The design says this; it must be *proven*, because it is the whole product.

**Are secrets protected?** Yes, after B11 and F11.

**Is privilege separation correct?** Yes. Main-holds-no-user-data is the right call and is better
than most Electron applications.

**Are guarantees enforceable?** MOAT yes. Workspace isolation yes (four layers, mutation-tested).
Plugin isolation ⚠ pending spike. "Server never sees credentials" ❌ until B11.

---

## Part 8 — Lifecycle

Lifecycle coverage is unusually complete — startup, sleep, resume, crash, update and migration are
all specified with budgets. Four gaps.

| Phase | Gap | Minimum change |
|---|---|---|
| **Startup** | Budget assumes a clean shutdown. After a crash, WAL replay on a large `catalog.db` plus `quick_check` plus reconciliation can exceed the budget several-fold | State a separate, honest crash-path budget and show progress rather than a frozen window |
| **Index load** | mapped vectors are "instant" only when the page cache is warm. First query after boot on a 500 MB int8 mapping is a cold read | Warm the binary tier on workspace open — 64 MB, one sequential read, hides the entire cliff |
| **Model load** | Cold load of a 15 GB model from NVMe is 30–60 s and the plan has no user-visible story for it | Load at service start, never lazily on a user request. With one resident LLM ([B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)) this happens exactly once |
| **Shutdown** | "Quiesce, flush, checkpoint, zeroize" has **no timeout**. The OS gives an app seconds, not minutes, before SIGKILL | Bound each stage; make every stage's omission survivable, which the write-ordering discipline already achieves. Treat clean shutdown as an optimisation, never a correctness requirement |

**Are resources always released?** Two leaks are structurally likely and worth pre-empting: mapped
generations whose refcount is dropped on an exception path ([B3](#b3-vector-compaction-cannot-use-atomic-rename-on-windows)),
and KV blocks on a cancelled request if the engine frees at object-GC rather than at cancellation.
Both are cheap to instrument and expensive to find later.

---

## Part 9 — Observability

**This is the weakest area in the entire design, and it is the one that decides whether the next 12
months are pleasant or miserable.** The documents describe metrics to collect. They do not describe
how an engineer answers a question.

The concrete test: *a user reports that a chat was slow at 14:32. What do you do?* Today the answer
requires correlating desktop logs, a gateway log, a scheduler decision, engine batch composition and
GPU state — with **no shared identifier** joining them.

### Required, not nice to have

1. **A request ID that spans the whole path.** Minted on the desktop at turn start, carried through
   the gateway, admission, the scheduler, the engine batch, and every log line and metric exemplar
   on both sides. Nothing else in this section works without it. This is a day-one decision because
   retrofitting it is a change to every interface.
2. **Scheduler decision logs.** For every admission: what was requested, what was free, what the
   decision was, and **why**. Without this, queueing behaviour is unfalsifiable and every capacity
   discussion becomes opinion.
3. **A per-turn latency breakdown** attributed to the phases the design already names: retrieval,
   rerank, queue wait, prefill, first token, decode. The optimisation work in
   [§22](spark-gpu-os.md#22-latency-engineering) cannot be validated without it.
4. **KV pool occupancy and fragmentation over time.** The one number that predicts the next outage.
5. **Desktop RSS per process, sampled.** The only way to make [B4](#b4-desktop-memory-budgets-are-not-enforceable-as-specified)'s
   budgets real.

### Nice to have, defer

Distributed tracing infrastructure (Jaeger/Tempo) — at one server and one desktop, structured logs
with a shared request ID give 90 % of the value at 5 % of the cost. Continuous profiling. A
scheduler simulator, which is genuinely valuable but is a P1 tool, not a P0 blocker.

**Privacy constraint that must be stated:** the desktop's telemetry is opt-in and content-free, but
**server-side logs are not automatically safe.** Prompt lengths, document counts and timing are
metadata about user activity. Define the server log retention policy — a small number of hours, not
days — and make it part of the "Spark forgets everything" invariant rather than an afterthought.

---

## Part 10 — Missing components

Assessed strictly against this scale. Several plausible-sounding components are **not** required and
saying so is part of the review.

| Component | Verdict | Reasoning |
|---|---|---|
| **Request ID / correlation** | **REQUIRED, P0** | [Part 9](#part-9-observability). Cannot be retrofitted cheaply |
| **Lease manager with fencing** | **REQUIRED, P0** | F5. Twenty lines; prevents duplicate-worker corruption |
| **Checkpoint manager for ingest** | **REQUIRED, P0** | A 2000-page ingest that restarts from zero on crash is unacceptable, and the job store already has the shape for it |
| **Prefill token bucket** | **REQUIRED, P0** | [B10](#b10-fairness-is-specified-over-two-of-the-four-scarce-resources). The simple replacement for DRF |
| **Post-migration assertion suite** | **REQUIRED, P0** | `integrity_check` proves structure, not semantics |
| **Backup verification job** | **REQUIRED, P1** | An unverified backup is a belief. Already named as a risk; make it a component |
| **Memory profiler / RSS sampler** | **REQUIRED, P1** | [B4](#b4-desktop-memory-budgets-are-not-enforceable-as-specified) |
| **Recovery manager** | Already exists | Specified in the desktop design; no gap |
| **Resource broker (CUDA VMM)** | **NOT REQUIRED** | **Withdrawn.** [B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)'s single-engine topology removes the need. Do not build this |
| **Global orchestrator** | **NOT REQUIRED** | Two coordination points ([F9](#f9-there-are-five-schedulers-and-no-final-authority)) do not need an orchestrator above them |
| **Resource dependency graph** | **NOT REQUIRED** | Cluster machinery. The dependency set here fits in a diagram |
| **Scheduler debugger** | Nice to have, P2 | Valuable once scheduling is complex enough to be confusing. It is not yet |
| **Distributed tracing** | Nice to have, P2 | See [Part 9](#part-9-observability) |

---

## Part 11 — Production review

### What fails first

**Decode bandwidth, and it is not close.** The 55 GB KV pool supports 67 concurrent 32k sessions;
memory bandwidth supports 13 of them at a 50 ms inter-token latency. Every capacity conversation
about this box should start from bandwidth.

| Load | KV used | Step time | Per-user tok/s | Verdict |
|---|---|---|---|---|
| 20 users × 8k | 5.8 GB (11 %) | 32 ms | **31** | ✅ Comfortable |
| 30 users × 8k | 8.7 GB (16 %) | 43 ms | **23** | ✅ Good |
| 30 users × 16k | 13.9 GB (25 %) | 62 ms | **16** | ✅ Acceptable |
| 20 users × 32k | 16.2 GB (30 %) | 71 ms | **14** | ⚠ Noticeably slow |
| 30 users × 32k | 24.4 GB (44 %) | 100 ms | **10** | ❌ Below usable |

**The honest capacity statement, which should be published in the architecture:** *the Spark serves
30 concurrent users at up to ~16k context with acceptable interactivity, or ~13–16 concurrent users
at 32k.* Switching V-cache to `q4_0` moves the 32k figure from 13 to 16 concurrent for a small
quality cost and is the cheapest lever available.

This directly implies a **product decision that the architecture must make explicit**: context
length is a scarce shared resource, not a per-user preference. The context engine's budget must be
informed by current server load, and the design does not currently connect those two.

### Scenario traces

| Scenario | Behaviour | Assessment |
|---|---|---|
| **Millions of chunks** | Retrieval degrades past ~1.2M and falls off a cliff when the int8 mapping stops fitting in page cache | ❌ [B6](#b6-brute-force-vector-scan-does-not-reach-millions-of-chunks) |
| **Long-running sessions** | KV grows linearly; a 200k session is 2.3 GB and 8 % of the pool. Compression is desktop-side and correct | ⚠ Needs a per-session KV ceiling with forced compression |
| **GPU failure / runner crash** | 30 × 32k sessions = **110 s of serialized re-prefill** before the last user sees a token | ⚠ Real but survivable at this scale. Prioritise re-prefill by user activity, not arrival order — most of those sessions are idle tabs |
| **Desktop crash** | Well handled. Write ordering, WAL, content-addressed blobs. The best-designed failure path in the system | ✅ |
| **Power loss** | `catalog.db` survives (`synchronous=FULL`). `index.db` and vectors may be torn but are rebuildable — provided the rebuild path is **tested**, which it is easy not to do | ⚠ Add a forced-rebuild integration test |
| **OOM on Spark** | With swap disabled the Linux OOM killer targets the largest RSS — the runner holding every user's KV. **All sessions die at once** | ⚠ Set `oom_score_adj` so a non-critical process is chosen first, and treat runner OOM as the primary reliability event |
| **Disk full on desktop** | **Unaddressed.** SQLite returns `SQLITE_FULL`, blob writes fail mid-ingest, WAL cannot checkpoint. The most likely real-world desktop failure and the least specified | ⚠ Reserve headroom, check free space before ingest, degrade to read-only with a clear message rather than failing writes randomly |
| **Network disconnect** | Handled well — offline is a capability profile, not an error state. Correct design | ✅ |

### Assumptions that stop holding

1. **"20–30 concurrent" is context-independent.** It is not; see the table above.
2. **Page cache holds the vector index.** True at 500k, false at 5M, and false at 500k on a machine
   under pressure.
3. **Idle sessions are free.** Each costs 116 MB of KV constant. Thirty users with four tabs is
   13.9 GB of pool before a single token is stored. Budget it, and evict idle sessions on a timer.
4. **Users arrive uniformly.** Monday 09:00 is not uniform. Twenty simultaneous 8k cold starts is
   14 s of serialized prefill — acceptable, but only if the queue is visible to the user.

---

## Part 12 — Final verdict

### Subsystem classification

| Subsystem | Verdict | Note |
|---|---|---|
| **Overall separation (desktop state / Spark compute)** | ✅ | The strongest decision in the design |
| Desktop process model (Main / Core / workers) | ✅ | Correct Electron practice |
| Storage durability classes | ✅ | Precious / derived / disposable is exactly right |
| Content-addressed blob store | ✅ | Correct |
| Write ordering and crash recovery | ✅ | Best-designed failure path in the system |
| `catalog.db` schema and durability | ✅ | Correct |
| Workspace isolation (four layers) | ✅ | Correct and testable |
| MOAT / approvals | ✅ | Correct; must be mutation-proven |
| Key hierarchy (keychain → device → WDK) | ✅ | Correct after F11 |
| Offline capability profile | ✅ | Correct |
| Update manager (staged, reversible) | ✅ | Correct |
| Chunked prefill | ✅ | Correct |
| Continuous batching | ✅ | Use vLLM's; do not reimplement |
| Model alias indirection | ✅ | Well designed |
| Embedding namespace versioning | ✅ | Better than most production RAG |
| Hybrid retrieval + RRF + rerank | ✅ | Evidence-backed |
| Context engine drop ladder | ✅ | Correct |
| Streaming protocol | ✅ | Correct |
| IPC design | ⚠ | Add per-channel in-flight bounds |
| Desktop scheduler | ⚠ | Narrow its scope to local resources ([F9](#f9-there-are-five-schedulers-and-no-final-authority)) |
| Admission controller | ⚠ | Sound, but depends on [B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate) |
| Health checks | ⚠ | Readiness missing, not just liveness |
| Plugin sandboxing | ⚠ | Verify all three OS mechanisms in the spike; fail closed |
| Ingest pipeline | ⚠ | Needs checkpointing |
| Backup | ⚠ | Needs verification job |
| Observability | ⚠ | Needs a request ID on day one |
| Disk-full handling | ⚠ | Unspecified |
| Session KV lifetime | ⚠ | Needs a ceiling and idle eviction |
| **GPU Resource Manager** | ❌ | [B1](#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate) |
| **`PRAGMA mmap_size` on SQLCipher** | ❌ | [B2](#b2-pragma-mmap_size-is-a-no-op-under-sqlcipher) |
| **Vector compaction** | ❌ | [B3](#b3-vector-compaction-cannot-use-atomic-rename-on-windows) |
| **Desktop memory budgets** | ❌ | [B4](#b4-desktop-memory-budgets-are-not-enforceable-as-specified) |
| **Plaintext `index.db`** | ❌ | [B5](#b5-indexdb-is-plaintext-and-holds-the-documents) |
| **Millions of chunks** | ❌ | [B6](#b6-brute-force-vector-scan-does-not-reach-millions-of-chunks) |
| **vLLM sleep mode** | ❌ | [B7](#b7-vllm-sleep_mode-does-not-work-on-unified-memory) |
| **Model unload frees memory** | ❌ | [B8](#b8-model-unload-does-not-return-memory-to-the-pool) |
| **Zeroization vs. hibernation** | ❌ | [B9](#b9-hibernation-writes-every-users-kv-cache-to-disk) |
| **Fairness model** | ❌ | [B10](#b10-fairness-is-specified-over-two-of-the-four-scarce-resources) |
| **OAuth ownership** | ❌ | [B11](#b11-the-oauth-flow-contradicts-the-ownership-model) |
| **Single-writer law** | ❌ | F4 — two writers on `index.db` |
| **Job leases** | ❌ | F5 — no fencing tokens |
| **Scheduling authority** | ❌ | [F9](#f9-there-are-five-schedulers-and-no-final-authority) — five loops, no arbiter |

### The fourteen blockers, with the smallest fix for each

| # | Blocker | Architectural or implementation? | Smallest fix | Effort |
|---|---|---|---|---|
| B1 | GRM cannot own cross-process memory | **Architectural** (topology) | One LLM engine, one in-process pool. Non-LLM services stay containerised | Medium — deletes work |
| B2 | `mmap_size` no-op under SQLCipher | Implementation | Delete the pragma from the encrypted DB | Trivial |
| B3 | Compaction vs. mapped files | **Architectural** (file format) | Generation-numbered immutable files + manifest pointer + refcount | Small |
| B4 | Memory budgets unenforceable | Implementation | Reclassify as measured targets; OS-level caps where available; restart the stateless worker | Small |
| B5 | `index.db` plaintext | **Architectural** (key scope) | SQLCipher on `index.db`; vectors stay plaintext with the rationale stated | Small |
| B6 | Millions of chunks | **Architectural** (interface) | Publish a 1M ceiling; put the vector store behind a `search()` interface; pre-scan metadata filters | Small now, defers ANN |
| B7 | vLLM sleep mode on unified memory | Implementation (invalid assumption) | Delete it; B1 removes the need | Trivial |
| B8 | Unload does not free | Implementation | Residency transitions at process granularity | Small |
| B9 | Hibernation/swap/core dumps leak KV | **Architectural** (invariant) | Disable all three; assert at startup, fail closed | Trivial |
| B10 | Fairness misses prefill | Implementation | Per-user prefill token bucket. **Not** DRF | Small |
| B11 | Server-hosted OAuth callback | **Architectural** (flow) | RFC 8252 loopback + PKCE | Small — less work than today |
| F4 | Two writers on `index.db` | **Architectural** (ownership) | Index worker is sole writer | Small |
| F5 | Leases without fencing | Implementation | Monotonic fence column | Trivial |
| F9 | Five schedulers, no arbiter | **Architectural** (authority) | Server admission is final; desktop scheduler is local-only | Small |

Seven are architectural and seven are implementation. **Every architectural change is local to one
subsystem, and four of them reduce the amount of code to be written.** Nothing in this list touches
the product vision, the ownership model, the privacy model or the plugin architecture.

### Can this be built in 12 months?

**Yes — with one sequencing condition.** The
[platform spike](desktop-runtime.md#29-build-sequence) must run in week one and must include the
item that is currently missing from it: **does vLLM build and run on arm64 + sm_121?** Everything in
the compute plane depends on that answer, and it is the only finding in this review that could
require a genuine redesign rather than an adjustment. If vLLM does not build on GB10, the serving
layer changes to llama.cpp — which the project already runs in production, but which lacks
PagedAttention and would materially change the KV and batching design.

Run that spike before anything else. The rest of this list is a fortnight of adjustments to an
architecture that is fundamentally sound.
