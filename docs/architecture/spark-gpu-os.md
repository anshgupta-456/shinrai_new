---
title: SHINRAI GPU OS — Spark serving architecture
description: >-
  Production serving design for the NVIDIA DGX Spark compute plane: GPU operating
  system, PagedAttention KV management, continuous batching, hot-pluggable model
  runtime, MCP compute services, and multi-tenant scheduling — for a local-first
  architecture where the desktop owns all permanent state.
date: 2026-07-25
last_updated: 2026-07-25
---

# SHINRAI GPU OS — the Spark serving architecture

!!! abstract "What this document is"
    [Spark stateless compute](spark-stateless-compute.md) answers **what runs where**.
    This document answers **how the server works**: the GPU operating system that turns one
    DGX Spark into a multi-tenant inference platform, with a hot-pluggable model runtime and
    a hard guarantee that no user byte ever survives a request.

    Every number here is derived in [§1](#1-verdict-the-math-that-constrains-everything)
    and reproducible from the assumptions stated there.

!!! danger "Superseded in part by the 2026-07-26 review board"
    An adversarial pre-implementation review found **12 Critical defects** in this design, several
    of which invalidate guarantees stated below. Most importantly: the GPU Resource Manager of
    [§3.4](#34-the-gpu-resource-manager) **cannot enforce** the allocations it claims to own, model
    unload does **not** release all GPU memory, and prefix-cache keys omit the model digest — which
    produces silently wrong answers after any model swap. Read
    [Architecture Review Board 2026-07-26](spark-desktop-review-board-2026-07-26.md) before
    implementing anything in §3, §4, §6 or §7.

    At the corrected target of **20–30 concurrent users**, the
    [Implementation Feasibility Review](implementation-feasibility-review-2026-07-26.md) resolves
    most of that with **one topology change**: a single resident LLM engine, which makes the
    GRM's ownership claim real and dissolves the heterogeneous-KV problem of §21.5. It also
    finds that **vLLM `sleep_mode` frees nothing on unified memory** and that hibernation and
    swap must be disabled or the KV pool is written to disk in plaintext.

---

## 1. Verdict: the math that constrains everything

I ran your worst case against the hardware before designing around it. One requirement in your
brief is not achievable, and it is not the one you would expect.

### 1.1 The finding

**Your worst-case workload is comfortably servable. Your precision requirement is what is not.**

You asked for Gemma 4 26B in **BF16**, simultaneously resident with 12B, 4B, vision, OCR,
embedding, and reranking. Here is that budget against 128 GB of unified memory:

| Component | BF16 weights |
|---|---:|
| Gemma 4 26B | 52.0 GB |
| Gemma 4 12B | 24.0 GB |
| Gemma 4 4B | 8.0 GB |
| Vision 9B | 18.0 GB |
| OCR 3B | 6.0 GB |
| Embedding (bge-m3) | 1.1 GB |
| Reranker (bge-reranker-v2-m3) | 1.1 GB |
| ASR (large-v3-turbo) | 1.6 GB |
| **Total weights** | **111.9 GB** |
| Allocatable budget (after OS, CUDA runtime, safety margin) | 106.0 GB |
| **Remaining for KV cache** | **−5.9 GB** |

The weights alone overrun the box by ~6 GB. There is no KV cache, no activation workspace, and
no room for a single token of context. This configuration does not degrade under load — **it
fails to start.**

### 1.2 The same workload, quantized

Now the recommended residency plan, using the QAT int4 weights your stack already ships:

| Component | Tier | Weights |
|---|---|---:|
| Gemma 4 26B-A4B int4 (QAT) | pinned | 15.0 GB |
| Vision projector (`mmproj`) | pinned | 1.0 GB |
| Gemma 4 4B int4 | pinned | 2.5 GB |
| Embedding bge-m3 Q8 | pinned | 0.7 GB |
| Reranker bge-reranker-v2-m3 FP16 | pinned | 1.2 GB |
| Gemma 4 12B int4 | warm | 7.0 GB |
| OCR 3B int8 | warm | 3.5 GB |
| ASR turbo int8 | warm | 1.6 GB |
| Vision 9B int4 | on-demand | 5.5 GB |
| **Total weights** | | **38.0 GB** |
| Activation / prefill workspace | | 10.0 GB |
| Runner overhead | | 3.0 GB |
| **KV cache pool** | | **55.0 GB** |

That KV pool holds roughly **2.4 million tokens**. Your eight-user worst case
(200k + 100k + 50k + ~32k agent context) needs **382k tokens ≈ 9.2 GB — 17 % of the pool.**
Both figures come from the solved iSWA cache model in [§3.1](#31-what-kv-cache-is-and-where-it-lives-on-gb10),
which is calibrated against the one live measurement your repo records.

!!! success "The verdict"
    **Quantize the 26B and your worst case fits with 3× headroom. Insist on BF16 and nothing runs.**
    Everything else in this document assumes the quantized plan. This is the single highest-leverage
    decision in the design, and it is not close.

### 1.3 Why BF16 buys you nothing here

The instinct that BF16 means "full quality" is worth challenging on this specific hardware:

- **Your stack already runs QAT int4 in production** and the recorded quality bar — JA keigo depth,
  grounded contract Q&A, grading nuance — was measured *on that quantization*, not on BF16.
  Quantization-aware training is not post-hoc rounding; the quality delta on Gemma-class QAT
  weights is small and already accepted in your own evaluations.
- **Decode on Spark is memory-bandwidth-bound, not compute-bound.** At 273 GB/s, BF16 weights are
  read at 4× the byte cost of int4 for the same arithmetic. BF16 makes every token *slower*.
- Spark's ~1 PFLOP figure is **FP4**. Running BF16 forfeits most of the accelerator's design point.

BF16 costs you 4× the memory, ~4× the decode bandwidth, and the FP4 tensor path, in exchange for a
quality difference your own evals have not shown. Keep BF16 as an **offline evaluation profile**
loaded on demand, never as a resident serving tier.

### 1.4 The bandwidth ceiling, and the one flag that must never change

Decode speed is `bytes_read_per_step ÷ 273 GB/s`:

| Configuration | Bytes/step | Decode steps/s |
|---|---:|---:|
| 26B-A4B int4, batch 1 (~4B active) | 2.2 GB | ~124 |
| 26B-A4B int4, large batch (expert union → all weights) | 15.0 GB | ~18 |
| 12B int4 | 7.0 GB | ~39 |
| 4B int4 | 2.5 GB | ~109 |

!!! danger "MoE batching does not scale the way dense batching does"
    At batch 1 the MoE reads only its ~4B active parameters. As batch size grows, different tokens
    route to different experts and the **union approaches the full weight set** — by batch ~32 you
    are paying dense-26B bandwidth. Aggregate throughput still improves (one 15 GB read serves the
    whole batch), but **per-stream latency degrades sharply with batch size** in a way dense models
    do not exhibit. The scheduler in [§6](#6-scheduler-hierarchical-two-level) must treat
    MoE batch width as a latency control, not just a throughput knob.

The second hard constraint is attention. For a 200k-token sequence, KV read per decode step:

| Attention mode | KV footprint | KV bytes/step | Time/step |
|---|---:|---:|---:|
| **iSWA** (Gemma 4 default, ~10 of 62 layers global) | 4.47 GB | 4.47 GB | **16.4 ms** |
| `--swa-full` (every layer global) | 27.0 GB | 27.0 GB | **98.8 ms** |

Your `deploy/llm-stack/docker-compose.yml` already carries the note *"NEVER pass `--swa-full`
(defeats Gemma-4 iSWA KV economics — the most expensive wrong flag)"*. That doctrine is **6.0×** on
step time and **6.0× on memory** — one 200k user under `--swa-full` would consume half the entire KV
pool by themselves — and it is the only reason 200k context is viable on a 273 GB/s machine. Carry it into the Spark
runtime as an **enforced invariant**, not a comment — the Model Manager must refuse to load any
profile that sets it.

### 1.5 Capacity envelope: what "hundreds of users" means

"Concurrent" needs three separate definitions, because they differ by two orders of magnitude:

**Every one of these numbers depends on context length**, which is the variable most capacity claims
quietly omit. With the corrected KV model:

| Definition | 8k context | 32k context | 100k context | 200k context |
|---|---:|---:|---:|---:|
| **Connected sessions** (open channel, no KV) | 1000+ | 1000+ | 1000+ | 1000+ |
| **Live sessions holding KV** (pool-limited) | 189 | **67** | 23 | 12 |
| **Concurrent decoders** at 50 ms ITL | 36 | **13** | 4 | 2 |
| **Aggregate throughput** | 720 tok/s | 260 tok/s | 80 tok/s | 40 tok/s |
| **Conversations sustained** at 60 s think time, 500-token answers | ~86 | **~31** | ~10 | ~5 |

The bolded 32k column is the realistic operating point for grounded enterprise chat with a few turns
of history, and it is where the honest answer diverges most from the marketing one: **roughly 30
sustained conversations, not hundreds.** The 8k column reaches ~86, and only a workload dominated by
short fast-lane calls approaches "hundreds".

!!! warning "Hundreds of *registered* users, yes. Hundreds of *simultaneous grounded conversations*, no."
    A single 200k-context user consumes **4.47 GB of memory bandwidth per decode step**. Two of them
    take ~33 ms of a 50 ms step on attention alone, before a single weight is read. This is why
    [§7](#7-queues-and-admission-control) admits work by **bandwidth cost**, not by request count —
    the design decision that most distinguishes this architecture from a generic queue-and-batch
    server. It is also why [§23.1](#231-warm-kv-and-hundreds-of-users-are-mutually-exclusive)
    exists: the warm-KV strategy that makes long context affordable *competes for the same pool*
    that concurrency needs.

### 1.6 The five decisions that follow

1. **Quantized tiered residency, never BF16 serving** ([§4](#4-model-residency-and-the-plugin-runtime)).
2. **One elastic KV pool shared by all models**, not per-model static partitions ([§3](#3-kv-cache-architecture)).
3. **Bandwidth-aware admission control** — the scarce resource is GB/s, not GPU % ([§7](#7-queues-and-admission-control)).
4. **Chunked prefill is mandatory**, because a 200k prefill is 50–100 s of GPU that would otherwise
   head-of-line block every other user ([§5](#5-continuous-batching-prefill-and-decode)).
5. **Model plugins as OCI artifacts with a declared ABI**, so adding a model is a manifest drop,
   not a redeploy ([§4.4](#44-the-model-plugin-abi)).

---

## 2. Deliverable index

Your brief listed 15 design areas and 26 required outputs. Map:

| # | Requested output | Location |
|---|---|---|
| 1 | Complete architecture diagram | [§2.1](#21-system-architecture) |
| 2 | Container diagram | [§2.2](#22-container-topology) |
| 3 | GPU architecture diagram | [§3.1](#31-what-kv-cache-is-and-where-it-lives-on-gb10) |
| 4 | Scheduler diagram | [§6.2](#62-the-scheduling-loop) |
| 5 | Model lifecycle diagram | [§4.2](#42-the-residency-state-machine) |
| 6 | KV cache architecture diagram | [§3.2](#32-pagedattention-block-tables-and-the-allocator) |
| 7 | MCP architecture diagram | [§9.1](#91-the-three-plane-mcp-model) |
| 8 | Multi-user sequence diagram | [§8.1](#81-eight-users-one-gpu-the-worst-case-traced) |
| 9 | Memory layout diagram | [§3.3](#33-the-memory-layout) |
| 10 | Request lifecycle diagram | [§8.2](#82-request-lifecycle) |
| 11 | Context lifecycle diagram | [§8.3](#83-context-lifecycle-the-privacy-critical-path) |
| 12 | Component ownership table | [§14.1](#141-component-ownership) |
| 13 | Memory ownership table | [§14.2](#142-memory-ownership) |
| 14 | Server responsibility table | [§14.3](#143-server-responsibilities) |
| 15 | Desktop responsibility table | [§14.4](#144-desktop-responsibilities) |
| 16 | Complete request flow | [§8.2](#82-request-lifecycle) |
| 17 | Complete chat flow | [§10.1](#101-chat-with-grounding) |
| 18 | Complete OCR flow | [§10.2](#102-ocr-ingest) |
| 19 | Complete Vision flow | [§10.3](#103-vision) |
| 20 | Complete Agent workflow | [§10.4](#104-agent-workflow) |
| 21 | Model Manager design | [§4](#4-model-residency-and-the-plugin-runtime) |
| 22 | Scheduler design | [§6](#6-scheduler-hierarchical-two-level) |
| 23 | GPU Resource Manager design | [§3.4](#34-the-gpu-resource-manager) |
| 24 | KV Cache Manager design | [§3](#3-kv-cache-architecture) |
| 25 | Risks, bottlenecks, failure scenarios | [§15](#15-risks-bottlenecks-and-failure-modes) |
| 26 | Improvements over Cursor / Claude Code / Shinrai | [§16](#16-what-this-beats-and-where-it-loses) |

Design areas 1–15 from your brief map to: GPU OS [§2.3](#23-the-gpu-os-control-plane) ·
residency [§4](#4-model-residency-and-the-plugin-runtime) · KV [§3](#3-kv-cache-architecture) ·
multi-user [§8](#8-multi-tenancy) · memory [§3.3](#33-the-memory-layout) ·
batching [§5](#5-continuous-batching-prefill-and-decode) · scheduler [§6](#6-scheduler-hierarchical-two-level) ·
queues [§7](#7-queues-and-admission-control) · MCP [§9](#9-mcp-architecture) ·
agent [§11](#11-agent-runtime) · communication [§12](#12-communication) ·
retrieval [§13](#13-retrieval-fixing-the-quality-problem) · security [§17](#17-security) ·
scale [§18](#18-scaling-beyond-one-spark) · monitoring [§19](#19-monitoring).

Three sections go beyond the brief and should be read before implementation.
**[§21](#21-design-review-known-gaps-and-open-problems)** is an adversarial review including two
corrections to my own numbers. **[§22](#22-latency-engineering)** treats latency as a first-class
concern per workload regime rather than as a by-product of scheduling.
**[§23](#23-worst-case-scenarios)** traces specific bad days end to end and finds four problems the
design does not currently survive — including a direct contradiction between warm-KV retention and
the concurrency target.

---

### 2.1 System architecture

```mermaid
graph TB
    subgraph DESKTOP["DESKTOP — source of truth, owns all permanent state"]
        UI["Cockpit UI<br/>chat · files · approvals"]
        STORE[("SQLite<br/>chats · files · approvals<br/>settings · metadata")]
        VDB[("Local vector DB<br/>embeddings + BM25")]
        WATCH["File watcher<br/>+ ingest scheduler"]
        RET["Local retrieval<br/>BM25 · dense · RRF"]
        SIGN["MOAT signer<br/>HMAC key never leaves"]
        LMCP["Local MCP servers<br/>fs · git · shell"]
        CTX["Context assembler"]
    end

    subgraph EDGE["SPARK EDGE"]
        GW["Compute Gateway<br/>mTLS · authn · quota · audit"]
    end

    subgraph CTRL["GPU OS — control plane"]
        ADM["Admission Controller"]
        SCHED["Global Scheduler"]
        MM["Model Manager"]
        GRM["GPU Resource Manager"]
        KVM["KV Cache Manager"]
        SESS["Ephemeral Session Manager"]
        HM["Health Manager"]
    end

    subgraph DATA["GPU OS — data plane, stateless runners"]
        R26["Runner: 26B-A4B int4"]
        R12["Runner: 12B int4"]
        R4["Runner: 4B int4"]
        REMB["Runner: embed"]
        RRR["Runner: rerank"]
        ROCR["Runner: OCR"]
        RVIS["Runner: vision"]
        RASR["Runner: ASR"]
    end

    subgraph POOL["Unified memory 128 GB"]
        W["Model weights 38 GB"]
        KVP["Elastic KV pool 55 GB"]
        ACT["Activations 10 GB"]
    end

    UI --> CTX
    WATCH --> VDB
    RET --> CTX
    STORE --> CTX
    CTX -->|"only the tokens needed"| GW
    GW --> ADM --> SCHED
    SCHED --> R26 & R12 & R4 & REMB & RRR & ROCR & RVIS & RASR
    MM --> DATA
    GRM --> POOL
    KVM --> KVP
    SESS -.->|"TTL expiry"| KVM
    HM -.-> DATA
    R26 -->|"SSE tokens"| GW
    GW -->|"unsigned ActionIntent"| SIGN
    SIGN --> STORE
    LMCP --> CTX

    classDef local fill:#e3f2fd,stroke:#1565c0
    classDef server fill:#fff3e0,stroke:#e65100
    class UI,STORE,VDB,WATCH,RET,SIGN,LMCP,CTX local
    class GW,ADM,SCHED,MM,GRM,KVM,SESS,HM server
```

The single most important property of this diagram: **every arrow crossing into Spark carries
tokens for one request, and every arrow leaving carries tokens back.** Nothing crossing that
boundary is addressable later. There is no `GET /documents/:id` on the server because there is no
document on the server.

### 2.2 Container topology

Everything on Spark is a container. The control plane is one process group; each model is an
independently replaceable runner.

```mermaid
graph TB
    subgraph HOST["DGX Spark · Ubuntu arm64 · GB10"]
        subgraph SYS["System containers — persistent, no user data"]
            GWC["shinrai-gateway<br/>:8443 mTLS"]
            GPUOS["shinrai-gpu-os<br/>control plane :9500"]
            REG["shinrai-model-registry<br/>:9510"]
            OBS["prometheus + grafana + tempo<br/>:9090 :3000 :4317"]
        end

        subgraph RUNNERS["Model runner containers — hot-pluggable"]
            direction LR
            A["runner-gemma26b<br/>vLLM · plugin ABI v1"]
            B["runner-gemma12b<br/>vLLM"]
            C["runner-gemma4b<br/>vLLM"]
            D["runner-embed<br/>llama.cpp"]
            E["runner-rerank<br/>llama.cpp"]
            F["runner-ocr<br/>PyTorch"]
            G["runner-vision<br/>vLLM"]
            H["runner-asr<br/>CTranslate2"]
        end

        subgraph MCPC["MCP compute containers — stateless tools"]
            M1["mcp-doc-parse"]
            M2["mcp-cad"]
            M3["mcp-websearch"]
        end

        VOL1[("/models :ro<br/>weights + manifests<br/>ONLY persistent volume")]
        VOL2[("tmpfs /scratch<br/>RAM-backed, wiped")]
    end

    GWC --> GPUOS
    GPUOS --> RUNNERS
    GPUOS --> MCPC
    REG --> GPUOS
    RUNNERS -.->|"read-only"| VOL1
    RUNNERS -.-> VOL2
    MCPC -.-> VOL2
    RUNNERS -.->|"/metrics"| OBS
```

Non-negotiable container contract for every runner and MCP container:

| Property | Setting | Why |
|---|---|---|
| Root filesystem | `read_only: true` | A stateless service that cannot write cannot leak |
| Scratch space | `tmpfs` with `size` cap, `noexec` | RAM-backed; vanishes on restart, never hits disk |
| Model volume | `/models:ro` | The only persistent mount, and it holds no user data |
| Network | internal bridge only; no egress | A compromised runner cannot exfiltrate |
| User | non-root, `no-new-privileges` | Standard hardening |
| Secrets | none — **no `MOAT_SECRET`** | The signer lives on the desktop ([§17.4](#174-the-moat-under-local-first)) |
| Capabilities | `cap_drop: ALL` | |

!!! note "Why not Kubernetes"
    On a single node, Kubernetes adds a control plane that costs ~2–4 GB and a scheduler that
    cannot see what actually matters here — GPU memory-bandwidth pressure and KV pool occupancy.
    The GPU OS *is* your scheduler, and it schedules a resource k8s has no concept of. Use plain
    Compose plus systemd on one Spark; revisit k8s only at [§18](#18-scaling-beyond-one-spark)
    when you have a fleet, and even then run the GPU OS as the second-level scheduler beneath it.

### 2.3 The GPU OS control plane

Nine components, one process, one shared memory model. Co-locating them is deliberate: a scheduling
decision needs the KV pool state, model residency, and bandwidth ledger to be **consistent at the
same instant**. Splitting them into microservices would mean scheduling on stale state, which at a
5 ms decode-step granularity is the difference between a working batch and an OOM.

| Component | Owns | Never does |
|---|---|---|
| **GPU Resource Manager** | The single allocator for all device memory; the bandwidth ledger; fragmentation accounting | Decide *which* request runs |
| **Model Manager** | Residency tiers, load/unload, plugin discovery, weight mmap, warm pools | Touch request data |
| **Admission Controller** | Accept / queue / shed / degrade, based on projected memory **and** bandwidth cost | Reorder admitted work |
| **Global Scheduler** | Cross-model arbitration, fair share, priority, preemption | Form the actual batch |
| **Per-runner Batch Manager** | Continuous batching, chunked prefill, CUDA graph replay | Cross-model decisions |
| **KV Cache Manager** | Block allocation, block tables, prefix dedup, eviction, defragmentation | Persist anything |
| **Session Manager** | Ephemeral handles, TTL, cancellation fan-out, zeroization | Store history |
| **Queue Manager** | Per-class queues, backpressure, deadline tracking | Admission policy |
| **Health Manager** | Liveness, readiness, OOM recovery, runner restart, circuit breaking | Serve requests |

```mermaid
sequenceDiagram
    participant C as Desktop
    participant GW as Gateway
    participant AC as Admission
    participant QM as Queue Mgr
    participant S as Scheduler
    participant MM as Model Mgr
    participant KV as KV Mgr
    participant R as Runner

    C->>GW: request + token budget + model choice
    GW->>AC: authenticated ComputeRequest
    AC->>MM: is model resident?
    MM-->>AC: WARM, load ETA 4s
    AC->>KV: reserve 200k tokens = 9.6 GB?
    KV-->>AC: OK, pool at 17%
    AC->>AC: bandwidth ledger: 4.47 GB/step admissible?
    AC-->>GW: ADMITTED, class=long_context
    AC->>QM: enqueue
    S->>QM: dequeue by fair-share deficit
    S->>MM: ensure ACTIVE
    MM->>R: weights already mmap'd, promote
    S->>R: dispatch with KV block table
    loop chunked prefill, 2048 tokens per step
        R->>KV: allocate blocks
        R-->>GW: progress ping
    end
    loop decode
        R-->>GW: token
        GW-->>C: SSE token
    end
    R->>KV: release blocks
    KV->>KV: zeroize + return to pool
    Note over C,R: server retains nothing
```

**Lifecycle contract.** Every request passes through exactly these states, and the terminal
states all release memory:

`RECEIVED → AUTHENTICATED → ADMITTED | SHED → QUEUED → SCHEDULED → PREFILL → DECODE → COMPLETE | CANCELLED | FAILED | TIMEOUT`

Any terminal state triggers the same teardown path: block release, zeroization, session handle
invalidation, metric emission. There is no code path that reaches a terminal state without
releasing KV — this is enforced by making the block handle a scope-guard type in the runner, not
by discipline.

---

## 3. KV cache architecture

This is the heart of the system. On a bandwidth-limited box with 128 GB shared between weights and
context, KV management *is* the architecture.

### 3.1 What KV cache is, and where it lives on GB10

During generation, each attention layer projects every token into a key and a value vector. Those
are needed again for every subsequent token, so recomputing them each step would make generation
quadratic. The KV cache stores them, trading memory for compute — turning per-token cost from
O(n²) into O(n).

**Under iSWA the cache cost is not linear in context, and treating it as linear is the mistake
most capacity plans make.** Gemma 4 interleaves ~52 sliding-window layers (window 1024) with ~10
global layers. Only the global layers grow with conversation length; the local layers hold a fixed
window no matter how long the conversation gets. The cache therefore has a **linear term and a
constant term**:

```text
kv_bytes(n, seq) = n × g  +  C

  g = 2 × n_global_layers × n_kv_heads × head_dim × bytes_per_element   # per token
  C = 2 × n_local_layers  × n_kv_heads × head_dim × bytes_per_element × window
                                                                        # per SEQUENCE, constant
```

`docs/DESIGN-V2-SYNTHESIS.md` §2.1 records the one live measurement that pins this down:
**14.44 GB of q4_0 weights and 3.3 GB of KV at `-c 131072 -np 4 -ctk q8_0 -ctv q8_0`**, measured
2026-06-07. Solving the model against that anchor gives an exact fit at `n_kv_heads = 8`
(computed 3.32 GB vs 3.30 GB measured — a 0.6 % residual, which is allocator rounding):

| Parameter | Solved value |
|---|---:|
| `g` — linear, per token | **21,760 B** |
| `C` — constant, per sequence | **115.9 MB** |
| Implied `n_kv_heads` | 8 (head_dim 128) |

The consequence is that **bytes-per-token falls as context grows**, because the fixed 116 MB
amortizes:

| Context | KV per sequence | Effective B/token |
|---:|---:|---:|
| 8k | 0.29 GB | 35,900 |
| 32k | 0.83 GB | 25,300 |
| 100k | 2.29 GB | 22,900 |
| 200k | 4.47 GB | 22,300 |
| 256k | 5.82 GB | 22,200 |

!!! warning "Correction to an earlier revision of this document"
    A previous draft quoted a flat **48 KB per token**, derived by subtracting weights from a
    `docker-compose.yml` *comment* rather than from the measured ledger. That figure was
    **2.1–2.2× too pessimistic**, and being flat, it was wrong in the wrong direction at both ends:
    it over-charged long contexts and under-charged short ones. Every capacity number downstream —
    pool tokens, worst-case occupancy, admission pricing — has been recomputed. Short sessions are
    *more* expensive per token than assumed; long ones are much cheaper. `C` is also why a
    thousand idle 500-token sessions are not free: each one costs 116 MB the moment it holds a
    slot, which is an argument for evicting on *sequence count*, not only on token count.

Switching V to `q4_0` (`-ctv q4_0`) cuts `g` by a further 24 %, to 16,640 B/token. That is a real
knob, and [§22.2](#222-the-highest-leverage-latency-knob-is-kv-quantization) explains why it buys
speed as well as space.

**GB10 changes one thing profoundly.** On a discrete GPU, "offload KV to host memory" means a PCIe
round trip — typically 32–64 GB/s and a copy engine bottleneck. On Grace-Blackwell the CPU and GPU
share **one coherent 128 GB pool**. Demoting a cold KV block to "host" memory is a page-table
operation, not a copy.

```mermaid
graph LR
    subgraph GB10["GB10 Superchip — 128 GB coherent unified LPDDR5X @ 273 GB/s"]
        subgraph GPUSIDE["Blackwell GPU access"]
            HOT["HOT KV<br/>active sequences<br/>~40 GB"]
            WT["Model weights<br/>38 GB"]
            ACT["Activations<br/>10 GB"]
        end
        subgraph CPUSIDE["Grace CPU access"]
            WARM["WARM KV<br/>paused sessions<br/>~15 GB"]
            OS["OS + page cache<br/>10 GB"]
        end
        NVL["NVLink-C2C coherent fabric<br/>no PCIe hop · no copy engine"]
    end
    HOT <-->|"page remap, not memcpy"| NVL
    NVL <--> WARM
```

!!! tip "The Spark-specific advantage worth exploiting"
    Because demotion is nearly free, SHINRAI can keep **paused conversations' KV resident in the
    warm tier** instead of discarding it. A user who steps away for two minutes and returns gets a
    *cache hit* on their entire 200k context rather than a 50–100 second re-prefill. On a discrete-GPU
    deployment this optimization is not worth the PCIe cost; here it is close to free and it is one
    of the largest wins available. It is also privacy-safe: warm KV is still RAM, still TTL-bound,
    still zeroized, still never written to disk.

### 3.2 PagedAttention, block tables, and the allocator

!!! danger "Superseded for the selected engine (OAD-2, 2026-08-02)"
    This section describes **PagedAttention / block tables** as if they were the serving
    allocator. The Phase 0 engine decision selected **llama.cpp**, which has **no paged KV**.
    The live runtime uses a **slot model** — see
    [Phase 2 Baseline §1](spark-phase2-baseline-2026-07-29.md).
    **Do not implement this section as written.** Ownership, scheduler, multi-tenancy, MCP and
    retrieval sections elsewhere in this document remain authoritative and engine-independent.
    Ruling: [OAD closure](../implementation/spark-phase3-oad-closure-2026-08-02.md).

**The problem vLLM solved.** Naive serving allocates a contiguous buffer per sequence sized to the
*maximum* possible length. A user who might reach 200k gets 9.6 GB reserved even while their
conversation is 500 tokens long. Across users this wastes 60–80 % of KV memory to internal
fragmentation, and contiguity requirements cause allocation failures even when total free memory is
ample — classic external fragmentation.

**PagedAttention** applies virtual memory to KV. The cache is divided into fixed **blocks**
(typically 16 tokens). A sequence owns a **block table** — an indirection array mapping logical
block *i* to an arbitrary physical block. Blocks need not be contiguous, so:

- Allocation is **on demand** — a 500-token conversation holds 32 blocks, not 12,500.
- **Zero external fragmentation** — any free block satisfies any request.
- Internal waste is bounded by **one partial block per sequence** (≤ 16 tokens ≈ 768 KB).
- **Copy-on-write sharing** — sequences with identical prefixes share physical blocks with a
  refcount, and only diverge on write.

```mermaid
graph TB
    subgraph LOGICAL["Logical view — what each sequence believes it has"]
        SA["Seq A · 200k tokens<br/>blocks 0..12499"]
        SB["Seq B · 100k tokens<br/>blocks 0..6249"]
        SC["Seq C · 50k tokens<br/>blocks 0..3124"]
    end
    subgraph BT["Block tables — per-sequence indirection"]
        TA["A: [7, 91, 12, 400, ...]"]
        TB["B: [7, 91, 55, 88, ...]"]
        TC["C: [23, 6, 77, ...]"]
    end
    subgraph PHYS["Physical block pool — 55 GB · 16 tokens/block"]
        P1["blk 7<br/>SHARED refcount=2"]
        P2["blk 91<br/>SHARED refcount=2"]
        P3["blk 12"]
        P4["blk 55"]
        P5["blk 23"]
        FREE["free list<br/>~66% available"]
    end
    SA --> TA
    SB --> TB
    SC --> TC
    TA --> P1 & P2 & P3
    TB --> P1 & P2 & P4
    TC --> P5
    PHYS -.-> FREE
```

Blocks 7 and 91 are the **shared system prompt and persona** — identical across A and B, stored
once. In SHINRAI this matters more than in a generic deployment: every corporate turn carries the
same persona plus the same tool schemas, often 2–4k tokens. Deduplicating that across 100 sessions
saves ~20 GB of what would otherwise be redundant KV.

### 3.3 The memory layout

```mermaid
graph TB
    subgraph T["128 GB unified — static reservations, elastic middle"]
        A["Host OS + Grace + page cache · 10 GB · FIXED"]
        B["CUDA context, cuBLAS workspaces, fragmentation headroom · 6 GB · FIXED"]
        C["Safety margin — never allocated · 6 GB · FIXED"]
        D["Model weights · 38 GB · SEMI-ELASTIC, Model Manager owns"]
        E["Activations and prefill workspace · 10 GB · ELASTIC, high-water bounded"]
        F["KV POOL · 55 GB · FULLY ELASTIC, grows into freed weight space"]
        G["Runner process overhead · 3 GB"]
    end
```

| Region | Size | Elasticity | Owner |
|---|---:|---|---|
| Host OS + page cache | 10 GB | Fixed | Kernel |
| CUDA runtime + workspaces | 6 GB | Fixed | Driver |
| Safety margin | 6 GB | **Never allocated** | GRM |
| Model weights | 38 GB | Shrinks when models evict | Model Manager |
| Activations | 10 GB | Bounded by max chunked-prefill width | Runners |
| Runner overhead | 3 GB | Fixed per runner count | Health Manager |
| **KV pool** | **55 GB** | **Absorbs all freed space** | KV Manager |

**Why fixed partitioning is the wrong answer**, concretely for your workload. If you gave each model
a static KV partition — say 20 GB to the 26B, 15 GB to the 12B, 10 GB to the 4B — then at 3 a.m.
when only one user is running a 26B session, 25 GB sits idle and that user is capped at ~416k
tokens despite 55 GB being free. Worse, the failure is *silent*: the system reports plenty of free
memory while rejecting the request. Static partitioning optimizes for isolation you do not need
(these are your own users, not hostile tenants) at the cost of utilization you very much do need on
a single box.

The elastic design instead enforces **per-tenant quotas as accounting limits, not as reserved
memory** — logical caps checked at admission, drawn from one physical pool.

!!! warning "The one thing vLLM will fight you on"
    vLLM pre-allocates its KV pool at startup from `gpu_memory_utilization` and does not share it
    across engine instances. Running three vLLM engines *is* static partitioning, exactly what we
    just argued against. Resolutions, in order of preference: **(a)** run one engine for the
    primary model and use `sleep_mode` to park secondary models' weights while returning their KV
    to the pool; **(b)** drive all three from a single custom allocator via vLLM's pluggable block
    manager; **(c)** accept partitioning for the 4B only, whose KV footprint is small enough that
    the waste is bounded. Start with (a) — it is available today and gets ~90 % of the benefit.

### 3.4 The GPU Resource Manager

One allocator, one ledger, no exceptions. Every byte of device memory is requested from the GRM,
including runner activations. This exists so that a single component can answer "will this admission
cause an OOM in 200 ms?" — a question that is unanswerable if allocation is distributed.

The GRM tracks two ledgers, and the second is the one most designs omit:

| Ledger | Unit | Purpose |
|---|---|---|
| **Capacity** | bytes | Prevents OOM |
| **Bandwidth** | GB per decode step | Prevents latency collapse |

The bandwidth ledger is what makes this design work under your worst case. Capacity says the eight
users fit in 17 % of the pool — true, and irrelevant to whether they *feel* fast. Bandwidth says
User A's 200k sequence must re-read **4.47 GB of KV on every single decode step**, against a
273 GB/s budget. That is 16 ms of the step, for one user, before any weight read.

Working the whole ledger out makes the real constraint obvious:

| Concurrent mix | KV read/step | + weights (~3 GB) | Step time | Steps/s |
|---|---:|---:|---:|---:|
| 16 × 8k | 4.71 GB | 7.71 GB | 28 ms | 35 |
| 8 × 32k | 6.63 GB | 9.63 GB | 35 ms | 28 |
| Worst case (382k over 8) | 9.24 GB | 12.24 GB | 45 ms | 22 |
| 4 × 200k | 17.9 GB | 20.9 GB | 77 ms | 13 |

!!! danger "The finding that should reshape your intuition"
    **At long context, decode is dominated by KV traffic, not weight traffic.** The MoE's ~3 GB of
    active weights per step is the *smaller* half of the bill once sequences pass ~30k tokens. This
    inverts the usual mental model, where weight streaming is the villain and the fix is a smaller
    model. Here, switching to a smaller model barely helps a long-context user — their step time is
    set by how much of *their own conversation* the GPU must re-read. The levers that actually work
    are KV quantization, keeping global-layer count low, and admitting fewer simultaneous
    long-context decoders. See [§22](#22-latency-engineering).

The GRM therefore publishes a **bandwidth admission price** that the Admission Controller enforces.
Note what the table implies for SLOs: the machine can sustain roughly **20 GB/step before inter-token
latency exceeds 70 ms**, and that budget — not the 55 GB pool — is the number the scheduler is
really rationing.

```python
# Conceptual — the GRM's core admission predicate.
def can_admit(req, state) -> Decision:
    m = MODEL[req.model]

    # Capacity. Two terms: linear in tokens, plus a constant per SEQUENCE for the
    # iSWA local-layer windows. Omitting kv_seq_const is how you overcommit the pool
    # under many-small-session load.
    kv_bytes  = req.max_tokens * m.kv_bytes_per_token + m.kv_seq_const_bytes
    act_bytes = m.activation_high_water(req.chunk_width)

    if state.free_bytes - (kv_bytes + act_bytes) < SAFETY_MARGIN:
        return Decision.SHED_OR_QUEUE            # capacity

    # Bandwidth. Weights are read once per step regardless of batch width; each
    # sequence additionally re-reads its own global-layer KV every step. Past ~30k
    # tokens this second term dominates, so it — not weight size — sets the SLO.
    step_bytes = state.resident_weight_bytes_for(req.model) + sum(
        s.kv_read_bytes_per_step() for s in state.active
    ) + req.kv_read_bytes_per_step()

    if step_bytes / BW_GBPS > TARGET_STEP_MS / 1000:
        return Decision.QUEUE_OR_DEGRADE         # latency, not capacity

    return Decision.ADMIT
```

`DEGRADE` is a first-class outcome, not an error. Options, in the order the controller tries them:
route to a smaller model, reduce the context via the Context Distiller
([§13](#13-retrieval-fixing-the-quality-problem)), lower `max_tokens`, or drop to a lower KV
quantization. A degraded answer that arrives is better than a perfect one that times out — and
degradation is *visible to the client*, never silent.

### 3.5 Eviction: the honest answer

You asked whether eviction should be TTL, LRU, LFU, priority, or memory-pressure driven. The
production answer is that these operate at different layers and a real system uses four of the five
simultaneously. Using any one alone fails.

| Mechanism | Layer | Role in SHINRAI |
|---|---|---|
| **Memory pressure** | Trigger | The *only* thing that starts eviction. Watermarks at 75 % / 85 % / 93 % |
| **Priority** | Filter | Never evict an actively-decoding sequence. Interactive > batch > speculative prefetch |
| **LRU** | Victim choice | Within the evictable set, oldest-touched first. Correct because conversation reuse is strongly recency-correlated |
| **TTL** | Reclaim | Independent sweep: abandoned sessions die at 15 min regardless of pressure. **This is a privacy control, not a performance one** |
| **LFU** | *Rejected* | Frequency is the wrong signal for conversational KV — it favours long-dead popular prefixes over the session a user is actively typing in. Keep LFU only for the **shared prefix cache**, where it is exactly right |

The watermark ladder:

| Watermark | Action |
|---|---|
| < 75 % | Normal. Speculative prefix caching allowed |
| 75 % | Stop speculative caching. Begin background defragmentation |
| 85 % | Demote warm-tier candidates to Grace side. Refuse new long-context admissions |
| 93 % | Preempt: swap out the lowest-priority sequence, recomputable on resume |
| 97 % | Hard shed with `RESOURCE_EXHAUSTED` and a `retry_after` hint |

**Preemption over failure.** When a sequence is preempted, its blocks are released and its
*logical* state — the token IDs — is retained by the **desktop**, which is the source of truth. On
resume, the server re-prefills from the client-supplied tokens. This is the local-first architecture
paying a dividend: the server can throw away anything at any moment, because the client can always
reconstruct it. A stateful server would have to choose between OOM and data loss; this one has a
third option.

**Fragmentation.** Paged allocation eliminates *external* fragmentation by construction. What
remains is (a) one partial block per sequence, bounded and acceptable, and (b) block-table sprawl
degrading locality over long sessions. Handle (b) with an opportunistic compactor that runs during
decode bubbles, coalescing a sequence's blocks toward contiguity to improve cache behaviour. It is
a performance optimization, never a correctness requirement, and it must be preemptible.

---

## 4. Model residency and the plugin runtime

### 4.1 Should everything stay resident?

No — and the reason is not memory, it is that residency tiers let you trade 4 GB of idle weights
for a 6-second cold start on a model used twice a day. The right structure is three tiers plus an
explicit eviction path.

| Tier | Meaning | Members | First-token latency |
|---|---|---|---|
| **PINNED** | Never evicted. Weights mmap'd and touched; CUDA graphs captured | 26B-A4B, 4B, embed, rerank, `mmproj` | < 100 ms |
| **WARM** | Weights mmap'd and page-cache resident; graphs not captured; KV returned to pool | 12B, OCR, ASR | 0.5–2 s |
| **COLD** | On NVMe only; manifest registered | Vision 9B, coder, eval-only BF16 profiles | 4–15 s |
| **EVICTED** | Unmapped; pages reclaimed | — | full load |

Pinning is chosen by **latency sensitivity × request rate**, not by size. The reranker is 1.2 GB and
sits on the critical path of every grounded turn, so it is pinned. The vision 9B is 5.5 GB and used
in bursts with a user already waiting on an upload, so a 4-second load amortized over a 30-second
OCR job is invisible — it stays cold.

!!! tip "mmap is what makes warm cheap on Spark"
    Load weights with `mmap` from the read-only `/models` volume and let the kernel page cache hold
    them. Because memory is unified, a "warm" model's pages are already in the same physical DRAM
    the GPU reads from — promoting WARM→ACTIVE is a page-table and graph-capture operation, not a
    transfer. This is why the warm tier can be generous here in a way it cannot be on a discrete GPU.
    Do **not** use `--mlock`; it defeats the page cache's ability to arbitrate between tiers.

### 4.2 The residency state machine

```mermaid
stateDiagram-v2
    [*] --> REGISTERED: manifest discovered
    REGISTERED --> VALIDATING: admin enable or first request
    VALIDATING --> COLD: signature + ABI + arch check pass
    VALIDATING --> QUARANTINED: check fails
    QUARANTINED --> [*]: operator removes

    COLD --> LOADING: scheduler demand or pin policy
    LOADING --> WARM: mmap complete, health probe green
    LOADING --> FAILED: OOM or load error
    FAILED --> COLD: backoff, retry with smaller profile

    WARM --> ACTIVE: first request, CUDA graphs captured
    ACTIVE --> WARM: idle > idle_timeout, graphs released, KV drained
    WARM --> COLD: idle > evict_timeout under memory pressure
    ACTIVE --> DRAINING: unload or hot-swap requested
    DRAINING --> COLD: in-flight requests complete
    COLD --> EVICTED: pressure watermark 93%
    EVICTED --> COLD: pages reclaimed

    ACTIVE --> ACTIVE: serving
    note right of ACTIVE
        PINNED models never
        leave ACTIVE
    end note
```

Two rules keep this safe under load. **Draining is never abrupt**: a model leaving ACTIVE finishes
its in-flight sequences, refusing new ones, so a hot-swap cannot truncate a user's answer. And
**loading is admission-controlled**: a `LOADING` transition reserves its weight bytes from the GRM
*before* it starts, so a model load can never be the thing that OOMs an active batch. If the
reservation fails, the load is queued behind an eviction, not attempted optimistically.

**Anti-thrash.** Load/unload hysteresis is essential or a periodic workload will oscillate. Use
asymmetric timers — promote eagerly (any request), demote lazily (`idle_timeout` 10 min for WARM,
`evict_timeout` 60 min for COLD) — plus a minimum residency floor of 5 minutes after any load. Track
`model_thrash_ratio = loads_per_hour ÷ distinct_models`; anything above ~2 means the timers are too
tight for the workload.

### 4.3 Warm pools

For the small models where load time is comparable to request time, keep a **pre-warmed replica
pool** rather than a single instance:

- Embedding and reranking runners keep `N=2` replicas with CUDA graphs captured for the common
  batch shapes (1, 8, 32, 128). Shape-specialized graphs remove per-call launch overhead, which
  dominates for sub-10 ms operations.
- The 4B keeps one replica warm at all times as the **degradation target** — when the Admission
  Controller sheds load from the 26B, it needs somewhere instant to send it.
- Warm pool size is driven by observed p99 concurrency over a trailing hour, clamped to a
  configured max. Do not autoscale on instantaneous load; on a single box that just thrashes.

### 4.4 The model plugin ABI

Your requirement — *"in future if we want to change the model we just plug the model in the
container and it starts working"* — is a **plugin ABI plus a registry**, and it needs to be strict
enough that a bad plugin cannot take down the GPU OS.

A model plugin is an **OCI artifact** containing weights, a manifest, and a declared runner class.
Adding a model means pushing the artifact and calling one admin endpoint. No redeploy, no compose
edit, no restart of anything already serving.

```text
/models/registry/gemma4-26b-a4b-qat@sha256:ab12…/
├── model.yaml            # the manifest — the entire contract
├── weights/
│   ├── model-00001.safetensors
│   └── mmproj.gguf
├── tokenizer/
├── graphs/               # optional pre-captured CUDA graphs for this arch
└── SIGNATURE             # cosign / minisign over the manifest digest
```

The manifest is the contract. Everything the GPU OS needs to schedule, budget, and route a model is
declared here — it never introspects the weights:

```yaml
apiVersion: shinrai.model/v1
kind: ModelPlugin
metadata:
  name: gemma4-26b-a4b-qat
  version: "1.4.0"
  license: gemma-terms
  producer: "SHRISTYVERSE G.K"

runtime:
  runner: vllm                      # vllm | llamacpp | ctranslate2 | pytorch | onnx | custom
  runner_image: shinrai/runner-vllm:0.9.2-arm64-sm121
  min_abi: v1
  arch: [arm64]
  compute: [sm_121]                 # refuse to load on mismatched arch — fail closed

capabilities:                       # drives routing and the tool/skills surface
  modalities: [text, vision]
  features: [chat, tools, json_mode, reasoning_budget, prefix_cache]
  languages: [ja, en]
  max_context: 262144
  supports_chunked_prefill: true

resources:
  quantization: int4-qat
  weight_bytes: 15_032_385_536
  # The GRM calls this to budget KV without loading the model.
  # Solved against the 2026-06-07 measurement; see §3.1. Both terms are required.
  kv_bytes_per_token: 21_760      # linear term, global layers
  kv_seq_const_bytes: 115_964_416 # constant term, iSWA local windows, per sequence
  attention: iswa
  iswa:
    global_layers: 10
    local_layers: 52
    n_kv_heads: 8
    head_dim: 128
    window: 1024
  activation_high_water_bytes: 2_147_483_648

policy:
  tier: pinned
  idle_timeout_s: 0                 # pinned never idles out
  max_concurrent_sequences: 32
  max_context_per_session: 262144
  forbidden_flags: ["--swa-full"]   # enforced at load; see §1.4

health:
  readiness_probe: /health
  warmup_prompts: 3                 # capture graphs for common shapes
  slo_p95_first_token_ms: 1200

privacy:
  stateless: true                   # asserted by the Zero-Persistence Auditor
  writable_paths: []                # empty = read-only rootfs enforced
```

The **runner ABI** is deliberately narrow — five methods. Any container implementing it is a valid
runner, which is what makes the system pluggable across vLLM, llama.cpp, CTranslate2, and whatever
comes next:

| Method | Direction | Contract |
|---|---|---|
| `Describe()` | OS → runner | Echo capabilities; must match manifest or load is refused |
| `Load(profile)` | OS → runner | Map weights, capture graphs, report actual bytes consumed |
| `Execute(req, stream)` | OS → runner | Run one request; stream tokens/results; honour cancellation |
| `Release(session_id)` | OS → runner | Free KV blocks, zeroize, confirm |
| `Stats()` | OS → runner | Live KV occupancy, batch width, step latency, bandwidth estimate |

Two ABI details matter more than they look. `Load` **reports actual bytes** rather than trusting the
manifest, and the GRM reconciles the two — a plugin that under-declares by more than 5 % is
quarantined, because an inaccurate memory estimator is how a single bad model OOMs the whole box.
And `Execute` takes a **cancellation token that must be honoured within one decode step**; a runner
that ignores cancellation cannot be scheduled fairly, so the conformance suite tests exactly this.

**Hot-plug sequence.** Adding or swapping a model, with zero downtime:

```mermaid
sequenceDiagram
    participant OP as Operator
    participant REG as Model Registry
    participant MM as Model Manager
    participant GRM as GPU Resource Mgr
    participant NEW as New runner
    participant OLD as Old runner

    OP->>REG: push OCI artifact + signature
    REG->>REG: verify signature, validate manifest schema
    OP->>MM: POST /admin/models/{name}:enable
    MM->>REG: fetch manifest
    MM->>MM: check arch, ABI, forbidden_flags
    MM->>GRM: reserve weight_bytes
    alt insufficient memory
        GRM-->>MM: DENIED
        MM-->>OP: 409 with eviction plan preview
    else reserved
        MM->>NEW: start container, Load(profile)
        NEW-->>MM: loaded, actual_bytes
        MM->>GRM: reconcile declared vs actual
        MM->>NEW: warmup prompts, capture graphs
        NEW-->>MM: readiness green
        MM->>OLD: DRAINING, no new requests
        OLD-->>MM: in-flight complete
        MM->>MM: atomic alias flip: gemma-genius -> NEW
        MM->>OLD: stop, release
        MM-->>OP: 200 swapped, 0 dropped requests
    end
```

The **alias indirection** is what makes this safe. Desktops request a logical alias
(`shinrai-genius`), never a version. The Model Manager maps aliases to concrete plugin digests, so a
model upgrade is an atomic pointer flip after the new runner is proven healthy — and a rollback is
the same flip in reverse. This is also the seam for A/B evaluation: point 10 % of an alias at a
candidate, compare against your recorded eval baselines, promote or discard.

!!! warning "Eval-gate every plugin before it takes an alias"
    Your `AGENTS.md` records two additions that measured net-negative and were reverted — multi-query
    RRF regressed recall, and a reflexion self-correction tier was removed after measurement. The
    plugin system makes swapping models *easy*, which makes it easy to regress silently. Require
    every plugin to clear the recorded corpus baseline — Recall@5 **90.3 %**, citation accuracy
    **91.5 %** — before it may hold a production alias.

---

## 5. Continuous batching, prefill and decode

!!! danger "Superseded for the selected engine (OAD-2, 2026-08-02)"
    Continuous batching / CUDA-graph assumptions below were written for a paged-KV engine.
    Under **llama.cpp**, batching and graph capture are **engine-owned**; Spark admits and
    schedules at **slot** granularity. See [Phase 2 Baseline §1](spark-phase2-baseline-2026-07-29.md).
    Do not treat §5 as an implementation brief for the current runtime.

### 5.1 The two phases have opposite characteristics

| Phase | Bound by | Parallelism | Cost on Spark |
|---|---|---|---|
| **Prefill** | Compute, **attention-dominated past ~100k** | Massive — all prompt tokens at once | 200k prompt ≈ 50–100 s |
| **Decode** | Memory bandwidth | One token per sequence per step | ~5–55 ms/step |

This asymmetry is the source of the worst latency pathology in LLM serving. Prefill is where Spark
shines — ~1 PFLOP FP4 against a compute-bound workload. Decode is where Spark is ordinary — 273 GB/s
against a bandwidth-bound workload. **Static batching**, which waits for a batch to fill and runs it
to completion, wastes both: short sequences idle until the longest finishes.

### 5.2 Continuous batching

Continuous (iteration-level) batching schedules **per decode step** rather than per request. Each
step, the batch manager rebuilds the running set: finished sequences leave immediately and freed
slots are filled from the queue without waiting for the rest. Throughput improves 2–4× at equal
latency, because the GPU never idles behind a straggler.

### 5.3 Chunked prefill is mandatory here

A 200k-token prefill is **50–100 seconds** of GPU (derived in
[§21.1](#211-correction-prefill-is-quadratic-and-i-under-costed-it)). If run as one unit, every
other user's decode stalls for that entire window — catastrophic head-of-line blocking, and
precisely your worst case, since User A is exactly that request.

**Prefill cost is superlinear in context.** Attention is O(n²) and overtakes the FFN term at around
100k tokens; doubling context from 100k to 200k roughly **triples** prefill cost. Admission must
therefore price context quadratically, not linearly — a detail that is easy to get wrong and that
makes long-context requests far more expensive than a token count suggests.

| Context | Total prefill | Attention share |
|---:|---:|---:|
| 8k | 73 TFLOP | 7 % |
| 32k | 354 TFLOP | 24 % |
| 100k | 1 663 TFLOP | 49 % |
| 200k | 4 964 TFLOP | **66 %** |

Chunked prefill splits it into fixed-width slices (2048 tokens) and **interleaves them with ongoing
decode steps**. User A's prefill progresses across ~100 chunks while users B through H keep
generating tokens between chunks. Total prefill wall time rises slightly; p99 latency for everyone
else improves by more than an order of magnitude.

```mermaid
gantt
    title GPU timeline — chunked prefill interleaved with decode
    dateFormat X
    axisFormat %L
    section Without chunking
    "User A prefill 200k — everyone blocked"  :crit, 0, 30
    "B..H decode"                              :31, 40
    section With chunking
    "A chunk"    :a1, 0, 1
    "B..H decode":d1, 1, 2
    "A chunk"    :a2, 2, 3
    "B..H decode":d2, 3, 4
    "A chunk"    :a3, 4, 5
    "B..H decode":d3, 5, 6
    "A first token" :milestone, 34, 0
```

The tuning knob is the **prefill/decode token ratio** per step. Favour decode to protect
inter-token latency for active users; favour prefill to reduce time-to-first-token for arrivals.
Start at a budget of 2048 prefill tokens per step alongside up to 48 decode tokens, then tune
against measured p95 of both TTFT and ITL. Expose it as a live-tunable, because the right ratio
depends on your traffic mix and will differ between a demo and a floor of analysts.

### 5.4 CUDA graphs

Each decode step launches hundreds of small kernels. At ~5 ms per step, per-launch CPU overhead is a
material fraction — and Spark's ARM cores are comparatively weak, which makes launch overhead
*worse* here than on an x86 host. CUDA graphs capture the launch sequence once and replay it as a
single submission, typically recovering 10–20 % of decode throughput.

The constraint is that graphs are **shape-specialized**: a graph captured for batch 16 cannot run
batch 17. Capture a ladder of common widths (1, 2, 4, 8, 16, 32, 48), pad the actual batch up to the
next captured width, and fall back to eager execution for anything unusual. Padding wastes a little
compute; it is decisively cheaper than re-capturing. Capture during warmup, never on the request
path.

!!! note "Where CUDA graphs must not be used"
    Prefill shapes vary continuously and chunked prefill changes the shape every step — graphs
    there would mean constant recapture. Use graphs for **decode only**. This is also why the warmup
    prompt count in the manifest matters: it determines which decode widths get captured before the
    model takes traffic.

---

## 6. Scheduler: hierarchical, two-level

### 6.1 Why hierarchical rather than global or per-model

You asked whether the scheduler should be global, per-model, per-service, or hierarchical. Each
single-level answer fails on this hardware for a specific reason:

- **Purely global** — one scheduler owning every decode step across all models cannot exploit
  model-local structure like CUDA graph shapes, prefix sharing, and MoE expert locality. It also
  becomes a serialization point at 5 ms granularity.
- **Purely per-model** — independent schedulers cannot arbitrate the shared resource that actually
  binds, which is memory bandwidth. Three per-model schedulers each believing they may use the full
  273 GB/s will collectively thrash.
- **Per-service** — same failure, plus no cross-service priority, so an embedding batch job can
  starve interactive chat.

The correct structure mirrors how a real OS schedules: a **global arbiter allocating a scarce
resource across classes**, and **local dispatchers** optimizing within their allocation.

| Level | Component | Decides | Period |
|---|---|---|---|
| **L1** | Global Scheduler | Which tenant/class gets bandwidth share; preemption; model promotion | ~50 ms |
| **L2** | Per-runner Batch Manager | Which sequences enter this step's batch; prefill/decode mix; graph shape | every step (~5 ms) |

L1 hands each runner a **bandwidth budget and a concurrency ceiling** for the next window. L2 packs
the best batch it can within that grant. The two never contend for the same decision, and L2 can run
at step granularity without a cross-runner lock.

### 6.2 The scheduling loop

```mermaid
graph TB
    subgraph L1["L1 · Global Scheduler — every 50 ms"]
        M["Collect: KV occupancy, bandwidth ledger,<br/>queue depths, deficit counters, SLO attainment"]
        F["Compute per-class weighted fair share<br/>DRF over (bandwidth, KV bytes)"]
        P["Preemption pass:<br/>any class below SLO floor?"]
        G["Emit grants:<br/>runner -> (bandwidth GB/step, max_seqs, prefill_budget)"]
    end
    subgraph L2["L2 · Batch Manager — every decode step"]
        Q["Admitted sequences for this runner"]
        B["Pack batch within grant:<br/>decode first, then prefill chunks"]
        S["Pad to nearest CUDA graph shape"]
        X["Execute step"]
        R["Release finished, return KV blocks"]
    end
    M --> F --> P --> G
    G --> Q --> B --> S --> X --> R
    R -->|"telemetry"| M
```

### 6.3 Fairness: DRF over two resources

Single-resource fair share is wrong here because tenants consume two scarce things in very different
proportions. An embedding batch is bandwidth-heavy and KV-free; a 200k chat session is KV-heavy with
modest per-step bandwidth. Sharing "GPU time" equally between them is not fair in any useful sense.

Use **Dominant Resource Fairness**: for each tenant compute its share of each resource, take the
maximum as its *dominant share*, and equalize dominant shares across tenants. DRF is the standard
result for multi-resource fairness and it is exactly the right fit for the (bandwidth, KV) pair.

Layered on top:

- **Deficit round-robin counters** per tenant, so a tenant starved in one window is preferentially
  scheduled in the next. This is the anti-starvation guarantee — a tenant's deficit grows
  monotonically until served, which bounds worst-case wait rather than merely making it unlikely.
- **Priority classes** as *weights*, never as strict ordering. Strict priority starves the bottom
  class by construction. Interactive gets weight 10, agent sub-steps 5, batch 1 — so batch work
  always makes progress, just slowly.
- **Aging**: a request's effective weight increases with queue time, capped, so a low-priority
  request cannot be indefinitely deferred.

| Class | Weight | Preemptible | Deadline |
|---|---:|---|---|
| Interactive chat (user waiting) | 10 | No | TTFT 1.2 s |
| Agent sub-step | 5 | Yes | 5 s |
| Vision / OCR (user waiting) | 5 | Yes | 30 s |
| Reranking | 8 | Yes | 300 ms |
| Embedding (foreground) | 6 | Yes | 500 ms |
| Embedding (bulk reindex) | 1 | Yes | best effort |
| Speculative prefix warm | 0 | Always | none |

### 6.4 Preemption

Preemption is safe here in a way it is not in stateful architectures, and this is worth stating
plainly because it is the local-first dividend at the scheduler layer: **the server may discard any
sequence at any time, because the desktop holds the tokens.** Preemption is therefore not a
last-resort failure path but a routine tool.

Two mechanisms, chosen by cost:

- **Swap** — demote KV blocks to the Grace-side warm tier. Near-free on GB10; preferred for
  sequences likely to resume soon.
- **Recompute** — drop KV entirely and re-prefill on resume. Correct when the sequence is short or
  the memory is urgently needed; the client re-supplies tokens.

The rule: swap when `kv_bytes / prefill_cost` favours retention, recompute otherwise. Never preempt
a sequence that has produced its first token but not its last unless watermark ≥ 93 %, because
mid-answer stalls are the most visible failure a user experiences.

---

## 7. Queues and admission control

### 7.1 Queue topology

Independent queues per class, not one shared queue. A shared queue means a 200k prefill sitting at
the head delays a 40 ms rerank behind it — head-of-line blocking across workloads with three orders
of magnitude difference in service time.

| Queue | Discipline | Depth | On overflow |
|---|---|---:|---|
| `llm.interactive` | Weighted fair + aging | 256 | Shed with `retry_after` |
| `llm.longctx` (> 32k) | Weighted fair, **separate admission budget** | 8 | Reject with degrade suggestion |
| `llm.agent` | Weighted fair, inherits parent priority | 512 | Shed leaf sub-steps first |
| `embed.foreground` | FIFO + micro-batch window 10 ms | 1024 | Backpressure to client |
| `embed.bulk` | FIFO, lowest weight | 100k | Backpressure; never sheds |
| `rerank` | FIFO + micro-batch window 5 ms | 512 | Shed |
| `ocr` | FIFO, bounded concurrency 2 | 64 | Queue, report position |
| `vision` | FIFO, bounded concurrency 2 | 64 | Queue, report position |
| `asr` | FIFO, bounded concurrency 2 | 64 | Queue, report position |
| `speech.stream` | Deadline-ordered (EDF) | 32 | Drop oldest frame |
| `translate` | FIFO | 256 | Shed |

Three deliberate choices. **Long context gets its own queue and its own budget** — this is the
structural defence against the User A pathology; at most a configured number of long-context
sequences are ever in flight, and the limit is derived from the bandwidth ledger rather than picked
by hand. **Micro-batch windows** on embed and rerank trade 5–10 ms of latency for 10–50× throughput
by filling a batch; for sub-100 ms operations this is almost always the right trade. **Bulk
embedding never sheds** — it backpressures instead, because dropping reindex work silently corrupts
the desktop's view of its own index.

### 7.2 Admission control

Admission is where the system's promise not to break is actually kept. The controller answers three
questions in order, and any failure short-circuits:

1. **Capacity** — does projected KV + activation fit with the safety margin intact?
2. **Bandwidth** — does the projected per-step cost keep the step time within target?
3. **Fairness** — is this tenant within quota, or should it queue behind others?

Outcomes are `ADMIT`, `QUEUE(position, eta)`, `DEGRADE(alternative)`, or `SHED(retry_after)`.

!!! success "Degradation is the feature that prevents breakage"
    A system that only admits or rejects will reject under pressure. A system that degrades stays
    useful. In priority order the controller offers: route to the 4B instead of the 26B · compress
    context via the Distiller · reduce `max_tokens` · lower KV quantization · queue with an honest
    ETA. The **client is always told** which degradation applied, so the UI can surface "answered
    with the fast model" rather than silently returning worse output.

Per-tenant quotas are accounting limits against the shared pool, never reserved memory:

| Quota | Default | Rationale |
|---|---:|---|
| Concurrent sequences | 4 | Prevents one desktop from monopolizing batch slots |
| Total KV bytes | 12 GB | ~250k tokens; one long session or several short ones |
| Bandwidth share | DRF-derived | Not a fixed number — computed from active tenant count |
| Requests/min | 120 | Catches runaway agent loops |
| Max context | 262144 | Model ceiling |

That fourth row is not theoretical. An agent runtime with a broken termination condition is the most
likely source of accidental self-denial-of-service in this system, and it is the reason agent
sub-steps inherit their parent's quota rather than getting fresh budget
([§11](#11-agent-runtime)).

---

## 8. Multi-tenancy

### 8.1 Eight users, one GPU: the worst case traced

```mermaid
sequenceDiagram
    autonumber
    participant A as A · 26B 200k
    participant C as C · 4B 50k
    participant F as F · embed
    participant G as G · rerank
    participant AC as Admission
    participant S as Scheduler
    participant KV as KV Mgr
    participant GPU as GPU step loop

    par All arrive within one second
        A->>AC: chat, 200k ctx
        C->>AC: chat, 50k ctx
        F->>AC: embed 512 chunks
        G->>AC: rerank 60 passages
    end

    AC->>KV: A needs 9.6 GB
    KV-->>AC: pool 17%, OK
    AC->>AC: A -> llm.longctx, 1 of 4 slots
    AC->>AC: C -> llm.interactive
    AC->>AC: F -> embed.foreground, micro-batch 10 ms
    AC->>AC: G -> rerank, micro-batch 5 ms

    S->>GPU: grants — 26B 8 GB/step, 4B 3 GB/step,<br/>embed 2 GB/step, rerank 1 GB/step

    Note over GPU: A's 200k prefill is chunked into ~100 slices
    loop every ~5 ms step
        GPU->>GPU: decode C, D, H tokens
        GPU->>GPU: + one 2048-token chunk of A's prefill
        GPU->>GPU: + embed/rerank micro-batches on spare bandwidth
    end

    GPU-->>G: rerank done, 180 ms
    GPU-->>F: embeddings done, 340 ms
    GPU-->>C: first token, 900 ms
    GPU-->>A: first token, 50-100 s (cold prefix)
    Note over A,GPU: A pays for its own context.<br/>Nobody else waits for it.
```

The property to notice: **A's cost is charged to A.** Chunked prefill plus the long-context queue
budget mean the expensive user experiences the expense, while C, F, and G see latency close to what
they would see on an idle machine. This is the entire point of the admission and batching design,
and it is what "must not break" means operationally.

Expected steady-state under this exact load:

| User | Workload | Expected | Degradation if pressure rises |
|---|---|---|---|
| A | 26B, 200k | TTFT **50–100 s cold / ~2 s on a warm prefix**, then 15–25 tok/s | Context distillation to ~64k |
| B | 12B, 100k | TTFT ~15–30 s cold, then 25–35 tok/s | Route to 4B |
| C | 4B, 50k | TTFT ~0.9 s, then 60–90 tok/s | None needed |
| D | OCR | 3–8 s/page | Queue, position reported |
| E | Vision | 2–5 s/image | Queue |
| F | Embedding | 340 ms / 512 chunks | Move to bulk queue |
| G | Rerank | 180 ms / 60 passages | Reduce top-k |
| H | Agent | Per sub-step as above | Reduce parallel branches |

### 8.2 Request lifecycle

```mermaid
graph LR
    A["Desktop assembles context"] --> B["mTLS + JWT"]
    B --> C{"Admission"}
    C -->|shed| D["429 + retry_after"]
    C -->|degrade| E["Alternative offered"]
    C -->|admit| F["Enqueue by class"]
    F --> G["L1 grant"]
    G --> H["L2 batch pack"]
    H --> I["Chunked prefill"]
    I --> J["Decode loop"]
    J --> K["Stream tokens"]
    K --> L["Terminal state"]
    L --> M["Release KV, zeroize"]
    M --> N["Emit metrics — no content"]
    J -.->|cancel| L
    J -.->|timeout| L
    I -.->|preempt| F
```

**Cancellation** propagates within one decode step: the gateway marks the session cancelled, the
batch manager drops it from the next step's running set, and blocks are released immediately. This
is not best-effort — a user closing a tab must stop costing GPU within ~5 ms, or a room full of
users closing tabs becomes a resource leak.

**Retries** are the client's job, never the server's, and they carry an idempotency key so a retry
after a partial stream resumes rather than duplicating. The server does not retry internally,
because a failed request has already released its resources and a server-side retry would compete
with fresh admissions on stale priority. Exception: a runner crash during prefill triggers **one**
transparent retry on a sibling runner, since no tokens have reached the user yet.

**Timeouts** are layered — TTFT deadline, inter-token deadline, total wall clock — because a stream
that stalls after 50 tokens must fail differently from one that never starts.

### 8.3 Context lifecycle: the privacy-critical path

This is the diagram that encodes the hard requirement. Every user byte on the server has a bounded
lifetime and an enforced destruction.

```mermaid
stateDiagram-v2
    [*] --> OnDesktop: documents, chats, embeddings — permanent
    OnDesktop --> Assembled: local retrieval selects chunks
    Assembled --> InFlight: TLS to Spark
    InFlight --> Tokenized: RAM only
    Tokenized --> KVBlocks: paged allocation
    KVBlocks --> Decoding
    Decoding --> KVBlocks: next step
    Decoding --> Streaming: tokens out
    Streaming --> Released: complete or cancel or timeout
    KVBlocks --> WarmTier: session paused
    WarmTier --> KVBlocks: resumed within TTL
    WarmTier --> Released: TTL 15 min expires
    Released --> Zeroized: blocks overwritten
    Zeroized --> [*]: nothing persists
    Streaming --> OnDesktop: answer stored by client

    note right of Zeroized
        No disk write at any point.
        tmpfs only. Logs carry
        hashes and counts, never content.
    end note
```

**Isolation between tenants** is enforced at four layers, defence in depth:

| Layer | Mechanism |
|---|---|
| Transport | mTLS client certificate identifies the device; JWT identifies the user |
| Session | Ephemeral session handle is an opaque random 128-bit token, never a user identifier |
| KV | Block tables are per-session; a block is refcounted and only shared when contents are provably identical |
| Accounting | Per-tenant quota; a tenant cannot observe another's queue position or latency |

!!! danger "The one real cross-tenant leak vector: prefix cache"
    Shared prefix blocks are a genuine side channel. If tenant B's prompt shares a prefix with
    tenant A's and the system reveals a cache hit through timing, B can confirm guesses about A's
    content. Mitigations, all three required: **(1)** only deduplicate blocks whose content hash
    matches *and* whose provenance is a **registered system prompt or persona**, never user content;
    **(2)** never share blocks across tenant boundaries for user-supplied text; **(3)** treat the
    per-tenant prefix cache as tenant-scoped state destroyed with the session. The throughput cost is
    small because the valuable shared prefixes — persona and tool schemas — are exactly the
    non-sensitive ones.

---

## 9. MCP architecture

### 9.1 The three-plane MCP model

MCP is the right abstraction for SHINRAI because it cleanly separates *what a tool does* from
*where it runs*. The split is decided by one question: **does this tool need user data, or does it
need a GPU?**

```mermaid
graph TB
    subgraph DESK["DESKTOP — Local MCP plane · sees user data"]
        H["MCP Host<br/>in the desktop app"]
        L1["mcp-filesystem<br/>workspace files"]
        L2["mcp-git"]
        L3["mcp-sqlite<br/>chats, metadata"]
        L4["mcp-retrieval<br/>local vector DB + BM25"]
        L5["mcp-shell<br/>sandboxed"]
        L6["mcp-calendar-mail<br/>holds OAuth tokens"]
    end
    subgraph BROKER["Desktop MCP Broker — the privacy gate"]
        BR["Policy engine<br/>redaction · scoping · audit"]
    end
    subgraph SPARK["SPARK — Remote MCP plane · stateless compute"]
        RT["MCP Runtime<br/>session-scoped sandboxes"]
        R1["mcp-doc-parse<br/>OCR + layout"]
        R2["mcp-vision"]
        R3["mcp-embed"]
        R4["mcp-rerank"]
        R5["mcp-cad<br/>CadQuery/STEP"]
        R6["mcp-websearch<br/>SearXNG, egress-isolated"]
        R7["mcp-transcribe"]
    end
    H --> L1 & L2 & L3 & L4 & L5 & L6
    H --> BR
    BR -->|"only explicit payloads"| RT
    RT --> R1 & R2 & R3 & R4 & R5 & R6 & R7
```

The **broker is the architectural centrepiece**, not a detail. Remote MCP tools never receive a
handle they could use to *fetch* user data — they receive only the bytes the broker chose to send.
A remote tool cannot enumerate a workspace, follow a file path, or issue a callback into the
desktop. Requests flow one direction; data flows back as results.

| Concern | Local MCP | Remote MCP |
|---|---|---|
| Sees user data | Yes, by design | Only the explicit payload |
| Holds credentials | Yes — OAuth, IMAP, keychain | **Never** |
| Persists state | Yes | Nothing; tmpfs, wiped |
| Discovery | Local registry, user-installable | Signed server-side registry |
| Failure mode | Degrades a capability | Degrades to local fallback or fails the step |

### 9.2 Runtime, sessions, and authentication

**MCP Runtime.** Each remote tool call executes in a session-scoped sandbox: read-only rootfs,
tmpfs scratch with a size cap, no network egress except for explicitly egress-marked tools
(`mcp-websearch`), CPU and memory limits, and a wall-clock deadline. The sandbox is destroyed at
call completion — reuse across sessions is prohibited, because a reused sandbox is exactly how
scratch data leaks between tenants.

**MCP Scheduler.** Tool calls are scheduled by the same GPU OS queues. A GPU-bound MCP call
(`mcp-vision`) enters the vision queue and competes under DRF like any other work; a CPU-bound one
(`mcp-cad`) uses a bounded CPU worker pool, deliberately capped low because Spark's 20 ARM cores are
shared with GPU feeding, and starving the feeder threads slows every model on the box.

**Tool Registry.** Signed manifests declaring name, schema, side-effect class (`read` / `compute` /
`mutating`), resource class, and whether egress is required. Mutating tools may never execute
server-side — they return an **unsigned intent** for the desktop to sign and execute, which is the
moat rule expressed in MCP terms.

**Authentication.** mTLS device identity plus a per-session capability token scoped to the exact
tool set the current turn needs, expiring with the session. Tokens are capability-scoped rather than
identity-scoped: a compromised token grants "may call `mcp-rerank` for session X for the next 60
seconds", not "is user Y".

**Streaming and discovery.** Long-running tools stream progress over the same SSE channel as tokens,
so a 40-second OCR shows page-by-page progress instead of a spinner. Discovery is
capability-negotiated at session start: the desktop sends its local tool list, the server replies
with available remote tools, and the agent runtime sees one merged namespace with routing handled
beneath it.

---

## 10. Complete flows

### 10.1 Chat with grounding

```mermaid
sequenceDiagram
    participant U as User
    participant D as Desktop
    participant VDB as Local vector DB
    participant GW as Gateway
    participant EMB as embed runner
    participant RR as rerank runner
    participant LLM as 26B runner
    participant SG as Local MOAT signer

    U->>D: question
    D->>GW: embed query only, never the corpus
    GW->>EMB: batch with others
    EMB-->>D: query vector
    D->>VDB: dense + BM25 + RRF, local
    VDB-->>D: top 60 candidates
    D->>GW: rerank(query, 60 passages)
    GW->>RR: micro-batched
    RR-->>D: top 8 with scores
    D->>D: assemble prompt — persona + 8 chunks + history
    D->>GW: chat completion, stream
    GW->>LLM: admit, prefill, decode
    LLM-->>D: SSE tokens
    D->>D: citation ladder — map [n] to local bbox
    alt model proposes an action
        LLM-->>D: unsigned ActionIntent
        D->>SG: validate against frozen union, sign HMAC
        SG-->>U: approval card
        U->>D: approve
        D->>D: execute locally
    end
    D->>D: persist turn to local SQLite
```

Note what never crosses the wire: the corpus, the vector DB, the chat history store, and the HMAC
key. What crosses is the query, 60 candidate passages for one rerank call, and the final assembled
prompt. Retrieval stays local; only the two GPU-bound steps are remote.

### 10.2 OCR / ingest

```mermaid
sequenceDiagram
    participant W as Desktop file watcher
    participant D as Desktop ingest
    participant GW as Gateway
    participant OCR as OCR runner
    participant EMB as embed runner
    participant VDB as Local vector DB

    W->>D: new PDF detected
    D->>D: page split + raster, local — cheap CPU
    loop per page, bounded concurrency 2
        D->>GW: page image + page number
        GW->>OCR: queue, position reported
        OCR->>OCR: parse to markdown + layout, tmpfs only
        OCR-->>D: text + spans + confidence
        Note over OCR: scratch wiped at call end
    end
    D->>D: deterministic chunking, char + page spans
    D->>D: bbox binding — local, owns TRUST coordinates
    D->>GW: embed(chunks) in batches
    GW->>EMB: bulk queue, low priority
    EMB-->>D: vectors
    D->>VDB: write index
    Note over D,VDB: document, text, bboxes, vectors — all local
```

The TRUST law survives intact: deterministic extractors on the desktop own bounding-box
coordinates; the server only reads and transcribes. Bulk embedding uses the low-priority queue so
a background reindex cannot degrade someone's live conversation.

### 10.3 Vision

```mermaid
sequenceDiagram
    participant D as Desktop
    participant GW as Gateway
    participant MM as Model Manager
    participant V as Vision runner

    D->>GW: image + question
    GW->>MM: vision model resident?
    alt COLD
        MM->>MM: reserve 5.5 GB, load, ~4 s
        MM-->>GW: ready
    end
    GW->>V: encode image, prefill, decode
    V-->>D: description or structured extraction
    Note over V: image buffer freed at completion.<br/>Never written to disk.
    D->>D: bind results to local doc, persist locally
```

### 10.4 Agent workflow

```mermaid
sequenceDiagram
    participant D as Desktop orchestrator
    participant GW as Gateway
    participant LLM as LLM runner
    participant MCP as Remote MCP
    participant LM as Local MCP
    participant SG as MOAT signer

    D->>GW: turn 1 — full history supplied by client
    GW->>LLM: stateless completion
    LLM-->>D: tool_call: search_documents
    D->>LM: local retrieval — never leaves device
    LM-->>D: results
    D->>GW: turn 2 — history + tool result
    GW->>LLM: stateless completion
    LLM-->>D: tool_call: parse_drawing
    D->>GW: remote MCP call
    GW->>MCP: sandboxed, tmpfs
    MCP-->>D: parsed output
    D->>GW: turn 3
    LLM-->>D: proposes send_email — MUTATING
    D->>SG: unsigned intent, validate + sign
    SG-->>D: approval card to user
    D->>D: on approve, execute locally
    Note over D: the desktop is the agent loop's memory.<br/>Server holds nothing between turns.
```

!!! important "The inversion that makes this work"
    In your current architecture the Hermes runtime owns `SessionDB` and replays conversation
    history server-side. Under local-first, **the desktop drives the loop** and passes full history
    every turn. The server becomes a pure function: `(history, tools) → next_action`. This is
    strictly more robust — the server can be restarted mid-workflow with no loss — and it is the
    only formulation compatible with the zero-persistence requirement.

---

## 11. Agent runtime

The agent runtime **splits**. Orchestration is state and belongs on the desktop; inference is
compute and belongs on Spark.

| Concern | Location | Why |
|---|---|---|
| Loop control, step history, checkpoints | Desktop | Permanent state |
| Tool selection and dispatch | Desktop | Needs the merged local+remote namespace |
| Model inference for each step | Spark | GPU |
| Planner / router classification | Spark | GPU, stateless |
| Local tool execution | Desktop | Touches user data |
| Remote tool execution | Spark | Sandboxed, stateless |
| **Signing mutating actions** | **Desktop, always** | The moat |

**Failure recovery.** Each step is checkpointed locally *before* dispatch, so any server-side
failure resumes from the last good step. Classify failures rather than blanket-retrying:

| Failure | Handling |
|---|---|
| Transient (5xx, connection reset) | Retry with jitter, max 3, same idempotency key |
| Admission shed (429) | Honour `retry_after`; consider the offered degradation |
| Runner crash mid-prefill | One transparent retry on a sibling runner |
| Runner crash mid-decode | Resume from checkpoint; re-prefill from client tokens |
| Tool error | Feed the error back to the model as a tool result — often self-corrects |
| Timeout | Fail the step, keep partial results, let the planner replan |
| Malformed output | One reprompt with a schema reminder, then hard fail |

**Budget enforcement.** Agent loops need hard ceilings or they consume the box: max steps, max
wall-clock, max cumulative tokens, max spawn depth. All are enforced **desktop-side** — the server
cannot enforce them because it has no memory of the loop. Sub-steps inherit the parent's server-side
quota so a fan-out cannot multiply its way past admission control.

---

## 12. Communication

### 12.1 Protocol choice

| Path | Protocol | Rationale |
|---|---|---|
| Desktop → Server, control | **gRPC over HTTP/2, mTLS** | Typed schemas, multiplexing, first-class deadlines and cancellation |
| Server → Desktop, token stream | **gRPC server streaming** | Same connection; cancellation propagates properly |
| Bulk upload (images, audio) | gRPC client streaming, chunked | Backpressure built in |
| Browser fallback | **SSE** over HTTPS | If a web UI is ever needed |
| Admin / metrics | REST + Prometheus | Tooling compatibility |

**gRPC over WebSockets or raw SSE for the primary path.** The deciding factor is cancellation: a
user closing a tab must free GPU within one decode step, and gRPC has a real cancellation
propagation model whereas SSE relies on detecting a dropped connection — which can take tens of
seconds and, at scale, leaks exactly the resource that binds. HTTP/2 multiplexing also lets one
connection carry the token stream, progress events, and concurrent embed/rerank calls without
head-of-line blocking between them.

!!! note "Keep an OpenAI-compatible REST shim, but not on the hot path"
    Your codebase already has a documented defect where a shared OpenAI-compatible gateway hangs on
    `tool_calls`, causing product code to bypass it. Keep a compatibility shim for third-party
    tools, but make gRPC the native path — and add a conformance test that exercises a
    tool-calling turn end-to-end, since that is the exact case that broke before.

### 12.2 Payload efficiency

Compression matters more than usual because the desktop sends retrieved chunks every turn:

| Payload | Encoding |
|---|---|
| Prompts, chunks | Protobuf + **zstd level 3** — text compresses 3–4× |
| **Token IDs, not text, where possible** | Desktop tokenizes; saves bandwidth and a server-side step |
| Images | Native JPEG/PNG bytes; never base64 (33 % overhead) |
| Audio | Opus |
| Embeddings returned | **fp16 or int8 quantized**, halving or quartering response size |
| Token stream | Raw IDs; desktop detokenizes |

Sending token IDs rather than text is worth calling out — it removes tokenizer work from the shared
ARM cores and guarantees the desktop and server agree on tokenization, eliminating a class of
off-by-one context-length bugs.

### 12.3 Security of the channel

**mTLS with per-device client certificates**, issued at enrollment and stored in the OS keychain.
The device certificate identifies the machine; a short-lived JWT identifies the user and carries
tenant and product scope. Both are required — a stolen JWT is useless without the device key, and a
stolen device is revocable without rotating user credentials. Pin the server certificate in the
desktop client to defeat corporate TLS interception, which is a realistic concern in Japanese
enterprise networks and would otherwise silently break the on-prem privacy promise.

---

## 13. Retrieval: fixing the quality problem

Your measured baseline: **Recall@5 90.3 %**, citation accuracy **91.5 %**, but **answer accuracy
31.3 %**. That gap is diagnostic and it changes what to build.

!!! quote "The diagnosis"
    Retrieval is **not** your bottleneck. You are finding the right passage 90 % of the time and
    still producing a wrong answer 69 % of the time. The failure is between retrieval and the
    answer — reading, reasoning over, and faithfully expressing what was retrieved. Building a
    better retriever would move the 90.3 % a little and the 31.3 % almost not at all.

### 13.1 Where the ownership line falls

| Stage | Owner | Why |
|---|---|---|
| Documents, chunks, bboxes | **Desktop** | Permanent user state |
| Embedding **generation** | Spark | GPU |
| Vector index + storage | **Desktop** | Permanent; also the isolation primitive |
| BM25 / lexical | **Desktop** | CPU-cheap; JA needs Sudachi locally anyway |
| Fusion (RRF) | **Desktop** | Microseconds over a few thousand candidates |
| **Reranking** | Spark | GPU cross-encoder |
| **Evidence verification** | Spark | GPU |
| **Context distillation** | Spark | GPU |
| Citation → bbox resolution | **Desktop** | Owns coordinates; TRUST law |

Shipping the vector search itself to Spark would be a mistake: a brute-force dense scan over a few
thousand vectors is sub-millisecond on a modern desktop, so remoting it adds a network round trip to
save nothing — and it would put the corpus on the server, breaking the core requirement.

### 13.2 Multi-round retrieval

Single-shot retrieve-then-read is what caps you at 31 %. Multi-round, with each round gated on
measured benefit:

```mermaid
graph TB
    Q["Query"] --> R1["Round 1 — local hybrid<br/>BM25 + dense + RRF, top 60"]
    R1 --> RR["Rerank on Spark, top 8"]
    RR --> SUF{"Sufficiency check<br/>small model on Spark"}
    SUF -->|sufficient| DIST["Context Distiller<br/>compress to what matters"]
    SUF -->|gap identified| R2["Round 2 — targeted subquery<br/>generated from the gap"]
    R2 --> RR2["Rerank, merge, dedupe"]
    RR2 --> DIST
    DIST --> GEN["Generate with citations"]
    GEN --> VER{"Evidence verifier<br/>each claim supported?"}
    VER -->|all supported| OUT["Answer + citations"]
    VER -->|unsupported claim| REGEN["Regenerate that claim<br/>or mark uncertain"]
    REGEN --> OUT
```

The three services most likely to move the 31.3 %, in expected-value order:

1. **Evidence verifier** — check each generated claim against the cited span before showing it.
   Directly attacks the retrieval-succeeded-but-answer-wrong failure, and it is the same operation
   your citation ladder already performs, promoted from display-time to generation-time.
2. **Context distiller** — reranked chunks still carry mostly irrelevant text. Compressing 8 chunks
   to their answer-bearing sentences raises signal density and cuts prefill cost simultaneously.
3. **Sufficiency gate** — a cheap 4B classifier deciding whether retrieved context can answer the
   question at all. When it cannot, saying so is worth far more than a confident wrong answer, and
   it converts a silent accuracy failure into an honest one.

!!! warning "Gate every one of these on the recorded corpus"
    Your own history is the argument: multi-query RRF *looked* obviously good and measured
    −0.05 hit@1 for 8× latency; the reflexion tier looked obviously good and measured net-negative.
    Each service above must beat 31.3 % answer accuracy on the same corpus before it goes on a
    user-waiting path. Ship them behind flags, measure one at a time.

---

## 14. Ownership tables

### 14.1 Component ownership

| Component | Desktop | Spark | Notes |
|---|:---:|:---:|---|
| Documents, files, blobs | ● | | Never uploaded except as one-shot payloads |
| Chats, conversation history | ● | | Supplied per turn |
| Projects, workspaces | ● | | |
| Vector DB + embeddings storage | ● | | |
| BM25 / lexical index | ● | | |
| Retrieval + fusion | ● | | |
| File watcher, ingest scheduling | ● | | |
| User settings, plugins | ● | | |
| Local MCP servers | ● | | |
| Credentials, OAuth, keychain | ● | | |
| **MOAT HMAC signer** | ● | | Key never leaves the device |
| Approvals store | ● | | |
| Citation → bbox resolution | ● | | TRUST law |
| Agent loop control | ● | | |
| LLM inference | | ● | |
| Embedding generation | | ● | |
| Reranking | | ● | |
| OCR, vision, ASR | | ● | |
| Context distillation, evidence verification | | ● | |
| Remote MCP compute tools | | ● | |
| GPU OS, scheduling, KV | | ● | |
| Model weights + registry | | ● | Not user data |
| Metrics, traces | | ● | Content-free |

### 14.2 Memory ownership

| Region | Size | Owner | Lifetime |
|---|---:|---|---|
| Host OS + page cache | 10 GB | Kernel | Boot |
| CUDA runtime + workspaces | 6 GB | Driver | Boot |
| Safety margin | 6 GB | GRM | Never allocated |
| Model weights | 38 GB | Model Manager | Residency tier |
| Activations | 10 GB | Runners | Per step |
| KV pool — hot | ~40 GB | KV Manager | Session, TTL 15 min |
| KV pool — warm (Grace side) | ~15 GB | KV Manager | Session, TTL 15 min |
| Runner overhead | 3 GB | Health Manager | Container |
| tmpfs scratch | capped | MCP Runtime | Single call |

### 14.3 Server responsibilities

| May persist | Must never persist |
|---|---|
| Model weights and manifests | Documents, chats, history |
| System and infra configuration | Embeddings, vector indexes |
| Auth material — CA, public keys, revocations | User metadata, settings |
| Metrics and aggregates | OCR output, intermediate reasoning |
| Content-free logs | Prompts, completions, KV |
| Model registry and signatures | Any per-user derived artifact |

### 14.4 Desktop responsibilities

Owns every item in the "must never persist" column, plus: agent loop state and checkpoints, the
MOAT signing key and approval records, tokenization, prompt assembly, citation resolution, local
MCP execution, credentials, and offline capability. **If Spark is powered off, the desktop must
still browse documents, run lexical search, open citations, and read history.** Only generation,
OCR, vision, embedding, and reranking degrade — and they degrade to an honest "compute unavailable",
never to a wrong answer.

---

## 15. Risks, bottlenecks and failure modes

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| 1 | **BF16 residency attempted** | High | Fatal — will not start | [§1](#1-verdict-the-math-that-constrains-everything); Model Manager refuses over-budget loads |
| 2 | **Memory bandwidth saturation** | High | Latency collapse | Bandwidth ledger; long-context queue budget |
| 3 | `--swa-full` reintroduced | Medium | 6.2× KV read | `forbidden_flags` enforced at load |
| 4 | Long-context head-of-line blocking | High | p99 collapse | Chunked prefill; separate queue |
| 5 | MoE expert scatter at high batch | Medium | Per-stream slowdown | Batch-width cap as a latency control |
| 6 | KV fragmentation | Low | Failed allocations | PagedAttention eliminates external frag |
| 7 | Model thrashing | Medium | Load storms | Hysteresis; `model_thrash_ratio` alert |
| 8 | Prefix-cache side channel | Low | **Cross-tenant leak** | Share only registered system prompts |
| 9 | Agent runaway loop | Medium | Self-DoS | Desktop budgets; inherited quota |
| 10 | arm64 / sm_121 port gaps | **High** | Blocks migration | Prototype early; PaddleOCR and TRELLIS are the known-hard ones |
| 11 | Single point of failure | Certain | **Total outage — desktop has data but no compute** | Cold spare + honest offline UX, or ship a local small model — [§23.6](#236-the-desktop-stays-useful-offline-needs-to-be-true-not-assumed) |
| 12 | tmpfs spill to swap | Medium | **Privacy violation** | Disable swap entirely on Spark; size caps |
| 13 | Content in logs | Medium | **Privacy violation** | Structured logging; Zero-Persistence Auditor in CI |
| 14 | vLLM static KV partitioning | High | Wasted memory | `sleep_mode`; custom block manager |
| 15 | Round-trip amplification | Medium | Feels slow | Batch calls; one round trip per turn where possible |
| 16 | Clock skew breaking mTLS/JWT | Low | Auth outage | NTP; clock-skew tolerance |
| 17 | Thermal throttling | Medium | Gradual slowdown | Monitor SM clocks; alert on sustained throttle |
| 18 | **Desktop loss destroys all user state** | Medium | **Catastrophic, unrecoverable** | Backup is mandatory, not optional — [§21.2](#212-the-largest-unaddressed-risk-the-desktop-is-now-a-single-point-of-data-loss) |
| 19 | **Re-prefill on every stateless turn** | High | GPU spent recomputing; long context unusable | Warm KV + delta-resume protocol — [§21.3](#213-the-re-prefill-tax-and-the-missing-delta-resume-protocol) |
| 20 | **Blind degradation to a small model** | High | Silent JA quality regression under load | Capability-aware degradation — [§21.4](#214-degradation-must-be-capability-aware-or-it-will-silently-damage-quality) |
| 21 | Long-context prefill under-costed | — | Admission mispricing | Quadratic pricing — [§21.1](#211-correction-prefill-is-quadratic-and-i-under-costed-it) |
| 22 | **Warm KV and concurrency compete for one pool** | **Certain** | The design cannot meet both stated goals | Warm budget + earned entitlement — [§23.1](#231-warm-kv-and-hundreds-of-users-are-mutually-exclusive) |
| 23 | **Departing employee keeps all local data** | **Certain** | Loses enterprise deals; no revocation | Key lease + MDM + app-level encryption — [§23.3](#233-the-departing-employee-local-first-has-no-revocation-story) |
| 24 | **Prompt injection via retrieved documents** | High | Exfiltration; moat bounds it | Fence chunks as UNTRUSTED; carry provenance to approval UI — [§23.5](#235-indirect-prompt-injection-through-retrieved-documents) |
| 25 | **Backup passphrase lost** | Medium | Silent, total, unrecoverable | 2-of-3 Shamir + verified recovery code — [§23.4](#234-zero-knowledge-backup-has-an-unrecoverable-key-loss-problem) |
| 26 | **Correlated arrival (Monday 09:00)** | High | Minutes-long TTFT | Pre-warm the burst; let short turns overtake — [§23.2](#232-correlated-arrival-9-am-monday) |
| 27 | **No way to debug a bad answer** | Certain | Privacy guarantee eroded by support staff | User-initiated diagnostic bundles — [§23.9](#239-you-cannot-debug-what-you-are-not-allowed-to-see) |
| 28 | **Workflow-level unfairness** | Medium | One agent user starves the rest, undetected | Charge GPU to a workflow ID — [§23.8](#238-agentic-workflows-defeat-per-request-fairness) |
| 29 | **Desktop fleet version skew** | Certain | Silent wrong answers, fleet-wide cache misses | Version + template hash on every request; refuse cleanly — [§23.10](#2310-version-skew-across-a-desktop-fleet) |
| 30 | **Multi-device has no sync path** | Certain if not declared | User-visible data loss | Declare single-device, or backup-mediated sync — [§23.12](#2312-multi-device-is-unsolved) |

**Three failure scenarios worth rehearsing:**

*Spark dies mid-conversation.* The desktop holds every turn. On reconnect the client replays history
and re-prefills. The user sees a pause, not a loss. Rehearse by killing the runner container during
a stream.

*KV pool exhausted at 97 %.* Admission sheds with `retry_after`; active sequences complete; warm-tier
sessions are reclaimed by TTL. No OOM kill, because the safety margin is never allocated. Rehearse
with a synthetic flood of long-context requests.

*A bad model plugin is enabled.* Manifest validation rejects arch or ABI mismatch; the load
reservation prevents an OOM; actual-vs-declared reconciliation quarantines an under-declaring
plugin; the alias never flips because readiness never goes green. The blast radius is one
container that failed to start.

---

## 16. What this beats, and where it loses

| Dimension | Cursor / Copilot | Claude Code | Current SHINRAI | This design |
|---|---|---|---|---|
| Where user data lives | Vendor cloud | Vendor cloud | **Server SQLite + GBrain** | **Desktop only** |
| Works offline | No | No | No | **Yes, degraded** |
| Model choice | Vendor menu | Vendor menu | Env-var switch, downtime | **Hot-plug, zero downtime** |
| Multi-tenancy | Vendor-managed | Vendor-managed | **Static `-np` slots** | **DRF + admission control** |
| Long-context isolation | Opaque | Opaque | None — a 256k session blocks a slot | **Chunked prefill + own queue** |
| KV management | Hidden | Hidden | **Fixed `-c` per container** | **Elastic paged pool** |
| Auditability | Trust the vendor | Trust the vendor | Partial | **Inspect the box** |
| Approval gate | None | Permission prompts | HMAC moat, **key on server** | **HMAC moat, key on device** |
| Citation provenance | None | None | **bbox-anchored** | bbox-anchored, verified pre-display |

Concretely against **your current stack**: `ws-llm-switch.sh` enforces mutual exclusion because 48 GB
cannot hold everything, so switching to an eval model *takes the product down*. With 128 GB unified
plus tiered residency, that script's whole reason for existing disappears. Fixed `-c 131702 -np 2`
becomes an elastic pool. Server-side `SessionDB` history becomes client-supplied. `MOAT_SECRET` on
the server becomes a key that never leaves the desktop.

**Where this design loses, honestly:**

- **Raw throughput per user.** A vendor's H100 fleet has 12× the memory bandwidth. A single user on
  Cursor will often get faster tokens. You are trading peak speed for privacy, control, and cost.
- **Operational burden.** You now run an inference platform. Vendor products have no 3 a.m. page.
- **Single point of failure** until you have a second Spark.
- **arm64 ecosystem friction.** Every container needs rebuilding, and a few (PaddleOCR, TRELLIS)
  may not come along at all.

These are the right trades for an on-prem Japanese enterprise product where data residency is the
product. They would be the wrong trades for a consumer coding tool.

---

## 17. Security

### 17.1 Zero trust

Every request is authenticated and authorized regardless of network position; the internal bridge
network is treated as hostile. mTLS device certificate plus user JWT plus per-session capability
token, all independently revocable. Runners have no egress, no credentials, and no writable
filesystem — a fully compromised runner can affect the requests currently in its own memory and
nothing else. There is no ambient authority anywhere in the server: nothing on Spark can name a user
resource, because no user resource exists there.

### 17.2 Isolation layers

| Layer | Mechanism | Defeats |
|---|---|---|
| Network | mTLS, no egress, internal bridge | Interception, exfiltration |
| Process | Container, `cap_drop: ALL`, `no-new-privileges`, seccomp | Escape |
| Filesystem | `read_only` rootfs, tmpfs with caps, `noexec` | Persistence |
| Memory | Per-session KV block tables, zeroize on release | Cross-tenant read |
| Scheduling | Per-tenant quota, DRF | Noisy neighbour, DoS |
| Cache | Prefix sharing only for registered system prompts | Timing side channel |
| Audit | Content-free structured logs, hash-chained | Undetected tampering |

### 17.3 Sandboxing and secrets

MCP tool execution gets a fresh sandbox per call — never reused across sessions — with CPU, memory,
PID, and wall-clock caps, and egress only for tools explicitly marked as requiring it. Secrets on
Spark are limited to infrastructure material: the TLS server key, the client CA, and the registry
signing public key. **No user credential, OAuth token, IMAP password, or HMAC signing key exists on
the server at all** — not encrypted, not in memory, not in an env var. This is a property that can
be verified by inspection, and it should be, in CI.

### 17.4 The MOAT under local-first

The approve-then-send gate becomes **stronger**, not weaker, and this is the security highlight of
the whole migration.

Today `SHINRAI_MOAT_SECRET` lives in the server environment, so a server compromise means an
attacker can mint approval tokens for any tenant. Under local-first:

1. The model proposes an **unsigned `ActionIntent`**.
2. The desktop validates it against the frozen 10-member `ApprovalActionKind` union.
3. The **desktop** signs with an HMAC key held in the OS keychain, never transmitted.
4. The user approves; the desktop executes.

The server never possesses the ability to authorize an action. A total Spark compromise yields an
attacker the ability to *propose*, which is exactly what an untrusted model was always assumed to be
able to do. Byte-parity between the Python and Node implementations must be re-verified after the
move — the 20/20 parity suite and the save-generator 6/6 are the gate.

!!! success "The property worth stating plainly"
    Local-first converts the threat model from *"someone who knows my password"* to *"someone who
    has my unlocked device"*. On the current architecture, credentials plus network access reach the
    data. Afterwards, the data is not reachable over the network at all, because it is not there.
    The corollary is that **device security becomes the whole game**: full-disk encryption, OS user
    separation, and keychain-backed secrets are now load-bearing rather than nice to have.

---

## 18. Scaling beyond one Spark

### 18.1 What changes, and what does not

The architecture was designed so that scaling is additive. The desktop is unaffected — it already
talks to a logical endpoint, not a machine.

| Layer | One Spark | Many Sparks |
|---|---|---|
| Gateway | Single | Anycast VIP or client-side load balancing |
| Admission | Local ledgers | **Global** admission, per-node capacity |
| Scheduler | Two-level | **Three-level**: cluster → node → runner |
| Model residency | All tiers on one box | **Specialized nodes** — 26B on A, small+embed on B |
| KV pool | One pool | Per-node; **sessions pin to a node** for prefix affinity |
| Registry | Local | Shared, replicated |

### 18.2 Routing

Route on three signals, in priority order: **session affinity** (a conversation's KV lives on one
node — moving it means re-prefill, so affinity is worth a lot), **model residency** (prefer a node
where the requested model is already ACTIVE), and **load** (bandwidth headroom, not request count).

Affinity is soft, not sticky: if the affine node is saturated, re-prefill elsewhere. Because the
desktop holds the tokens, migration is always legal — the same local-first dividend that makes
preemption safe makes cluster rebalancing safe.

### 18.3 Specialization beats replication

With two Sparks the instinct is to run identical stacks and load-balance. Resist it. Better:

- **Node A** — the 26B pinned, long-context queue, large KV pool. The "deep" node.
- **Node B** — 4B and 12B, embed, rerank, OCR, vision. The "fast and wide" node.

This roughly doubles effective KV for long contexts rather than duplicating weights, and it lets
each node's CUDA graphs and batch shapes specialize. Move to homogeneous replication only when you
have enough traffic that both node types would be independently saturated.

The two boxes link over ConnectX-7 at 200 GbE. Note that this is roughly **1/10th of local memory
bandwidth**, so cross-node KV transfer is not free — another reason session affinity matters and
disaggregated prefill/decode across nodes is not attractive at this scale.

---

## 19. Monitoring

Content-free by construction: metrics carry counts, sizes, durations, and hashes — never text.

### 19.1 The metrics that matter

| Category | Metric | Alert |
|---|---|---|
| **Bandwidth** | `gpu_membw_utilization_ratio` | > 0.9 sustained 60 s |
| | `kv_read_bytes_per_step` | trend |
| **KV** | `kv_pool_utilization_ratio` | > 0.85 |
| | `kv_blocks_free`, `kv_evictions_total` | eviction rate spike |
| | `kv_prefix_cache_hit_ratio` | < 0.3 means dedup is not working |
| | `kv_zeroize_failures_total` | **any — privacy** |
| **Latency** | `ttft_seconds` p50/p95/p99 by model and class | p95 > SLO |
| | `inter_token_latency_seconds` p95 | > 100 ms |
| | `queue_wait_seconds` by queue | |
| **Batching** | `batch_size` histogram, `prefill_decode_token_ratio` | |
| | `cuda_graph_hit_ratio` | < 0.8 means the shape ladder is wrong |
| **Model** | `model_residency_state`, `model_load_seconds` | |
| | `model_thrash_ratio` | > 2 |
| **Admission** | `admissions_total{decision}` | shed rate > 1 % |
| | `degradations_total{type}` | |
| **Fairness** | `tenant_dominant_share`, `tenant_deficit_counter` | starvation |
| **Privacy** | `disk_writes_outside_tmpfs_total` | **any — must be zero** |
| | `session_ttl_reclaims_total` | |
| **Health** | `runner_restarts_total`, `oom_events_total` | any OOM |
| | `gpu_temperature`, `sm_clock_throttle_reasons` | sustained throttle |

### 19.2 Stack and tracing

Prometheus scrapes the GPU OS and each runner; Grafana dashboards mirror the categories above;
OpenTelemetry traces spans from gateway admission through queue wait, prefill, decode, and release,
with **trace IDs generated by the desktop** so a single trace covers local retrieval and remote
inference. Tempo stores traces; span attributes are strictly allowlisted to prevent prompt text from
leaking into a trace — which is the most common way a "content-free" telemetry story quietly becomes
false.

Continuous lightweight profiling (Nsight Systems on a sampled basis) is worth the overhead on a
bandwidth-bound box, because the difference between a good and bad batch shape is invisible in
aggregate metrics and obvious in a timeline.

!!! danger "The privacy metrics are not optional"
    `disk_writes_outside_tmpfs_total` and `kv_zeroize_failures_total` must alert at **any** non-zero
    value and page immediately. They are the runtime enforcement of the hard requirement; every
    other control in this document is a design intention, and these two are the measurement that
    the intention held.

---

## 20. Build sequence

!!! note "Sequencing ownership (OAD-1, 2026-08-02)"
    This §20 table is a **historical roadmap**, superseded **for sequencing only** by the
    runtime Phase 0/1/2/3 designs (`S3-M*` identifiers). GPU OS content that is
    engine-independent (ownership, multi-tenancy, MCP, retrieval) remains authoritative.
    See [OAD closure](../implementation/spark-phase3-oad-closure-2026-08-02.md).

Ordered so each phase is independently shippable and reversible, and so the highest-risk unknown —
arm64 porting — is proven before anything depends on it.

| Phase | Deliverable | Exit gate |
|---|---|---|
| **P0** | **[arm64 + sm_121 platform spike](spark-p0-spike.md)** — full spec | Q1–Q5 answered with evidence; throughput measured on the **second** call, after PTX JIT |
| **P1** | Gateway + mTLS + Model Manager + registry; one pinned model | Desktop completes a turn against Spark |
| **P2** | GRM + KV Manager with paged allocation; elastic pool | 4 concurrent sessions, no OOM, zeroization verified |
| **P3** | Admission control + queues + bandwidth ledger | Worst-case 8-user scenario meets the [§8.1](#81-eight-users-one-gpu-the-worst-case-traced) latency table |
| **P4** | Continuous batching + chunked prefill + CUDA graphs | p95 TTFT unaffected by a concurrent 200k prefill |
| **P5** | Plugin ABI + hot-swap | Model swapped under live traffic, zero dropped requests |
| **P6** | Stateless turns: client-supplied history; SessionDB off | Multi-turn recall with the server's `state.db` deleted between turns |
| **P7** | Move the signer to the desktop; remove `MOAT_SECRET` | Byte-parity 20/20; secret absent from server env |
| **P8** | Split GBrain: local index, remote embed/rerank | Recall@5 within noise of 90.3 % |
| **P9** | MCP broker + remote MCP plane | Remote tool cannot reach user data — proven by test |
| **P10** | Retrieval quality services, one at a time | Answer accuracy materially above 31.3 % |
| **P11** | Zero-Persistence Auditor in CI; privacy metrics | Spark gate: `privacy_writable_persistent_mounts` == 0 (not the refused `disk_writes_outside_tmpfs_total` name — S3-M11 / E-12) |

!!! danger "P2 is unbuildable as written (OAD-2)"
    **P2** requires paged allocation the selected engine does not have. Treat P2's exit gate as
    **superseded** by the Phase 2 slot-model baseline. P0 remains open until DGX Spark hardware
    evidence exists ([M0-b HARDWARE-BLOCKED](../implementation/spark-m0b-hardware-blocked-2026-08-02.md)).

!!! warning "Do P0 first and do not skip it"
    Every estimate in this document assumes the arm64 + Blackwell port succeeds. That is the
    largest unknown, PaddleOCR and TRELLIS are already flagged as hard, and discovering a blocker
    after building the control plane would be expensive. One week of spike de-risks the entire
    programme.

---

## 21. Design review: known gaps and open problems

A design is only trustworthy if its own failure modes are written down. This section is an
adversarial review of everything above, including two corrections to numbers I got wrong.

### 21.0 Correction: the KV cache model was linear, and the cache is not

The first draft priced KV at a flat **48 KB per token**, derived by subtracting weight size from a
figure in a `docker-compose.yml` *comment*. Two things were wrong with that.

**It used the wrong source.** `docs/DESIGN-V2-SYNTHESIS.md` §2.1 carries a live measurement —
14.44 GB weights, 3.3 GB KV at `-c 131072 -np 4 -ctk q8_0 -ctv q8_0`, dated 2026-06-07 — which is
a measurement rather than a comment, and which the compose file's own commands no longer match
(see [§21.10](#2110-your-compose-comments-describe-a-configuration-your-compose-commands-do-not-run)).

**It used the wrong shape.** Under iSWA, cache cost is `n × g + C`, not `n × k`. Solving the
two-term model against the measurement fits at `n_kv_heads = 8` with 0.6 % residual, giving
`g = 21,760 B/token` and `C = 116 MB/sequence`. The flat figure was 2.1–2.2× too pessimistic at
long context and, being flat, too *optimistic* about how cheap many small sessions are.

Three things changed downstream, and all of them matter:

| Claim | Was | Now |
|---|---:|---:|
| KV pool capacity (55 GB) | 1.12 M tokens | **2.44 M tokens** |
| Eight-user worst case | 18.8 GB / 34 % | **9.2 GB / 17 %** |
| One 200k sequence, KV read per decode step | 1.59 GB | **4.47 GB** |

The first two are good news — capacity is more than twice what was claimed. The third is not, and
it is the more important one: **it means decode at long context is KV-bandwidth-bound, not
weight-bound**, which inverts the design's intuition about where to optimize and is the reason
[§22](#22-latency-engineering) now exists.

### 21.1 Correction: prefill is quadratic, and I under-costed it

Earlier revisions of this document quoted a 200k prefill at "~30 s" and User A's TTFT at "~34 s".
That was optimistic, because it counted only the FFN term and ignored attention, which is O(n²).

| Context | Attention (global) | Attention (SWA) | FFN / MoE | **Total** | Attention share |
|---:|---:|---:|---:|---:|---:|
| 8k | 5 TFLOP | 3 | 64 | **73 TFLOP** | 7 % |
| 32k | 84 | 14 | 256 | **354 TFLOP** | 24 % |
| 100k | 819 | 44 | 800 | **1 663 TFLOP** | 49 % |
| 200k | 3 277 | 87 | 1 600 | **4 964 TFLOP** | **66 %** |

At a realistic 50–100 TFLOPS effective, a cold 200k prefill is **50–100 seconds**, not 30. Three
consequences the design must absorb:

- **Context must be priced quadratically at admission.** The bandwidth ledger correctly prices
  decode; prefill was implicitly priced linearly. A 200k request is not 2× a 100k request, it is 3×.
- **Chunked prefill becomes more important, not less** — the interleaving window is now a minute
  or more, so without it a single long-context arrival stalls everyone for that long.
- **Long-context UX depends entirely on prefix reuse.** A 100-second TTFT is tolerable once; it is
  not tolerable on every turn. See [§21.3](#213-the-re-prefill-tax-and-the-missing-delta-resume-protocol).

Everything else in the document survives this correction — it makes the case for the existing
mechanisms stronger, not weaker. But the numbers matter, and mine were wrong.

### 21.2 The largest unaddressed risk: the desktop is now a single point of data loss

This is the most serious gap, and it is created by the local-first decision itself.

Today, user state lives on a server that has `ops/ws-sqlite-consistent-backup.sh`, dual restic
repositories, and a documented restore drill. Move all permanent state to the desktop and **every
one of those protections evaporates**. A laptop that is lost, stolen, encrypted by ransomware, or
simply dropped takes with it every chat, document, embedding, approval record, and project — with
no copy anywhere.

The 2026-06-10 wipe is the precedent in your own history for exactly this failure class, and the
lesson recorded from it was *three copies of the work*. Local-first, implemented naively, takes you
back to one.

The document as written does not solve this. It needs an explicit answer, and there are only three
viable shapes:

| Option | How it works | Trade-off |
|---|---|---|
| **User-controlled local backup** | Encrypted incremental backup to NAS, external disk, or an enterprise file share | Zero new services, honours the privacy model completely; depends on user discipline, which fails |
| **Zero-knowledge backup appliance** | A **separate** on-prem box stores client-side-encrypted blobs; keys never leave the device | Reliable and automatic; the server holds ciphertext it provably cannot read |
| **Managed enterprise endpoint backup** | Existing corporate backup covers the app data directory | Free if the customer already has it; outside your control |

!!! success "Decision (2026-07-25): zero-knowledge backup appliance, with local backup as fallback"
    **Chosen approach.** A dedicated on-prem appliance stores client-side-encrypted blobs. Keys are
    generated on the device and never transmitted, so the appliance holds ciphertext it is
    cryptographically unable to read. User-controlled local backup remains available as a secondary
    target for customers who refuse any network copy.

    **It must be a distinct machine from Spark.** Spark is a stateless compute node and must stay
    that way; mixing a storage role into it would erode the property that makes the whole
    architecture defensible — and would mean a Spark compromise touched user data again.

Requirements this places on the appliance design, all of which are load-bearing:

| Requirement | Detail |
|---|---|
| Encryption | Client-side, authenticated (AES-GCM or XChaCha20-Poly1305); appliance sees ciphertext only |
| Key custody | Derived on device, held in the OS keychain; **never** transmitted |
| Key recovery | Printed/offline recovery code at enrollment — a lost key means unrecoverable backups, so this must be forced at first run, not offered |
| Metadata leakage | Blob sizes and timing are observable. Pad to size buckets; avoid filename-derived identifiers |
| Integrity | Per-blob MAC plus a signed manifest, so a tampered appliance cannot silently corrupt history |
| Restore drills | Monthly automated restore-to-scratch, matching the discipline already in your ops scripts |
| Multi-device | The same encrypted-sync channel resolves the multi-device problem; design them together |

!!! warning "Be explicit with customers about what this is"
    Your brief says the server must never store user documents. The appliance stores *encrypted*
    user documents it cannot decrypt. That is a defensible reading of the rule, but it is a reading
    — document it plainly in the security model rather than letting a customer discover it during
    an audit. The compensating control is that the encryption key demonstrably never leaves the
    device, which is verifiable by inspection.

**Multi-device is the same problem wearing a different hat.** A user with a laptop and a
workstation has state on one of them. The same encrypted-sync mechanism solves both; if you build
neither, the product silently becomes single-device-only.

### 21.3 The re-prefill tax and the missing delta-resume protocol

Stateless turns and long context are in direct tension, and the document names both without
resolving the conflict.

If the desktop supplies full history every turn and the server keeps nothing, then a 10-turn
conversation at 200k context costs **10 × 50 s ≈ 8.3 minutes of pure re-prefill** — GPU spent
recomputing something it computed a minute earlier. This would dominate all other load on the box.

The warm KV tier ([§3.1](#31-what-kv-cache-is-and-where-it-lives-on-gb10)) is the mechanism that
avoids it, but the document never specifies the protocol that lets a *stateless* server safely
reuse a *previous* turn's KV. That protocol is the missing piece:

```text
Turn N+1 request:
  prefix_hash   = H(salt_tenant, token_ids[0..k])   at block boundaries
  resume_hint   = opaque handle from turn N
  new_tokens    = token_ids[k..]

Server:
  1. Look up resume_hint in the warm tier. Verify prefix_hash matches
     the retained blocks — the hash is the correctness check, the handle
     is only a lookup key.
  2. Reply cache_hit_len = k'  (0 if evicted; the client must tolerate this)
  3. Prefill only token_ids[k'..]
```

Three properties make this safe. **The client tolerates a miss** — a cache miss is a slow turn, never
an error, so the server keeps the right to discard anything at any moment. **Nothing is durable** —
the warm tier is RAM with a TTL, so the statelessness guarantee holds; this is a cache, not storage.
And **the hash is salted per tenant**, which matters more than it looks:

!!! danger "An unsalted prefix hash is a content-probing oracle"
    A global content-addressed cache would let one tenant hash a guessed document, submit it, and
    learn from a cache hit that another tenant holds the same content. Salting per tenant makes
    hashes incomparable across tenants and closes the oracle. This is the same class of leak as the
    prefix-cache side channel in [§8.3](#83-context-lifecycle-the-privacy-critical-path), and it
    must be closed the same way.

Delta resume also collapses network cost: full replay for 100 users at 200k is ~10.7 Mbps
sustained, versus ~0.03 Mbps when only the delta is sent. That is a secondary benefit, but on WiFi
it is the difference between an instant turn and a visible pause.

### 21.4 Degradation must be capability-aware, or it will silently damage quality

[§7.2](#72-admission-control) offers "route to the 4B" as the first degradation step. Applied
uniformly, **that contradicts your own measurements.**

Your `AGENTS.md` records a head-to-head where the 26B won every Japanese-depth probe — keigo
register, grounded contract reasoning, JA summarization — while the smaller model tied only on
English reasoning, grading correctness, and tool routing. The recorded conclusion was that silently
routing correctness-critical Japanese work to a small model produces a **regression with no alarm**.

Automatic degradation would reintroduce exactly that failure, and worse, it would do so only under
load — meaning quality drops precisely when the system is busy, and the drop is invisible in
aggregate metrics.

The fix is to make degradation eligibility a property of the request, declared by the desktop:

| Task class | May degrade to a smaller model | Preferred degradation under pressure |
|---|---|---|
| JA business drafting, keigo | **No** | Queue with honest ETA |
| Grading, exam authoring | **No** | Queue |
| Legal / contract reasoning | **No** | Queue |
| Grounded doc QA (JA) | No | Context distillation |
| Grounded doc QA (EN) | Yes | Distill, then 12B |
| Summarization, triage, titles | Yes | 4B immediately |
| Tool routing / classification | Yes | 4B immediately |
| Web-research synthesis | Yes | 4B immediately |

The rule: **degrade the context before degrading the model**, and for correctness-critical Japanese
work, never degrade the model at all — make the user wait and tell them why.

### 21.5 The KV pool is heterogeneous, which the allocator design glosses over

[§3.3](#33-the-memory-layout) describes "one elastic KV pool" shared by all models. Physically that
is right; as an allocator specification it is incomplete, because `kv_bytes_per_token` differs per
model — different layer counts, head dimensions, KV quantization, and iSWA ratios. A block sized for
the 26B is not a valid block for the 4B.

Options, and the honest trade:

- **Per-model arenas with dynamic resizing** — carve the pool into per-model regions that grow and
  shrink at model-residency transitions. Simple and safe, but resizing is a stop-the-world operation
  for that model unless carefully staged.
- **Byte-granular slab allocator with per-model block classes** — one free list per block size, all
  drawn from a shared byte arena. Maximum flexibility; risks slab-level fragmentation, which is the
  very thing paging was meant to eliminate.
- **A single common block granularity** in bytes, with each model consuming an integer number of
  blocks per logical KV block. Slight internal waste, one free list, no cross-model fragmentation.

**Recommend the third.** Pick a common granularity (for example 512 KB), let each model's logical
block map to a whole number of physical blocks, and accept a few percent of internal waste in
exchange for a single uniform free list. This is the choice that keeps the elastic-pool promise
actually true across heterogeneous models rather than true only in the diagram.

### 21.6 The Grace CPU budget has no headroom

Twenty ARM cores sounds ample until they are itemized:

| Consumer | Cores |
|---|---:|
| GPU feeder threads across active runners | 6 |
| mTLS termination + gRPC for ~100 streams | 4 |
| Tokenize / detokenize if done server-side | 2 |
| OCR and vision pre/post-processing | 2 |
| MCP CPU tools (CadQuery, OpenSCAD render) | 2 |
| Container runtime, OS, network stack | 2 |
| Monitoring, scraping, logging | 1 |
| **Total** | **19 of 20** |

That is fully committed with a single core of slack, and it explains two recommendations elsewhere
that might otherwise look like preferences. Moving **tokenization to the desktop** frees 2 of the
scarcest cores on the box. Keeping **CPU-bound MCP tools capped at a low concurrency** is not
politeness — starve the GPU feeder threads and every model on the machine slows down, which
presents as mysterious GPU underutilization rather than as a CPU problem.

Add `cpu_runqueue_latency` and per-cgroup CPU saturation to the monitoring set. On this box CPU
starvation will masquerade as a GPU issue, and without that metric you will debug the wrong layer.

### 21.7 Cold-start onboarding is a multi-day event nobody planned for

Embedding throughput of ~512 chunks per 340 ms is excellent steady-state and misleading at rollout:

| Corpus per user | Chunks | GPU embed time |
|---:|---:|---:|
| 1 GB | ~500 k | ~5.5 min |
| 10 GB | ~5 M | ~55 min |
| 50 GB | ~25 M | ~4.6 h |

**One hundred users onboarding 10 GB each is ~92 GPU-hours** — roughly four days of continuous,
exclusive embedding. A big-bang enterprise rollout would either take a week or starve every
interactive user during it.

Mitigations, all of which should be in the deployment plan rather than discovered on site: stage
onboarding in cohorts; run bulk embedding on a **strict off-hours schedule** with the lowest queue
weight; make search useful before embedding completes by **indexing BM25 first** (it is local,
CPU-cheap, and needs no GPU), so users get lexical search on day one and semantic search as it
fills in; and consider a smaller, faster embedding model for the initial pass with a background
re-embed to the full model later.

### 21.8 Speculative decoding: the optimization the design omitted

Decode on Spark is bandwidth-bound and compute-idle. Speculative decoding trades exactly the
resource you have (compute) for exactly the one you lack (bandwidth), which makes it a better fit
here than on a compute-bound datacenter GPU.

With the 4B as drafter for the 26B and a 4-token draft window:

| Draft acceptance rate | Effective tokens per verify step |
|---:|---:|
| 60 % | 2.3× |
| 70 % | 2.8× |
| 80 % | 3.4× |

A 2–3× decode speedup on the primary model is the single largest performance lever available, and
the pieces are already in the design — the 4B is pinned as the degradation target, so the drafter is
resident regardless.

Two caveats. Your `AGENTS.md` records that **llama.cpp spec-decode did not engage** for the Gemma 4
QAT GGUFs (`no implementations specified for speculative decoding`), so this is contingent on the
vLLM path working where llama.cpp did not — verify it during the P0 spike rather than assuming it.
And acceptance rate is workload-dependent: it is typically high for structured or repetitive output
and lower for creative Japanese prose, so measure per task class before promising the multiplier.

### 21.9 Smaller gaps, in severity order

| # | Gap | Why it will bite | Fix |
|---|---|---|---|
| 1 | **KV quantization quality at long context** | `q4_0` on V is aggressive; error accumulates over 200k tokens and degrades needle-retrieval — the exact workload you sell | Measure long-context recall at q8/q4 vs q8/q8. Consider higher V precision above ~64k |
| 2 | **Client crash leaves orphan sequences** | Tab close is handled; a hard crash leaves TCP open and the GPU generating into the void | Application-level heartbeat plus an orphan reaper on missed deadlines |
| 3 | **Control-plane upgrades mean downtime** | Single-node GPU OS restart drops in-flight work | Drain mode: refuse new, finish in-flight, restart. Expect ~30 s; schedule it |
| 4 | **Vision activation spikes are unbounded** | A 12-page 2880 px document can blow well past the 10 GB activation budget and OOM a healthy box | Per-request activation admission for vision; cap tiles per request |
| 5 | **Tokenizer versioning vs hot-swap** | Desktop sends token IDs; a hot-swap to a model with a different tokenizer silently corrupts every in-flight context | Bind tokenizer hash to the model alias; server rejects mismatched IDs |
| 6 | **Thermal and power on a desktop-form box** | Spark is a small ~240 W machine, not a rack server. Sustained multi-user load will throttle, presenting as gradual unexplained slowdown | Alert on sustained `sm_clock_throttle_reasons`; validate cooling before capacity promises |
| 7 | **Prometheus cardinality** | Per-tenant labels × 100+ tenants × many metrics explodes series count | Aggregate per-tenant into histograms; keep per-tenant detail in traces |
| 8 | **`retry_after` thundering herd** | Uniform hints make every shed client return simultaneously | Jittered `retry_after`; exponential backoff client-side |
| 9 | **No admission fairness across *devices* of one user** | Quotas are per tenant; one user on three machines gets 3× | Quota on the user identity, apportioned across devices |
| 10 | **Model licence compliance at swap time** | Hot-plug makes it trivial to load a model whose terms forbid the deployment | Manifest carries `license`; registry refuses unapproved terms |

### 21.10 Your compose comments describe a configuration your compose commands do not run

Found while re-deriving the KV model, and worth fixing regardless of Spark, because it means the
repository currently misinforms anyone planning capacity from it.

`deploy/llm-stack/docker-compose.yml` carries header comments describing the genius as
*"Gemma 4 26B-A4B QAT, 256K × 2, 41.8 GB"*. The `-m` flag in the same block loads
`/models/gemma4-e4b/gemma-4-E4B-it-Q4_K_M.gguf` at `-c 131702`. Those are different models at
different context sizes. Meanwhile `docs/DESIGN-V2-SYNTHESIS.md` §2.1 and `ops/ws-llm-switch.sh`
both describe the production genius as `/models/gemma4-qat/gemma-4-26B_q4_0-it.gguf` at
`-c 131072 -np 4`.

The most likely history is that the E4B path is a CPU dev stand-in for a workstation without the
GPU — the active service is named `shristyverse-llm-cpu` and runs `-ngl 0`, which supports that —
and that the commented GPU block was edited to match at some point while its comments were left
describing the original 26B configuration.

Three consequences:

- **Anyone sizing hardware from the compose comments will size for the wrong model.** That is
  precisely the error this document made, and it propagated into a memory budget.
- **The 41.8 GB figure has no traceable provenance.** The measured ledger in DESIGN-V2-SYNTHESIS is
  22.0 GB total for the genius. Nothing reconciles the two, and only one of them cites a date.
- **`-c 131702` looks like a typo for `131072`.** It is accepted, so it will never fail loudly; it
  just makes the slot arithmetic non-round.

Fix before the port: make the comments match the commands, or delete the comments. Treat
`docs/DESIGN-V2-SYNTHESIS.md` §2.1 as the single source of truth for model sizing, since it is the
only artifact carrying measured values with a date, and have the P0 spike re-measure and re-anchor
it on Spark.

### 21.11 What would change my recommendation

Stating the falsifiers, so this design can be tested rather than believed:

- **If the P0 spike shows vLLM cannot run on arm64 + sm_121**, the plugin ABI stands but the primary
  runner becomes llama.cpp, and you lose real PagedAttention. Chunked prefill and elastic KV would
  then have to be built on llama.cpp's slot model, which is materially weaker — that would be the
  single biggest blow to this architecture.
- **If measured effective prefill throughput is below ~50 TFLOPS**, 200k context is not viable as an
  interactive feature at all. Cap supported context at 64k and lean much harder on retrieval and
  distillation. Measure this in P0.
- **If QAT int4 measurably degrades Japanese quality on your corpus**, the memory budget must be
  rebuilt around the 12B as the primary model, since BF16 26B does not fit under any arrangement.
- **If typical conversations turn out to be short**, the warm-KV tier and delta-resume protocol are
  over-engineering and should be deferred in favour of shipping the basics.
- **If the measured per-sequence constant `C` is materially above 116 MB**, concurrency is limited
  by session *count* rather than token budget, and the admission controller must be rewritten to
  price sequences rather than tokens. This is the failure mode that would bite hardest under the
  many-small-sessions load an enterprise rollout actually produces.
- **If `q4_0` V-cache measurably degrades long-context retrieval**, the 17 % decode gain in
  [§22.2](#222-the-highest-leverage-latency-knob-is-kv-quantization) is unavailable at exactly the
  context lengths that need it, and the bandwidth ledger tightens by that much.

---

## 22. Latency engineering

The corrected numbers in [§21.0](#210-correction-the-kv-cache-model-was-linear-and-the-cache-is-not)
and [§21.1](#211-correction-prefill-is-quadratic-and-i-under-costed-it) change where the time
actually goes, so this section reworks latency as a first-class concern rather than a property that
falls out of good scheduling.

The central mistake to avoid is applying one optimization list uniformly. **Time-to-first-token is
dominated by a different term in each of three regimes**, and an optimization that transforms one
regime is rounding error in another.

### 22.1 Three latency regimes

| Regime | Example workload | TTFT | What dominates | Highest-leverage lever | Realistic gain |
|---|---|---:|---|---|---|
| **Fast lane** (< 4k) | Triage, title generation, `/suggest`, routing | ~290 ms | **Fixed overhead** — round trips, batch windows, scheduler ticks | Collapse round trips, remove queue waits | **~4×** |
| **Grounded chat** (8–32k) | Cited answers, document Q&A | 1.0–4.4 s | Prefill, with ~250 ms of avoidable overhead on top | Prefill overlap + prefix reuse + speculative decoding | **25–40 %** |
| **Long context** (100k+) | Whole-document reasoning | 19–100 s | **Prefill, quadratically** | Prefix reuse / delta-resume — nothing else comes close | **20–50×** on repeat turns |

Prefill cost at 75 effective TFLOPS, for reference: **2k → 0.16 s · 8k → 0.7 s · 32k → 3.7 s ·
100k → 19 s · 200k → 60 s.**

!!! note "Read this before optimizing anything"
    The fast lane is where users notice responsiveness most — it fires on every keystroke-adjacent
    interaction — and it is *entirely* overhead. There is no model work to speed up. Conversely,
    shaving 200 ms off a 200k prefill is meaningless. Spend effort by regime.

### 22.2 The highest-leverage latency knob is KV quantization

Because decode at long context is KV-bandwidth-bound rather than weight-bound
([§3.4](#34-the-gpu-resource-manager)), the amount of cache read per step *is* the inter-token
latency. Dropping V from `q8_0` to `q4_0` cuts the linear term by 24 %:

| Config | KV read/step (8 × 32k) | Step | Per-user | Aggregate |
|---|---:|---:|---:|---:|
| `-ctk q8_0 -ctv q8_0` | 6.63 GB | 35.3 ms | 28 tok/s | 227 tok/s |
| `-ctk q8_0 -ctv q4_0` | 5.29 GB | 30.4 ms | **33 tok/s** | **263 tok/s** |

That is a 17 % throughput gain for a one-line flag change, and it simultaneously buys 24 % more
pool capacity. It is the cheapest win in the document.

!!! warning "The tension you must measure, not assume"
    The contexts that gain most from `q4_0`'s bandwidth savings are long ones — and long ones are
    exactly where V-quantization error accumulates and degrades needle-in-haystack retrieval, which
    is the capability you sell. **Do not resolve this by intuition.** Measure long-context recall at
    `q8/q8` versus `q8/q4` on your own corpus, then set the policy per context band (for instance
    `q4_0` below 64k, `q8_0` above) rather than globally. This is listed as a P0-adjacent
    measurement in [§21.9](#219-smaller-gaps-in-severity-order).

### 22.3 Collapse the retrieval round trips into one call

Today's grounded turn makes **three sequential calls** to the compute plane: embed the query,
rerank the candidates, then chat. Each pays a round trip, a queue admission, and a batching window,
and each is strictly serialized because the next depends on the previous.

Replace them with **one `/ground_and_generate` call** carrying the query text and the locally
retrieved candidate passages. The server embeds, reranks, assembles, and begins prefill without ever
returning to the client. This removes two round trips and two admissions — and, more importantly,
lets the server overlap the rerank with prefill, which the split API makes impossible.

The privacy properties are unchanged: candidates were already leaving the desktop for reranking, the
server still holds them only for the duration of the request, and the desktop still owns selection
and the index.

### 22.4 Overlap prefill with reranking — and order your prompt template to allow it

This is the least obvious win, and it depends on a decision most teams make for readability rather
than for speed.

A prompt has a **static prefix** (system persona, tool schemas, conversation history) that is known
the instant the user hits send, and a **volatile suffix** (retrieved chunks) that is not known until
reranking finishes ~180 ms later. If the prefix comes first in the template, the server can start
prefilling it immediately and splice the suffix in when it arrives — hiding the entire rerank behind
work it was going to do anyway.

If the template puts retrieved context *before* the conversation — which is extremely common,
because it reads more naturally — then **nothing can be prefilled early**, because changing any
earlier token invalidates every KV entry after it.

!!! tip "Prompt template ordering is a latency decision, not a formatting one"
    Order every template **most static first, most volatile last**: system persona → tool schemas →
    conversation history → retrieved chunks → user turn. This single convention buys three things at
    once: it enables prefill/rerank overlap, it maximizes the cross-turn prefix cache hit rate
    (because the unchanged head of the prompt stays byte-identical), and it makes the delta-resume
    protocol in [§21.3](#213-the-re-prefill-tax-and-the-missing-delta-resume-protocol) tractable.
    Retrofitting this later means invalidating every cached prefix, so decide it before launch.

### 22.5 Delete the fixed overheads

Individually small, collectively the entire fast-lane budget:

| Overhead | Cost | Fix |
|---|---:|---|
| Embed micro-batch window | 10 ms | A **batch-1 interactive lane** with a captured CUDA graph, separate from the throughput-batching lane. Single foreground queries must never wait to be batched with someone else's |
| Rerank batch window | 5 ms | Same treatment |
| Scheduler L1 tick wait | 0–50 ms (avg 25) | **Event-driven admission for the interactive class.** Admit immediately when headroom exists; let the periodic tick handle rebalancing and fairness, not first admission |
| Two extra round trips | ~4 ms LAN, ~40 ms WiFi | Fuse the call ([§22.3](#223-collapse-the-retrieval-round-trips-into-one-call)) |
| TLS handshake per turn | 2 RTT + ARM crypto | **Long-lived pooled mTLS connections** with keepalive and gRPC multiplexing. Never handshake on a user-visible path |
| Re-tokenization server-side | 5–20 ms at long context | Desktop already sends token IDs; ensure the gateway does not decode and re-encode |

Net effect on the measured budget: **fixed overhead falls from ~253 ms to ~29 ms.**

| Turn type | Current TTFT | Optimized TTFT | Change |
|---|---:|---:|---|
| Fast lane, 2k | ~291 ms | ~69 ms | **4.2× faster** |
| Grounded chat, 8k | ~993 ms | ~769 ms | 23 % faster |
| Long context, 200k cold | ~60 s | ~60 s | unchanged — prefill dominates |
| Long context, 200k warm prefix | ~60 s | ~1–2 s | **~40×** via delta resume |

### 22.6 Warm predictively, using human think time

Model load is 4–15 s from cold. That cost is only visible if it lands *after* the user acts. The
desktop knows the user's intent several seconds early and should say so:

- User opens a PDF in the viewer → hint the OCR and vision models warm.
- User focuses the composer in a session with a long history → hint the genius warm and, if the
  prefix is not cached, begin speculative prefix prefill at priority zero (it is already in the
  scheduler's class table for exactly this).
- User opens the meetings pane → hint ASR warm.

These are advisory `POST /warm` hints the scheduler is free to ignore under pressure. They carry no
user content — only a model alias — so they are privacy-neutral. The gain is the difference between
a 15-second stall and none.

### 22.7 Perceived latency is not measured latency

Two of these are free and neither changes a single millisecond of compute:

- **Render retrieved sources immediately.** Retrieval is local and completes in ~20 ms, long before
  the first token. Showing the citations the answer will be built from turns a 4-second blank screen
  into a 20 ms acknowledgement plus a progressive answer — and it doubles as a trust surface, since
  the user sees the evidence before the claim.
- **Stream prefill progress for long contexts.** A 60-second prefill with no feedback reads as a
  hang. The same 60 seconds with honest progress reads as work.

### 22.8 What to instrument

Latency cannot be optimized from a single TTFT number, because it hides which of the three regimes
is misbehaving. Emit these as separate histograms, labelled by regime and model:

`queue_wait` · `admission_time` · `prefix_cache_hit_ratio` · `prefill_tokens_computed` (as distinct
from prefill tokens *requested* — the gap is the cache win) · `prefill_time` · `time_to_first_token`
· `inter_token_latency` · `kv_bytes_read_per_step` · `rerank_time` · `model_load_time` ·
`degradation_events`.

`prefix_cache_hit_ratio` and `kv_bytes_read_per_step` are the two most diagnostic and the two most
often missing. The first tells you whether the long-context strategy is working at all; the second
tells you why inter-token latency moved when nothing else appeared to change.

---

## 23. Worst-case scenarios

[§15](#15-risks-bottlenecks-and-failure-modes) lists risks and
[§21](#21-design-review-known-gaps-and-open-problems) reviews the design. This section does
something different: it traces **specific bad days end to end** and asks whether the architecture
survives them. Several do not, as written. The first is a direct contradiction between two parts of
the design that each look correct in isolation.

### 23.1 Warm KV and "hundreds of users" are mutually exclusive

[§21.3](#213-the-re-prefill-tax-and-the-missing-delta-resume-protocol) argues that KV must be kept
warm between turns, because otherwise every turn re-prefills and long context is unusable.
[§1.5](#15-capacity-envelope-what-hundreds-of-users-means) argues the machine serves many concurrent
users. **Both cannot be true at the same time, and nothing in the design reconciles them.**

The arithmetic is brutal and unavoidable:

| Users held warm at 32k | KV required | Pool is 55 GB |
|---:|---:|---|
| 30 | 24.4 GB | fits |
| 67 | 54.5 GB | exactly full, zero headroom |
| 100 | **81.2 GB** | **does not fit** |

Warm KV is not a cache in the usual sense — a cache miss here costs 3.7 seconds at 32k and 60
seconds at 200k, so evicting is not a small penalty, it is the difference between a usable and an
unusable product. But warm entries occupy the exact bytes that new admissions need.

This has to become an explicit, stated policy rather than an emergent behaviour of the eviction
code. The defensible shape:

- **Warm KV is a privileged resource with its own budget**, carved from the pool (say 40 %) and
  never allowed to starve admission. Admission draws from the remainder.
- **Warm entitlement is earned, not universal.** A user with a 200k context that took 60 seconds to
  prefill has a far stronger claim than a user with a 4k chat that re-prefills in 100 ms. Rank warm
  entries by **re-prefill cost saved per byte held**, which is a computable quantity, and evict from
  the bottom. This naturally protects exactly the sessions that need protecting.
- **Publish the eviction to the client.** When a session's warm KV is reclaimed, tell the desktop.
  It can then warn the user that the next turn will be slow, or pre-emptively distill the context.

!!! danger "The uncomfortable consequence"
    If your deployment target is genuinely 100 concurrent grounded users on one Spark, **long
    context cannot be a general feature** — it has to be a rationed one, granted to a handful of
    sessions at a time. Sell 200k context as a capability the *system* has, not as one that every
    user has simultaneously. Deciding this before launch is much cheaper than discovering it when a
    customer's 80th user makes everyone else slow.

### 23.2 Correlated arrival: 9 a.m. Monday

The capacity model assumes arrivals are independent. Enterprise usage is the opposite: everyone
starts work at the same time, returns from lunch at the same time, and rushes the same deadline.

One hundred users opening the app inside a five-minute window, each with one grounded first turn:

| First-turn size | Prefill backlog | vs 5-min window | vs 1-min window |
|---|---:|---:|---:|
| 8k | 70 s of GPU | 23 % — absorbed | 117 % — queue forms |
| 32k | **366 s of GPU** | **122 % — permanent backlog** | 610 % — collapse |

At 32k the machine cannot clear the morning burst *at all* within the burst window; the queue grows
faster than it drains, and the last user's TTFT is measured in minutes. Nothing in the current
admission design prevents this — it sheds and retries, so the load simply returns.

Three mitigations, in order of value:

- **Pre-warm the burst.** The pattern is completely predictable. At 08:50, begin speculative prefix
  prefill for sessions that were active yesterday, at priority zero. Turning the burst into work
  already done is the only mitigation that removes the load rather than reshaping it.
- **Admit by cost, and let short turns overtake.** A 700 ms prefill should not queue behind a 60
  second one. This is what chunked prefill enables — make sure the queue policy actually exploits it
  rather than running FIFO within the class.
- **Degrade the first turn deliberately.** During a detected burst, cap first-turn grounding to the
  top few chunks. A 4k first turn is 5× cheaper than a 32k one and the user is unlikely to notice on
  turn one.

### 23.3 The departing employee: local-first has no revocation story

This is the scenario most likely to lose an enterprise deal, and it is created by the architecture
rather than by any bug.

Today, revoking a departing employee is a server-side account disable, and their data stays on the
server. Under local-first, **every document, chat, embedding and approval record they ever touched
is already on their laptop**. Disabling their account stops them reaching the Spark. It does not
remove a single byte of the corporate data they hold, and the desktop app is explicitly designed to
work with local state.

For a Japanese enterprise buyer — the customer this product is built for — "our data leaves with the
employee" is a harder objection than any latency number. The architecture must have an answer before
the first sales conversation, not after:

| Control | What it gives you | What it does not |
|---|---|---|
| **Full-disk encryption, enforced by MDM** | Data at rest is unreadable on a lost or stolen device | Nothing against an employee who still has the password |
| **App-level encryption with a key bound to the identity provider** | Revoking the account renders the local store cryptographically inert at next unlock | Nothing if the device stays offline and unlocked |
| **MDM remote wipe** | Actual deletion, when the device checks in | Requires enrolment and connectivity |
| **Key lease with mandatory renewal** | Local store self-locks if it cannot renew within N days | Introduces an offline time limit — a real product trade-off |

**Recommend layering all four**, with the key lease as the load-bearing one: derive the local
store's encryption key from a short-lived lease the desktop renews against the Spark, so an
un-renewed device becomes unreadable after the lease expires. This preserves offline use for a
bounded window while giving IT a genuine revocation lever. It also directly answers the
e-discovery and audit questions, which local-first otherwise makes almost impossible.

### 23.4 Zero-knowledge backup has an unrecoverable key-loss problem

The backup appliance in [§21.2](#212-the-largest-unaddressed-risk-the-desktop-is-now-a-single-point-of-data-loss)
solves data loss by encrypting client-side so the appliance never sees plaintext. That property
creates a new failure that is worse than the one it fixes, because it is silent until the worst
possible moment.

**If the user forgets the passphrase, the backup is mathematically unrecoverable.** Not
"inconvenient" — gone. And it fails at exactly the moment the user needs it, having appeared to work
perfectly for two years. Every consumer product that has shipped naive zero-knowledge backup has
learned this the same way.

Escrow is the obvious fix and it breaks the guarantee, so the resolution has to be a split:

- **Shamir secret sharing, 2-of-3**: one share on the user's device, one held by enterprise IT, one
  in a sealed offline store. Recovery needs two parties to cooperate, so IT alone cannot read user
  data, and no single loss is fatal. This is the right default for enterprise.
- **Printed recovery code at setup**, verified by requiring the user to re-enter it once before the
  first backup completes. Cheap, and it converts a silent failure into a visible one.
- **Periodic recovery drills.** A backup that has never been restored is a belief, not a backup.
  The 2026-06-10 wipe is the precedent in your own history — the lesson recorded from it was three
  copies *and* restore drills, and only the first half has made it into this design.

### 23.5 Indirect prompt injection through retrieved documents

The agent runtime has tools. The RAG pipeline injects retrieved document text into the model's
context. Those two facts combine into an attack the current design does not address.

A document uploaded by any colleague — or received by email and ingested automatically, which the
Factory RFQ flow does by design — can contain text crafted to read as instructions. When it is
retrieved as evidence, the model sees attacker-controlled text inside its own context window and may
act on it. Your `AGENTS.md` records that web content is fenced as UNTRUSTED. **Retrieved document
chunks are not, and they should be.**

What limits the damage today is the moat: the ten mutating actions require human approval, so an
injected instruction to send an email surfaces as an approval draft rather than a sent message. That
is a genuinely strong control and it is why this is serious rather than catastrophic. But it does
not cover everything:

- **Read tools are not moat-gated.** An injection can direct the agent to search the user's own
  brain for sensitive content and quote it into a document the attacker will later read.
- **The approval UI shows an action, not its provenance.** A user approving a plausible-looking
  email draft has no signal that its content originated in an untrusted chunk.
- **Automatic ingest widens the surface.** Anything that ingests without a human in the loop lets an
  external party place text into the retrieval corpus.

The fixes are all cheap relative to the risk: fence retrieved chunks with the same UNTRUSTED
delimiters as web content; keep provenance on every chunk through to the approval UI so the human
sees *"this draft cites content from an externally-received document"*; and treat instruction-like
patterns in retrieved text as a signal worth flagging rather than silently passing through.

### 23.6 "The desktop stays useful offline" needs to be true, not assumed

[§15](#15-risks-bottlenecks-and-failure-modes) mitigates the single-point-of-failure risk with
"desktop stays useful offline". As written, that is close to false. The desktop owns the *data* but
none of the *compute* — no LLM, no embeddings, no reranking, no OCR. When the Spark is unreachable
the user can read old chats and open files. Nothing else works.

For a single-Spark on-prem deployment this means one machine's failure is a total outage for every
user, and Spark is a small desktop-form box, not redundant rack hardware.

Two honest options, and they should be chosen deliberately rather than left implicit:

- **Accept it and engineer around it**: a documented RTO, a cold-spare Spark, an unambiguous offline
  banner rather than spinners and timeouts, and a queue that holds user intent to replay on
  reconnect. Cheapest, and adequate for many buyers.
- **Make the claim true**: ship a small local model (a 1–4B, which fits comfortably on a modern
  laptop) plus local embeddings, so search and basic drafting survive an outage. This is a
  meaningful engineering commitment, but it converts the strongest objection to on-prem — "what
  happens when the box dies" — into a demo.

### 23.7 One upload can consume 25 minutes of GPU

A 2000-page PDF is a normal enterprise document — a contract archive, a year of filings, a
maintenance manual. Ingesting it costs roughly **20 minutes of OCR plus 5 minutes of embedding**,
and it arrives while other people are trying to chat.

The batch class exists to absorb this, but the design does not say what happens at the boundaries,
and both boundaries are bad:

- **Batch never preempted** → one upload degrades interactive latency for 25 minutes.
- **Batch always preempted** → during business hours the job never finishes, and the user who
  uploaded at 10 a.m. still has no searchable document at 5 p.m., with no explanation.

The resolution is a **guaranteed minimum batch share** — batch gets, say, 10 % of steps even under
interactive pressure, so it always progresses — combined with **honest progress reporting** ("page
340 of 2000, about 18 minutes remaining") and **partial availability**, making pages searchable as
they complete rather than at the end. Partial availability matters most: it turns a 25-minute wait
into a 30-second one for the pages the user actually cares about.

### 23.8 Agentic workflows defeat per-request fairness

Dominant Resource Fairness allocates between *requests*. An agent workflow is not a request — it is
twenty or fifty sequential requests, each individually modest and individually admitted.

A user running one agentic task therefore receives many times the GPU share of a user having a
conversation, entirely within the rules, and no fairness violation is ever recorded because every
individual admission was fair. Under load this is indistinguishable from a denial-of-service by a
legitimate user, and it will be reported as "the system is slow" rather than as anything diagnosable.

Fairness has to be accounted at the **workflow** level: issue a workflow ID at the first request,
propagate it through every downstream call, and charge consumption against the workflow's budget
rather than the request's. When the budget is exhausted the workflow is throttled, not killed —
it continues at low priority. This also gives the runaway-loop protection in
[§15](#15-risks-bottlenecks-and-failure-modes) row 9 a server-side backstop, rather than trusting
the desktop's iteration budget.

### 23.9 You cannot debug what you are not allowed to see

The privacy model forbids persisting user content. Support therefore has no prompts, no retrieved
chunks, and no generated outputs. When a user reports *"it gave me the wrong answer about the lease
termination clause"*, there is nothing to look at.

This will be discovered by the support organization in week one, and the failure mode is predictable
and damaging: someone will add "temporary" debug logging of prompts to diagnose a customer issue,
and the privacy guarantee will be quietly broken by the people trying hardest to help.

Build the sanctioned path before someone builds the unsanctioned one:

- **User-initiated diagnostic bundles.** The user clicks "report this answer"; the *desktop* — which
  legitimately holds the data — packages the prompt, chunks, response, and trace, shows the user
  exactly what will be sent, and transmits only on explicit consent. Data flows because the owner
  chose to send it, which is entirely consistent with the model.
- **Content-free server traces by default**: token counts, cache hit or miss, model version, timings,
  scheduler decisions. Enough to diagnose *performance* without a byte of content.
- **A Zero-Persistence Auditor test that fails CI on prompt logging**, so the "temporary" fix cannot
  merge.

### 23.10 Version skew across a desktop fleet

A hundred desktops will never be on the same version. Users defer updates, laptops sit offline for
weeks, and IT staggers rollouts on purpose. The server, meanwhile, is upgraded in one step.

The design already catches the sharpest edge — tokenizer hash binding
([§21.9](#219-smaller-gaps-in-severity-order) row 5) — but three others are unguarded, and each
fails silently rather than loudly:

| Skew | Silent failure |
|---|---|
| **Prompt template changed server-side** | Every cached prefix from older clients misses; latency degrades fleet-wide with no error |
| **Model alias repointed** | Old clients get different answers to identical questions, with no way to tell |
| **Protocol field added** | Old clients ignore it; new server assumes it was honoured |

Make the contract explicit: the desktop sends its version and template hash with every request; the
server advertises a supported range and **refuses cleanly outside it** rather than degrading; and
model aliases are versioned so a client can pin one for the duration of a conversation. A clean
refusal with "please update" is a far better outcome than subtly wrong answers.

### 23.11 A single GPU fault takes down every session

An uncorrectable ECC error or an Xid fault kills the CUDA context. Every resident model, every KV
block, and every in-flight sequence for **all** users dies at once — then the models reload from
cold, which is 4–15 seconds each and considerably longer for all of them together.

This is inherent to one GPU, so the goal is graceful behaviour rather than prevention: detect the
fault and fail every in-flight request with a distinct retryable error instead of hanging; restore
models in priority order so the primary chat model is serving before the vision model starts
loading; have desktops replay automatically, which they can because they own the state; and monitor
correctable-ECC rates, since a rising rate often precedes an uncorrectable one by days.

### 23.12 Multi-device is unsolved

A user with a laptop and a desktop has two independent local stores and no server copy to reconcile
them. Nothing in the design addresses this, and users will hit it immediately — they will make a
chat on one machine, look for it on the other, and not find it.

Three shapes, none free:

- **Declare single-device** and enforce it. Honest, simple, and a real product limitation.
- **Backup-mediated sync** — the encrypted backup appliance becomes the sync point. Reuses
  infrastructure you already need, but only converges as often as backups run, and needs conflict
  rules.
- **CRDT sync between devices.** Correct and continuous, but a significant piece of engineering and
  the wrong thing to start with.

Backup-mediated sync is the pragmatic middle, but the decision must be explicit — because the answer
determines whether the local store's schema needs change tracking, and retrofitting that is
expensive.

### 23.13 Severity matrix

| # | Scenario | Likelihood | Impact | Addressed today? |
|---|---|---|---|---|
| 23.1 | Warm KV vs concurrency contradiction | **Certain** | Design cannot meet both stated goals | **No — needs an explicit policy** |
| 23.3 | Departing employee retains all data | **Certain** | Loses enterprise deals | **No** |
| 23.5 | Injection via retrieved documents | High | Data exfiltration; moat limits blast radius | Partially — moat only |
| 23.4 | Backup key loss | Medium | Total, silent, unrecoverable | **No** |
| 23.2 | Monday-morning burst | High | Minutes-long TTFT | Partially — shedding, not prevention |
| 23.9 | Undebuggable by design | **Certain** | Privacy guarantee erodes from inside | **No** |
| 23.6 | Offline claim overstated | Certain when Spark fails | Total outage | Stated, not engineered |
| 23.7 | Large ingest starves interactive | High | 25 min of degradation | Partially — batch class exists |
| 23.8 | Workflow-level unfairness | Medium | Unattributable slowness | **No** |
| 23.10 | Fleet version skew | **Certain** | Silent wrong answers | Partially — tokenizer only |
| 23.12 | Multi-device | Certain if not declared | User-visible data loss | **No** |
| 23.11 | GPU fault | Low | Total outage, recoverable | Partially |

The four marked **Certain / No** — the warm-KV contradiction, employee revocation, debuggability,
and multi-device — are not bugs to fix later. Each is a decision that changes what gets built, and
each is far cheaper to settle now than after the local store has a schema and a customer.

---

## Related

- [Desktop Runtime](desktop-runtime.md) — the client half: who owns the state this server refuses to keep
- [Architecture review — 2026-07-25](spark-architecture-review-2026-07-25.md) — the production
  readiness gap analysis of this document, with 22 P0 items and a remediation plan
- [Spark stateless compute](spark-stateless-compute.md) — component-by-component classification of
  what is LOCAL, SERVER STATELESS, or SPLIT, plus the port registry and migration sequence
- [Files, Ingest & RAG pipeline](../pipelines/files-rag.md) — the retrieval path this redesigns
- [Corporate RAG results](../evaluation/corporate-rag-results-2026-07-25.md) — the 31.3 % / 90.3 %
  baseline every new service must beat
