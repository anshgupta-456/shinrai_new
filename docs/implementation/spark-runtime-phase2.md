---
title: Spark Runtime — Phase 2 GPU runtime design
description: The implementation specification for Phase 2. Process split, GPU initialisation, the engine-resident memory authority, the first Gemma 4 plugin, real KV accounting, streaming, failure recovery, and a nine-milestone implementation plan. No implementation code.
date: 2026-07-27
last_updated: 2026-07-27
---

# Spark Runtime — Phase 2 GPU runtime design

| Field | Value |
|---|---|
| Milestone | **Phase 2 — GPU runtime and the first inference engine** |
| In scope | GPU runtime · runtime lifecycle · GPU initialisation · runtime abstraction · plugin runtime · plugin loader · runner abstraction · the first Gemma 4 plugin · scheduler integration · memory budget · admission · streaming · metrics · health · diagnostics · Docker GPU image · configuration · startup · shutdown · failure recovery |
| Explicitly out of scope | Desktop · OCR · vision · speech · embedding · reranker · Hermes · workflow engine · MCP · retrieval |
| Baseline | [Phase 1 foundation](spark-runtime-phase1.md), complete: 634 tests, `mypy --strict` clean, 7/7 import-linter contracts |
| Authority | [Architecture Revision 2026-07-27](../architecture/spark-architecture-revision-2026-07-27.md) > [Implementation Feasibility Review](../architecture/implementation-feasibility-review-2026-07-26.md) > [GPU OS](../architecture/spark-gpu-os.md) > [stateless compute](../architecture/spark-stateless-compute.md) > [desktop runtime](../architecture/desktop-runtime.md) > [architecture review](../architecture/spark-architecture-review-2026-07-25.md) > [P0 spike](../architecture/spark-p0-spike.md) |
| Target | **Gemma 4, 4-bit quantized, plugin-based, one resident engine.** The runtime stays model-agnostic; Gemma 4 is the first plugin |
| GPU budget | **128 GB**, never intentionally exceeded |

!!! danger "Phase 2 cannot name its engine on day one, and this design does not pretend otherwise"
    The [Phase 0 Completion Report](../architecture/spark-phase0-completion-2026-07-27.md) returned
    **NOT READY** with four blockers, of which two decide the engine: **Q1** (does vLLM serve on
    arm64 + `sm_121`) and **Q1b** (can it consume the Gemma 4 int4 artifact this project actually
    ships). Neither is answered, and no measurement exists.

    This document is therefore written to be **correct under either engine**. The runner ABI already
    abstracts the choice — that is what it is for — and every place where the two engines diverge is
    named as a **fork point** rather than resolved by assumption. Milestone **M0** is the spike,
    executed; **M1 and M2 need no GPU** and run in parallel with it; nothing after M2 starts until
    M0 reports.

---

## 1. Executive summary

Phase 1 built a control plane that can carry a request end to end against a runner that computes
nothing. **Phase 2 replaces "computes nothing" with a GPU, and that single substitution changes
three things structurally**: memory becomes real, the allocator lives in a different process from
the scheduler, and failure becomes something that happens to a process rather than to a function
call.

The design follows from
[B1](../architecture/implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate):
a memory manager cannot own memory it does not allocate. The GPU Resource Manager therefore moves
into the process that calls the allocator, and admission reaches it over a local socket as an
authority that can refuse. Every memory method in Phase 1 is already `async` for exactly this
reason, so **no call site changes** — the implementation behind `MemoryBudgetManager` changes, and
`bootstrap/container.py` constructs a different object.

**Four decisions define Phase 2.** Each is load-bearing and each is cheap now and expensive later:

| # | Decision | Consequence if deferred |
|---|---|---|
| 1 | **The engine lives in a separate distribution, `spark_engine`, not a thirteenth `spark.*` package** | Adding `spark.engine` forces weakening the import-linter contract that keeps every control-plane module provably GPU-free, and mutating `APPROVED_LAYERS`. A second distribution keeps both tripwires intact and unchanged |
| 2 | **The KV pool ceiling is derived from what the engine actually pre-allocated, never from configuration alone** | vLLM pre-allocates its pool at startup from `gpu_memory_utilization`; the GRM cannot allocate blocks inside it. A configured figure that disagrees with the engine's is an advisory ledger wearing a new hat |
| 3 | **Every ABI-breaking change lands in M1, before a real runner exists** | `LoadProfile` needs an argv set, `RunnerStats` needs a bandwidth field, and `ScheduledRequest` needs to carry its lease. Each is free while `NullRunner` is the only implementation and an `ABI_VERSION` bump afterwards |
| 4 | **When the engine dies, admission fails closed — it never falls back to a local ledger** | A control plane that keeps admitting against a remembered number after the authority is gone has re-created B1 precisely, and it does so at the worst possible moment |

**Phase 1 left two real defects on the request path.** Both are invisible today because `NullRunner`
holds no memory, and both are fatal the day a GPU is behind them:

- **The admission reservation is never released.** `AdmissionController` reserves KV and the lease
  reaches nothing — `ScheduledRequest` has no field to carry it, so the scheduler loop cannot free
  it. Only the 60-second TTL sweeper reclaims it. Under real KV at any load, the pool is consumed by
  reservations belonging to requests that finished.
- **The runner's session is released only when the client supplied a session id.** The gateway
  synthesises `ses-<request_id>` when one is absent and the runner charges KV under that name, but
  `_wrap_stream` releases `ctx.session`, which is `None` in exactly that case. Every session-less
  request leaks a KV entry inside the runner.

`_wrap_stream` even carries a `del memory` — a placeholder for the release that was never written.
Closing both is **M5**, and the exit gate proves it with a leak test rather than a code review.

**The memory model is unchanged and now becomes enforceable.** 112 GB allocatable, 6 GB untouchable
reserve, 29.5 GB weights ceiling, 12 GB activation ceiling, **60 GB KV pool**, 4.5 GB slack. Phase 1
already implements the pool ceilings and the boot check; Phase 2 makes the numbers describe device
memory instead of a ledger, and M3 replaces the 112 GB assumption with a measurement.

**The plugin stays model-agnostic, and this is machine-checked.** `test_no_model_specific_logic.py`
fails CI if the string `gemma` appears anywhere in `src/`. Gemma 4 enters as a signed `model.yaml`
on a read-only mount, and the only Gemma-specific artefact Phase 2 produces is that manifest — which
lives in the registry, not in the runtime.

**Nine milestones.** M0 selects the engine by measurement. M1 and M2 complete the ABI and split the
process, both on x86 CI with no GPU. M3–M6 bring up the device, the first plugin, real KV and
streaming. M7–M9 are the image, failure recovery, and the exit gate.

---

## 2. Objectives

| # | Objective | Measured by |
|---|---|---|
| O-1 | A request completes end to end against a **real Gemma 4 int4 model** on GPU, streamed, with a full decision log | Exit gate ([§28.2](#282-the-phase-2-exit-gate)) |
| O-2 | The GRM **owns the memory it accounts for**, in the process that allocates it | The ledger and `nvidia-smi` agree within 5 % under load (M-9) |
| O-3 | The runtime **never intentionally exceeds 128 GB** | Boot refuses an over-committed budget; no OOM under the worst-case load profile |
| O-4 | The runtime contains **no model-specific logic** | `test_no_model_specific_logic.py` green; `spark.*` imports no engine library |
| O-5 | A **second model family is a manifest drop**, not a code change | A second manifest — any family — enables, serves and swaps with no diff outside `/models` |
| O-6 | **KV is reclaimed promptly**, on completion, cancellation and client disconnect | Leak test: N requests leave zero outstanding leases and zero runner sequences |
| O-7 | **Engine death is survivable** and never silently degrades correctness | Kill the engine mid-stream: admission fails closed, the control plane stays live, recovery is automatic and logged |
| O-8 | Every Phase 1 invariant **still holds** | 634 existing tests green; 7/7 import-linter contracts kept; no `free_bytes()` on the Protocol |

### 2.1 Non-objectives

Stated so scope creep is visible. Phase 2 does **not** deliver: continuous-batching tuning, CUDA
graph capture beyond what the engine does natively, chunked-prefill policy, the bandwidth ledger,
preemption, multi-model residency, hot-swap under live traffic, OCI plugin pull, mTLS, or any
non-LLM runner. Each has a named seam and a later phase.

---

## 3. Scope

### 3.1 In scope, mapped to deliverables

| # | Scope item | Where it lands |
|---|---|---|
| 1 | GPU runtime | `spark_engine` distribution ([§4.2](#42-the-two-distribution-split)) |
| 2 | Runtime lifecycle | [§6](#6-startup-lifecycle), [§7](#7-shutdown-lifecycle) |
| 3 | GPU initialisation | [§6.3](#63-gpu-initialisation-m3) |
| 4 | Runtime abstraction | `EngineHost` + `DeviceProbe` ([§24.3](#243-new-engine-side-interfaces)) |
| 5 | Model plugin runtime | Unchanged from Phase 1 + the argv gate ([§10](#10-plugin-runtime)) |
| 6 | Plugin loader | `models.registry`, unchanged. Artifact resolution extends it ([§10.3](#103-the-plugin-loader-and-artifact-resolution)) |
| 7 | Model runner abstraction | The five-method ABI, unchanged, plus two additive fields ([§24.1](#241-abi-changes-all-additive-all-in-m1)) |
| 8 | First Gemma 4 plugin | A signed `model.yaml` + the engine-native runner ([§10.4](#104-the-first-gemma-4-plugin)) |
| 9 | Scheduler integration | [§11](#11-scheduler-integration) |
| 10 | Memory budget implementation | [§12](#12-memory-management) |
| 11 | Admission implementation | [§13](#13-admission-flow) |
| 12 | Streaming implementation | [§14](#14-streaming-flow) |
| 13 | Runtime metrics | [§18](#18-metrics) |
| 14 | Runtime health | [§17](#17-health) |
| 15 | GPU diagnostics | [§17.3](#173-gpu-diagnostics) |
| 16 | Docker GPU image | [§15](#15-docker-architecture) |
| 17 | Runtime configuration | [§16](#16-configuration) |
| 18 | Startup sequence | [§6](#6-startup-lifecycle) |
| 19 | Shutdown sequence | [§7](#7-shutdown-lifecycle) |
| 20 | Failure recovery | [§20](#20-failure-handling) |

### 3.2 What Phase 2 inherits and must not disturb

Phase 1 is the baseline. These are load-bearing and Phase 2 changes none of them:

`RequestContext` and the content-free invariant · the absence of `free_bytes()` on
`MemoryBudgetManager` · lease fences and the TTL sweeper · the nine-state residency machine and its
`READY → ABSENT` prohibition · manifest strictness and fail-closed parsing · the asymmetric 5 %
reconciliation rule · alias indirection · three probe kinds · the zero-persistence auditor · the
decision log · one scheduler loop · the per-tenant token bucket · every import-linter contract.

---

## 4. Architecture

### 4.1 What changes, in one sentence each

| Component | Phase 1 | Phase 2 |
|---|---|---|
| `MemoryBudgetManager` | `InMemoryBudgetManager`, in the API process, counting a configured budget | `RemoteBudgetClient` in the API process → `CudaBudgetManager` in the engine process, counting device memory it allocated |
| `ModelRunner` | `NullRunner`, in-process, computes nothing | An engine-native runner, in the engine process, loading Gemma 4 int4 |
| `RunnerFactory` | Builds a `NullRunner` per digest | Requests a load from the engine host and returns a proxy |
| Process topology | One process | Two: `spark-api` and `spark-engine` |
| KV pool | A configured number in a ledger | A number **reported by the engine** after it pre-allocated, reconciled against configuration |
| Failure | An exception | A dead process, a broken socket, and a state machine |
| Deployment | One image, any architecture | Two images; the engine one is arm64 + CUDA |

### 4.2 The two-distribution split

**The most consequential structural decision in Phase 2, and it improves on the migration steps in
the architecture revision.** That document proposed adding an engine package to `spark`, then
updating `APPROVED_LAYERS` and narrowing the "no GPU" import-linter contract to exempt it. That
works, and it is the wrong shape: it weakens two tripwires in order to accommodate the exact thing
they were built to detect.

**Instead: a second distribution.** `spark_engine` is a sibling package in the same repository, with
its own `pyproject.toml`, its own image, and a dependency on `spark.interfaces` and `spark.common`
only.

```text
projects/spark/
├── pyproject.toml                  the control plane. Unchanged deps
├── src/spark/                      12 packages. UNCHANGED — no thirteenth
└── engine/
    ├── pyproject.toml              depends on: spark (interfaces+common), the engine library
    ├── Dockerfile                  arm64 + CUDA base
    └── src/spark_engine/           MAY import torch / vllm / llama_cpp
```

What this buys, precisely:

| Property | Outcome |
|---|---|
| `test_package_layout.py` | **Unchanged.** Still exactly twelve `spark.*` packages |
| `"Phase 1 has no GPU"` contract | **Unchanged, and still protects every control-plane module.** `torch` in `spark.scheduler` still fails CI, forever |
| New contract | `spark_engine` may import only `spark.interfaces`, `spark.common`, and engine libraries. It may **not** import `spark.scheduler`, `spark.gateway`, `spark.models`, `spark.memory`, `spark.config` |
| Control-plane CI | Still runs on x86, on any machine, with no GPU |
| `test_no_model_specific_logic.py` | Extended to cover `spark_engine/src` too. The engine is where the temptation to write `if gemma:` actually lives |

The contract that Phase 1's "no GPU" rule protected is not "Phase 1 has no GPU" — it is **"the
control plane is independent of the accelerator."** That claim should survive Phase 2 unweakened,
and a second distribution is how.

### 4.3 Process topology

```mermaid
flowchart TB
    subgraph DESKTOPS["Desktops · own all permanent state"]
        D1["Desktop A"]
        D2["Desktop B"]
    end

    subgraph SPARK["DGX Spark · 128 GB unified"]
        subgraph API["Process: spark-api · no CUDA, any arch"]
            GW["Gateway · ASGI · SSE"]
            ADM["Admission<br/><i>the single final authority on admitting</i>"]
            SCHED["Scheduler loop · queues · fairness"]
            MM["Model Manager · registry · aliases · residency"]
            RBC["RemoteBudgetClient<br/><i>a MemoryBudgetManager that is a socket</i>"]
            EC["EngineSupervisor<br/><i>spawn · handshake · watch · restart</i>"]
            HEALTH["Health aggregator"]
            OBS["Observability · decision log"]
            HG["Hostguard · zero-persistence auditor"]
        end

        subgraph ENG["Process: spark-engine · arm64 + CUDA"]
            IPC["IPC server · UDS"]
            GRM["CudaBudgetManager<br/><b>the authority. Allocates what it accounts for</b>"]
            DEV["DeviceProbe · sm_121 · allocatable · bandwidth"]
            RUN["Gemma 4 runner<br/>five-method ABI"]
            ENGINE[("Inference engine<br/>vLLM or llama.cpp<br/><i>selected at M0</i>")]
        end

        MOUNT[("/models :ro<br/>manifests · weights · signatures")]
        TMPFS[("tmpfs /tmp<br/>the only writable path")]
    end

    D1 -->|HTTP/SSE| GW
    D2 -->|HTTP/SSE| GW
    GW --> ADM --> SCHED --> MM
    ADM -->|"try_reserve()"| RBC
    RBC -.->|"UDS · length-prefixed frames"| IPC
    IPC --> GRM
    GRM --> ENGINE
    MM -->|"load · execute · release"| RBC
    EC -.->|"spawn · SIGTERM · watch"| ENG
    RUN --> ENGINE
    DEV --> GRM
    HEALTH --- EC
    HG --> HEALTH
    ENG -.->|read-only| MOUNT
    API -.-> TMPFS
    ENG -.-> TMPFS

    style ENG stroke-dasharray: 5 5
    style GRM fill:#2d3748,color:#fff
```

Two things are worth reading off the diagram. **Admission does not model memory** — it asks an
authority that can refuse, and the authority is on the other side of a socket in the process that
calls `cudaMalloc`. And **`spark-api` never imports CUDA**: the dashed boundary is a process
boundary, not a module boundary, which is what keeps the control plane buildable anywhere.

### 4.4 The IPC transport

| Property | Decision | Why |
|---|---|---|
| Transport | **Unix domain socket** in tmpfs | No network stack, no port to expose, no TLS to terminate. The two processes are always co-located by construction |
| Framing | Length-prefixed msgpack | Small payloads, one round trip. JSON is fine too; the choice is not load-bearing and should be measured, not argued |
| Concurrency | One multiplexed connection, request/response with correlation ids | A connection per request would make the admission path pay a connect on every call |
| Timeout | Every call carries a deadline; the admission budget is **200 ms total** | Phase 1 risk 4 already names this. M3 measures it; if the round trip exceeds budget, batch the reservation with the dispatch call |
| Failure | A broken socket is **not** an error to retry blindly — it is an engine-state transition | [§20](#20-failure-handling) |
| Payloads | Ids, byte counts, digests, enums. **Never prompt text over the reservation channel** | The content-free invariant extends to IPC. Only `execute` carries content, and it carries it once |

!!! warning "The admission latency budget is a real constraint, not a target"
    Admission has 200 ms and now makes a cross-process call inside it. On a local socket with a
    small payload this should be well under a millisecond, but *should* is the word the P0 spike
    exists to delete. **M3 measures it.** If it does not fit, the fallback is already known: fuse
    the reservation into the dispatch call so the round trip is paid once per tick rather than once
    per request.

---

## 5. Runtime diagram

The component graph, with ownership and the direction of every dependency. Only `bootstrap` and the
engine's own composition root construct concrete types.

```mermaid
flowchart BT
    subgraph IFACE["spark.interfaces — the shared contract, imported by both processes"]
        I_MEM["MemoryBudgetManager<br/>KVBudget · KVCostModel · KVSpecSource"]
        I_RUN["ModelRunner — 5 methods<br/>LoadProfile · RunnerStats"]
        I_LIFE["Component · HealthProvider"]
    end

    subgraph APIP["spark-api"]
        A_ADM["AdmissionController"]
        A_LOOP["SchedulerLoop"]
        A_MM["ModelManager"]
        A_RBC["RemoteBudgetClient"]
        A_RPX["RemoteRunnerProxy"]
        A_SUP["EngineSupervisor"]
        A_BOOT["bootstrap.container"]
    end

    subgraph ENGP["spark_engine"]
        E_SRV["IpcServer"]
        E_GRM["CudaBudgetManager"]
        E_DEV["DeviceProbe"]
        E_RUN["GemmaRunner<br/><i>engine-native, model-agnostic</i>"]
        E_BOOT["engine.bootstrap"]
    end

    A_ADM --> I_MEM
    A_LOOP --> I_RUN
    A_MM --> I_RUN
    A_MM --> I_MEM
    A_RBC -.implements.-> I_MEM
    A_RPX -.implements.-> I_RUN
    E_GRM -.implements.-> I_MEM
    E_RUN -.implements.-> I_RUN
    A_BOOT --> A_RBC
    A_BOOT --> A_RPX
    A_BOOT --> A_SUP
    E_BOOT --> E_GRM
    E_BOOT --> E_RUN
    E_BOOT --> E_DEV
    E_SRV --> E_GRM
    E_SRV --> E_RUN
    A_RBC -.UDS.-> E_SRV
    A_RPX -.UDS.-> E_SRV

    style IFACE fill:#2b6cb0,color:#fff
    style E_GRM fill:#2d3748,color:#fff
```

**The shape to notice:** `spark.interfaces` is imported by both processes and implemented on both
sides. `RemoteBudgetClient` and `CudaBudgetManager` are two implementations of one Protocol, and the
contract test suite Phase 1 already ships runs against both. That is what makes the process boundary
a deployment detail rather than an architectural one.

---

## 6. Startup lifecycle

### 6.1 The corrected sequence, extended for two processes

Phase 1's sequence, with the engine inserted where its dependencies require. Stage numbers continue
from the [Phase 0 report §6.4](../architecture/spark-phase0-completion-2026-07-27.md#64-runtime-startup-sequence),
which corrected five defects in the originally proposed order.

```text
spark-api                                       spark-engine
─────────────────────────────────────────       ──────────────────────────────────────
 1  Configuration      resolve · validate · freeze
 2  Logging            structlog · redaction
 3  Metrics            Prometheus or Null
 4  Host assertions    swap off · hibernate masked · coredumps off · rootfs ro
                       FAIL CLOSED — production stops here if violated
 5  Health registry    components self-register
 6  EngineSupervisor   spawn ─────────────────►  1  Configuration (same files, own slice)
                                                  2  Logging · metrics
                                                  3  DeviceProbe
                                                     · CUDA present · compute capability
                                                     · ALLOCATABLE MEASURED, not assumed
                                                     · bandwidth microbenchmark
                                                     FAIL CLOSED on capability mismatch
                                                  4  CudaBudgetManager
                                                     built from MEASURED allocatable
                                                  5  IpcServer bind (UDS, 0600)
 7  Handshake     ◄───── device report ─────────  6  READY: report device facts
                       reconcile measured allocatable against configured total
                       FAIL CLOSED if configured > measured
 8  Memory        RemoteBudgetClient — the authority is now reachable
 9  Plugin discovery    scan /models :ro · parse manifests strictly
10  Signature verification    production refuses unsigned
11  Model registration  arch gate · ABI gate · FORBIDDEN-FLAGS GATE
12  Reserve weights     declared bytes, before a runner exists
13  Load          ─────── LoadProfile(argv, kv grant) ──►  7  engine loads Gemma 4 int4
14  Reconcile     ◄────── actual_bytes + KV capacity ────  8  report measured footprint
                       5 % rule · KV pool ceiling set FROM THE ENGINE'S REPORT
15  Warm-up            manifest-declared shapes
16  Readiness → alias flip   only now does a client name resolve
17  Scheduler          queues · fairness · admission · the one loop
18  Identity           production fails closed here without mTLS
19  Gateway            bind LAST
20  LIVE               /health/live answers
21  READY              only when a model can serve
```

### 6.2 Why the order is the order

Five orderings are load-bearing; the rest is convenience.

| Ordering | Reason it cannot move |
|---|---|
| Host assertions (4) **before** anything allocates | A swap check that runs after the KV pool exists has already failed to prevent what it exists to prevent |
| Engine spawn (6) **before** memory (8) | The authority lives in the engine. Building a budget client before there is anything to call it on means holding a socket to nothing |
| Device probe (E3) **before** the budget (E4) | The budget is built from *measured* allocatable. Building it from configuration and validating later is the same defect as an advisory ledger |
| Weights reserved (12) **before** load (13) | A runner that allocates first and asks second is a runner the budget cannot refuse |
| Gateway binds **last** (19) | Anything earlier accepts a request the runtime cannot yet answer, and answers it with a 500 rather than a readiness signal |

### 6.3 GPU initialisation (M3)

`DeviceProbe` runs once, in the engine process, before the budget exists. It is the only component
permitted to query the device directly, for the same reason `hostguard` is the only one permitted to
query the host: concentrating it makes it reviewable and mockable.

| Check | Method | On failure |
|---|---|---|
| CUDA runtime present | Driver query | `StartupError`, exit 78 |
| Compute capability | Report it; compare against every manifest's `runtime.compute` | Not fatal at probe time — it is a per-manifest gate at stage 11 |
| Architecture | Report it; compare against `runtime.arch` | Same |
| **Allocatable memory** | Allocate-and-free probe plus driver report. **The measured number, not 128 GB and not the configured total** | Reported to the API process at handshake |
| Unified-memory coherence | Allocate a large buffer, confirm coherent CPU/GPU access | `StartupError` — the memory model assumes it |
| Bandwidth | Sustained microbenchmark, recorded as a gauge | Not fatal. Recorded, because every decode estimate scales linearly with it |
| Swap | Confirm disabled, independently of the API-side check | `StartupError` in production. tmpfs spilling to swap is a privacy violation |

!!! important "The handshake reconciliation is a fail-closed gate, not a log line"
    If the engine measures less allocatable memory than `total_device_bytes` claims, **the runtime
    refuses to start.** The alternative — start anyway and log a warning — means every admission
    decision for the life of the process is computed against memory that does not exist, and the
    first symptom is an OOM kill under load. This is the mechanism that turns
    [M-1](../architecture/spark-phase0-completion-2026-07-27.md#82-the-plan) from a measurement into
    an enforced invariant.

---

## 7. Shutdown lifecycle

Reverse construction order, every stage deadline-bounded, every stage individually survivable if
skipped. `Component.stop(deadline)` cannot express an unbounded shutdown — deliberately — and Phase 2
adds a process to kill, which is the one new failure mode.

```text
 1  Gateway            stop accepting; in-flight requests keep their stream
 2  Scheduler loop     stop dispatching; drain what is queued or reject it with SHUTTING_DOWN
 3  Model Manager      drain each READY model to the deadline; report abandoned work honestly
 4  Runner sessions    release every live sequence; receipts are the audit record
 5  Leases             release; the budget refuses new reservations from the moment draining starts
 6  Engine process     SIGTERM → wait → SIGKILL at the deadline
 7  Health             report STOPPED; the last thing to go quiet
```

| Property | Rule |
|---|---|
| Deadline | `server.shutdown_grace_ms`, default 10 s, split across stages by the shutdown orchestrator |
| Engine termination | **SIGTERM, then SIGKILL at the deadline.** A hung engine must not hold the shutdown open — the process is exiting and every byte goes with it |
| Lease release | Deliberately *not* walked on the exit path in Phase 1, and that stays correct. The device memory goes with the process |
| Zeroization | KV holds decoded user content. `release(zeroize=True)` on every sequence, and the receipt records whether it happened |
| Crash-consistency | There is nothing to be consistent about. Spark holds no durable state; that is the entire point of the plane |

!!! note "Clean shutdown is an optimisation, never a correctness requirement"
    If the process is SIGKILLed, the device memory is reclaimed by the driver and the desktop
    retries. Every stage above exists to make that path *nicer*, not to make it *safe* — it is
    already safe, because Spark owns no permanent state.

---

## 8. Model lifecycle

Unchanged from Phase 1 in shape. Three stages gain real behaviour, and one gains a gate that Phase 1
declared and could not enforce.

```mermaid
sequenceDiagram
    autonumber
    participant OP as Operator / bootstrap
    participant MM as ModelManager (api)
    participant REG as PluginRegistry
    participant BUD as RemoteBudgetClient
    participant GRM as CudaBudgetManager (engine)
    participant RUN as Runner (engine)

    OP->>MM: enable(digest)
    MM->>REG: entry(digest)
    REG-->>MM: manifest + signed
    Note over MM: VALIDATING — nothing acquired, free to abandon
    MM->>MM: arch gate · ABI gate · FORBIDDEN-FLAGS GATE (new in M4)
    MM->>BUD: try_reserve(WEIGHTS, manifest.weight_bytes)
    BUD->>GRM: reserve
    alt denied
        GRM-->>BUD: Denial(reason)
        MM->>MM: → ABSENT. Nothing leaked
    else granted
        GRM-->>BUD: Reservation(lease, fence)
        Note over MM: RESERVED
        MM->>RUN: load(LoadProfile{digest, argv, kv_grant, lease, fence})
        Note over MM: LOADING
        RUN->>RUN: map weights · engine init · pre-allocate KV
        RUN-->>MM: LoadResult{actual_bytes, KV capacity, description}
        Note over MM: WARMING
        MM->>MM: reconcile declared vs actual — 5 % rule
        MM->>GRM: commit(lease, actual_bytes)
        MM->>GRM: set KV ceiling FROM the engine's reported capacity
        alt reconciliation fails
            MM->>GRM: release(lease, zeroize=True)
            MM->>MM: → QUARANTINED. Only an operator clears it
        else clean
            MM->>RUN: warm-up prompts (manifest-declared)
            MM->>MM: → READY
            MM->>MM: alias flip — one compare-and-swap
        end
    end
```

### 8.1 What Phase 2 adds to the lifecycle

| Stage | Phase 1 | Phase 2 |
|---|---|---|
| Validate | Arch and ABI gates | **+ the forbidden-flags gate.** The resolved argv is checked against `policy.forbidden_flags` before any byte is reserved |
| Reserve | A ledger entry | A device reservation the engine will honour |
| Load | `NullRunner` returns the declared figure | The engine maps weights and **measures** what it took |
| Reconcile | Compares two numbers that agree by construction | Compares a claim against a measurement. This is the first phase in which the 5 % rule can actually fire |
| Publish | `kv_pool_bytes=Bytes(0)` in the `LoadProfile` | A **real KV grant**, and the reported capacity sets the pool ceiling |
| Disable | Releases the ledger entry; logs that device memory returns only on process exit | **Terminates the runner process.** B8: object deletion does not return memory |

!!! danger "`disable()` must kill a process, and Phase 1 says so in a log line"
    `ModelManager.disable` currently emits
    `note="ledger_released_device_memory_returns_on_process_exit"` on every call. That warning is a
    Phase 2 to-do written into the runtime. With one resident LLM the case is nearly moot — the
    model never unloads — but the code path exists, an operator can call it, and it must do what it
    claims. **M8.**

---

## 9. Runtime state machine

Phase 2 introduces a **second** state machine, and keeping it distinct from the first is the point.

- **Residency** (Phase 1, nine states) answers *what is in memory*, per model.
- **Engine state** (new) answers *is there a device-side process at all*.

Conflating them would mean an engine restart looked like nine simultaneous model failures, and a
quarantined model looked like a dead engine.

```mermaid
stateDiagram-v2
    [*] --> ABSENT
    ABSENT --> SPAWNING: supervisor starts the process
    SPAWNING --> HANDSHAKING: UDS connected
    SPAWNING --> FAILED: spawn failed / timeout
    HANDSHAKING --> DEVICE_READY: device report reconciled
    HANDSHAKING --> FAILED: capability mismatch · allocatable < configured
    DEVICE_READY --> SERVING: a model reached READY
    SERVING --> DRAINING: shutdown or operator drain
    SERVING --> LOST: socket broken · process exited unexpectedly
    DEVICE_READY --> LOST: same
    LOST --> SPAWNING: restart, with backoff
    LOST --> FAILED: restart budget exhausted
    DRAINING --> ABSENT: process exited cleanly
    FAILED --> [*]: operator intervention
```

| State | Admission | Readiness | Notes |
|---|---|---|---|
| `ABSENT` | Refuse `NO_ROUTE` | not ready | Before spawn, or after clean shutdown |
| `SPAWNING` | Refuse | not ready | Bounded by a spawn timeout |
| `HANDSHAKING` | Refuse | not ready | The reconciliation gate lives here |
| `DEVICE_READY` | Refuse `NO_ROUTE` | **live, not ready** | Device up, no model loaded. Normal during a rollout |
| `SERVING` | **Admit** | ready | The only state that serves |
| `DRAINING` | Refuse `SHUTTING_DOWN` | not ready | In-flight work finishes |
| `LOST` | **Refuse, fail closed** | not ready | The authority is unreachable. See below |
| `FAILED` | Refuse | not ready | Terminal without an operator |

!!! danger "`LOST` must never fall back to a local ledger"
    The tempting behaviour when the engine dies is for the API process to keep admitting against the
    last known budget so the service "stays up". That is
    [B1](../architecture/implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)
    reconstructed exactly — an advisory ledger describing memory nobody owns, at the moment it is
    least likely to be right. **`LOST` fails closed.** The desktop gets a 503 with a machine-readable
    reason and a retry hint: a worse minute, and a much better hour.

---

## 10. Plugin runtime

### 10.1 What does not change

The ABI is **exactly five methods** and stays five. The conformance suite is seventeen checks and
stays authoritative — *a behaviour not in that tuple is not part of the contract*. Manifest
strictness, the closed `RunnerKind` set, alias indirection, the residency machine and the
reconciliation rule are unchanged.

The property Phase 2 must preserve above all: **the runtime contains no model-specific logic.**
Gemma 4 is a `model.yaml`. `test_no_model_specific_logic.py` enforces it, and M1 extends that test
to cover `spark_engine/src` — which is where the pressure to write `if family == "gemma"` will
actually appear, because that is where engine flags live.

### 10.2 The two additive ABI fields

Both are breaking changes to a frozen dataclass, both are free today, and both are an
`ABI_VERSION` bump the day after a real runner exists. **They land in M1, before M4.**

| Field | On | Why now |
|---|---|---|
| `engine_args: tuple[str, ...]` | `LoadProfile` | The enforcement point `policy.forbidden_flags` has never had. `--swa-full` on Gemma 4 iSWA is **6× KV footprint and 6× step time** — the most expensive wrong flag in the stack, with a declared control that cannot currently fire |
| `bandwidth_bytes_per_step: Bytes` | `RunnerStats` | The [§4.4 ABI table](../architecture/spark-gpu-os.md#44-the-model-plugin-abi) contracts `Stats()` to return a bandwidth estimate; the dataclass has never carried one. The ledger itself is P3, but the *field* must exist before conformance runs against a real runner |

### 10.3 The plugin loader and artifact resolution

`models.registry` is unchanged: read-only mount, strict parsing, minisign verification, digest
addressing. Phase 2 adds one concern it has never had — **the manifest must resolve to an artifact
the selected engine can actually open.**

| Step | Owner | Behaviour |
|---|---|---|
| Discover | `FilesystemPluginSource` | One entry per directory with `model.yaml`. Unchanged |
| Parse | `ManifestParser` | Strict, fail-closed. Unchanged |
| Verify | `PluginRegistry` | Production refuses unsigned. Unchanged |
| **Resolve argv** | **New — `plugins.args`** | Build the engine invocation from `runtime.runner`, `resources.quantization`, `capabilities.max_context`, `policy.max_context_per_session`. **A table keyed by `RunnerKind`**, never by family |
| **Gate argv** | **New — `ModelManager`** | Intersect the resolved argv with `policy.forbidden_flags`. Non-empty → refuse **before** reserving |
| **Open** | Engine runner | A format the engine cannot consume is `LoadFailure.ARTIFACT_CORRUPT` with a specific code, not a crash |

!!! warning "Argv resolution is where model-specific logic will try to enter"
    A table mapping `RunnerKind → flag template`, parameterised by manifest values, is
    model-agnostic. A branch on `metadata.family` is not. The distinction is not stylistic: the
    moment the resolver knows what Gemma is, adding a second family stops being a manifest drop and
    O-5 is lost. Review this file specifically.

### 10.4 The first Gemma 4 plugin

The deliverable is **a manifest and a signature**, plus an engine-native runner that is not
Gemma-specific.

```text
/models/gemma4-26b-a4b-qat@sha256:<64 hex>/
├── model.yaml          the entire contract — the only Gemma-specific artefact Phase 2 produces
├── weights/            format determined by M0 / Q1b
├── tokenizer/
└── SIGNATURE           minisign over the manifest digest
```

The manifest is the one in [§4.4](../architecture/spark-gpu-os.md#44-the-model-plugin-abi), with
corrections this programme has already established:

| Field | Value | Source |
|---|---|---|
| `runtime.min_abi` | `1` — an **integer**, not `"v1"` | The schema declares a strict positive int; the reference document's `v1` is refused with `wrong_type` (C6) |
| `resources.kv_bytes_per_token` | `21_760` | Solved against the live 2026-06-07 measurement. **Re-measure on Spark (M-5)** |
| `resources.kv_seq_const_bytes` | `115_964_416` | Same. **Re-measure (M-6)** |
| `policy.forbidden_flags` | `["--swa-full"]` | Now actually enforced |
| `runtime.arch` / `runtime.compute` | `[arm64]` / `[sm_121]` | Confirmed by `DeviceProbe` at stage 11 |

!!! important "If M0 answers Q1b with a re-quantization, Q3 and Q4 must re-run"
    A different quantization is a different model for both memory and quality purposes. The KV
    coefficients above are solved for int4 weights with `q8_0` KV; re-quantizing to satisfy an engine
    invalidates them, and the Japanese quality gate was measured on the original weights. **This is
    a fork point, and it is why M0 gates M4.**

---

## 11. Scheduler integration

### 11.1 What changes

Almost nothing, which is the intended result of Phase 1. One loop, one authority, one queue set, the
token bucket. The scheduler never learns that a GPU exists.

| Concern | Change |
|---|---|
| `AdmissionController` | **No signature change.** `KVSpecSource` now resolves to a real manifest instead of `None`, so requests are priced and admitted rather than refused `NO_ROUTE` |
| `SchedulerLoop` | **Lease release wired** ([§11.2](#112-the-defect-the-loop-must-close)). Otherwise unchanged |
| `CapabilityRouter` | **`get_capabilities` finally wired.** It is optional in Phase 1 and passed `None`, so capability matching silently never runs. With a real manifest it must, or a Japanese request can route to an English-only model |
| `DispatchBudget` | Gains a per-model concurrency cap from `policy.max_concurrent_sequences` — declared and unconsumed today |
| Fairness | Unchanged. Token bucket over prompt tokens. The FLOP-based cost model (C2) stays deferred |

### 11.2 The defect the loop must close

**The highest-severity carry-over into Phase 2: two independent leaks on the same path.** Both are
invisible with `NullRunner` and both are fatal with a GPU.

```text
LEAK 1 — the admission reservation is never released
  AdmissionController.evaluate()  reserves KV, receives Reservation(lease, fence)
  ScheduledRequest                has no field to carry a lease
  SchedulerLoop._tick()           cannot release what it cannot see
  _wrap_stream()                  carries `del memory` — a placeholder for the release
  ⇒ every ADMITTED request holds its reservation until the 60 s TTL sweeper reclaims it

LEAK 2 — the runner session is released only when the client supplied a session id
  generate.py    ExecuteRequest.session = ctx.session or SessionId(f"ses-{request_id}")
  runner         charges KV under ExecuteRequest.session
  _wrap_stream   `if ctx.session is not None: await runner.release(ctx.session)`
  ⇒ a request without session_id leaks a KV entry inside the runner, permanently
```

**The fix, in M5:**

| # | Change | Proven by |
|---|---|---|
| 1 | `ScheduledRequest` carries `lease: LeaseId \| None` and `fence: int`, set by admission | The reservation is reachable from the loop |
| 2 | `_wrap_stream` releases **the lease** in `finally` — `del memory` becomes the release it stood in for | Leak test: N requests → zero outstanding leases |
| 3 | `_wrap_stream` releases **`req.payload.session`**, not `ctx.session` | Leak test: N session-less requests → zero runner sequences |
| 4 | Release is idempotent across cancellation, deadline and client disconnect | `finally` runs on exhaustion, exception and generator close; conformance already requires idempotent `release` |
| 5 | The TTL sweeper becomes a **backstop with an alarm**, not the mechanism | A reclaimed lease logs at WARNING and increments a counter; a non-zero rate under normal load is a bug |

Item 5 is the one worth arguing for. The sweeper already logs and counts, and today those events are
normal. After M5 they must be *abnormal* — the difference between a backstop and a mechanism is
whether anyone is alarmed when it fires.

---

## 12. Memory management

### 12.1 The budget, restated

Unchanged from the [architecture revision §6](../architecture/spark-architecture-revision-2026-07-27.md#6-updated-resource-budget--128-gb).
All figures decimal GB. Phase 1 already implements the ceilings and the boot check; Phase 2 makes
them describe device memory.

| Region | Size | Configured as | Class |
|---|---:|---|---|
| Host OS + Grace + page cache | 10.0 GB | — | Outside `total_device_bytes` |
| CUDA context, cuBLAS, fragmentation | 6.0 GB | — | Outside |
| **`total_device_bytes`** | **112.0 GB** | `112_000_000_000` | **Validated against the measured probe at handshake** |
| Safety margin, never allocated | 6.0 GB | `reserve_bytes` | Fixed |
| Weights, all tiers | 29.5 GB | `weights_pool_bytes` | Reserved whether or not a tier is loaded |
| Activation + runner overhead | 12.0 GB | `activation_pool_bytes` | Bounded by prefill width |
| **KV pool** | **60.0 GB** | `kv_pool_bytes` | **Upper bound; the effective ceiling comes from the engine** |
| Unallocated slack | 4.5 GB | — | Held against the activation measurement |

### 12.2 The KV ownership problem, and its resolution

**The subtlest design question in Phase 2, which the architecture documents gesture at without
settling.**

vLLM pre-allocates its KV pool at startup from `gpu_memory_utilization` and manages blocks
internally. The GRM cannot allocate a block inside that pool — it has no handle on it. So who owns
KV?

**Resolution: the engine owns the physical blocks; the GRM owns admission against a logical ledger
whose ceiling is set from what the engine actually pre-allocated.**

```text
boot:      config says kv_pool_bytes = 60 GB       (an upper bound / a statement of intent)
engine:    pre-allocates, reports actual capacity  (the truth)
handshake: ceiling = min(configured, reported)
           reported < configured × (1 − tolerance) → LOG LOUDLY, degrade readiness
           reported > configured                   → clamp to configured, never expand
runtime:   admission prices two-term and reserves against the ceiling
```

Three properties follow, each closing a specific failure:

| Property | Closes |
|---|---|
| The ceiling never exceeds what the engine holds | Admitting work into blocks that do not exist — an OOM inside the engine that admission believed it had prevented |
| The ceiling never exceeds configuration | An over-generously configured engine silently consuming the weights and activation budget |
| A material shortfall is loud | The ledger and the device diverging quietly, which is [M-9](../architecture/spark-phase0-completion-2026-07-27.md#82-the-plan) and rated blocker-class rather than a tuning issue |

This is the declared-versus-actual reconciliation the codebase already applies to weights, applied
to KV. That it falls out of an existing idiom is the argument that it is the right shape.

### 12.3 `CudaBudgetManager`

Replaces `InMemoryBudgetManager` behind an unchanged Protocol. **Every decision rule is inherited,
not rewritten** — pool ceilings, the untouchable reserve, the per-tenant share, the lease limit, the
over-run tolerance, expiry, fences. Phase 1's own docstring makes the promise: *"Phase 2 replaces
only the part that touches the device."*

| Aspect | Phase 1 | Phase 2 |
|---|---|---|
| Backing | An integer ledger | The ledger **plus** the device allocations it corresponds to |
| `try_reserve` | Decrements a counter | Decrements, and for weights performs the allocation the reservation promises |
| `commit` | Records the actual figure | Records the **measured** figure. The 5 % rule can now fire for real |
| `release(zeroize=True)` | Logs when a caller declines zeroize on KV | **Actually zeroizes.** KV holds decoded user content |
| `check_fence` | Exists, deliberately off the Protocol | Checked **inside the allocator, on the same critical section as the write** — exactly as Phase 1's docstring specifies |
| `snapshot()` | Ledger view | Ledger view **plus** the device figure, so divergence is observable (M-9) |

The `free_bytes()` prohibition stands and matters more now than it did: a caller that can read free
memory and then allocate is the defect B1 names, and in Phase 2 there is a real allocator behind it.

### 12.4 Reserve and safety margin under measurement

`reserve_bytes` is 6 GB and is never allocated. Its job is to make failure a *denial* rather than an
OOM kill — fragmentation, allocator overhead and the cost of failing gracefully come out of it.

Phase 2 adds one behaviour: the reserve is validated against reality. If the device reports less
free memory than outstanding-plus-reserve, that is a divergence, reported as `DEGRADED` readiness
with a specific reason rather than silently absorbed.

---

## 13. Admission flow

### 13.1 The path, with the process boundary marked

```mermaid
sequenceDiagram
    autonumber
    participant C as Desktop
    participant GW as Gateway (api)
    participant AD as Admission (api)
    participant FB as Fairness (api)
    participant BC as RemoteBudgetClient (api)
    participant GRM as CudaBudgetManager (engine)
    participant Q as Queue (api)
    participant L as SchedulerLoop (api)

    C->>GW: POST /v1/generate
    GW->>GW: correlation · identity → TenantId · limits
    GW->>AD: evaluate(ScheduledRequest)

    AD->>AD: 1. cancelled? → REJECT cancelled (free, no I/O)
    AD->>AD: 2. engine SERVING? → else REJECT no_route (fail closed)
    AD->>AD: 3. resolve KVSpec for the alias → else REJECT no_route
    Note over AD: price = admit_estimate(spec, (prompt + output,))<br/>two-term, per-model, one sequence
    AD->>FB: 4. try_charge(tenant, cost)
    FB-->>AD: ok / Throttled → REJECT tenant_throttled

    rect rgb(45,55,72)
        Note over BC,GRM: the only cross-process call on the admission path<br/>budget: 200 ms total
        AD->>BC: 5. try_reserve(KV, priced_bytes, ttl)
        BC->>GRM: reserve
        GRM-->>BC: Reservation(lease, fence) / Denial(reason, retry_after)
    end

    alt denied
        AD->>FB: refund(tenant, cost)
        AD-->>GW: REJECT memory_denied → 503
    else granted
        AD->>Q: 6. offer(req WITH lease + fence)
        alt queue full
            AD->>BC: release(lease)
            AD->>FB: refund(tenant, cost)
            AD-->>GW: REJECT queue_full → 503
        else queued
            AD-->>GW: QUEUE + predicted_start_ms → 202
            Q->>L: taken on a later tick
        end
    end
```

### 13.2 What changes from Phase 1

| Step | Phase 1 | Phase 2 |
|---|---|---|
| 2 | *(absent)* | **New: engine-state gate.** `LOST`/`ABSENT`/`DRAINING` → refuse before touching anything |
| 3 | `KVSpecSource` returns `None`; every request refused | Returns the real manifest; requests are priced |
| 5 | In-process ledger call | **Cross-process** call to the authority that allocates |
| 6 | Lease is dropped on the floor | **Lease travels on `ScheduledRequest`** so the loop can release it |

### 13.3 Ordering rules that must not be reordered

| Rule | Reason |
|---|---|
| Cancellation first | The only free check. A departed client should not cause a registry lookup, let alone a reservation |
| Engine gate before pricing | Pricing a request the runtime cannot serve wastes a manifest lookup and produces a misleading `memory_denied` instead of an honest `no_route` |
| Pricing before the fairness charge | An unpriceable request must not spend a tenant's burst allowance on work that was never going to be admitted |
| Reservation after the fairness charge | The bucket is cheap and local; the reservation is a round trip. Refuse cheaply first |
| Every denial rolls back everything acquired | A partially-admitted request holding a lease is memory the runtime believes is in use by something that will never run |

### 13.4 Denial semantics reaching the desktop

`DenialReason` is unchanged and now becomes fully reachable — `NO_CAPACITY` in particular, which
Phase 1 declares and asserts the ledger never produces, because only an allocator-backed
implementation has a notion of a contiguous block.

| Reason | HTTP | `retry_after_ms` | Desktop behaviour |
|---|---|---|---|
| `no_route` | 503 | none | No model. Not the caller's problem; do not spin |
| `pool_exhausted` | 503 | soonest lease expiry | Retry with backoff |
| `over_tenant_quota` | 429 | soonest expiry | This desktop is holding too much. Slow down |
| `would_breach_reserve` | 503 | soonest expiry | Retry with backoff |
| `request_too_large` | 413 | **none** | Never satisfiable. Show a real error, never a spinner |
| `no_capacity` | 503 | soonest expiry | Fragmentation. Retry |
| `shutting_down` | 503 | none | Reconnect elsewhere or wait for restart |

The `retry_after_ms is None` case is a **claim, not a shrug**: it means retrying identical work will
fail identically, which is what lets the desktop show an error instead of a spinner that never
resolves.

---

## 14. Streaming flow

### 14.1 The path

SSE already exists end to end — Phase 1 shipped it against `NullRunner` deliberately, so that adding
streaming later would not mean revisiting middleware, error mapping and cancellation. Phase 2 puts a
real engine behind it and adds one thing that did not exist: **cancellation must cross a process
boundary and free device memory.**

```mermaid
sequenceDiagram
    autonumber
    participant C as Desktop
    participant GW as Gateway (api)
    participant CR as CompletionRegistry (api)
    participant L as SchedulerLoop (api)
    participant PX as RemoteRunnerProxy (api)
    participant R as Runner (engine)
    participant GRM as CudaBudgetManager (engine)

    GW->>CR: register(request_id) → Future
    Note over GW: admission ADMIT/QUEUE (§13)
    L->>PX: execute(payload, ctx)
    PX->>R: stream open (UDS)
    R->>R: prefill · charge KV under payload.session
    L->>CR: complete(request_id, wrapped_stream)
    GW->>GW: await Future → StreamingResponse

    loop each decode step
        R-->>PX: Chunk(sequence, text, tokens)
        PX-->>GW: SSE data: {...}
        GW-->>C: text/event-stream
    end

    alt normal completion
        R-->>PX: Chunk(finish=STOP|LENGTH)
    else client disconnects
        C--xGW: connection closed
        GW->>GW: generator close → CancelToken.cancel(CLIENT_GONE)
        Note over PX,R: cancel propagates over UDS
        R->>R: observed within one decode step
        R-->>PX: Chunk(finish=CANCELLED)
    end

    rect rgb(45,55,72)
        Note over PX,GRM: _wrap_stream finally: runs on exhaustion, exception AND generator close
        PX->>R: release(payload.session) → ReleaseReceipt
        R->>GRM: free KV blocks · zeroize
        PX->>GRM: release(lease, zeroize=True)
    end
```

### 14.2 Contract properties

| Property | Rule |
|---|---|
| Terminal chunk | The stream **always** ends with a chunk carrying a `finish` reason — including on cancel, deadline and error. A client cannot distinguish "iterator ended" from "runner died" otherwise |
| Cancellation bound | Observed **within one decode step**. Conformance tests it explicitly; a runner that checks only between requests holds KV for a client that has gone |
| Cleanup | In `finally`, so it runs on normal exhaustion, on exception, and on generator close. **Both** the runner session and the budget lease |
| Backpressure | A slow client must not stall the engine. The proxy buffers a bounded number of chunks and, on overflow, cancels rather than growing — an unbounded buffer is state, and this plane holds none |
| Content | `ExecuteRequest` is the one type carrying user content. It crosses IPC exactly once and is never logged, never persisted, discarded on completion |
| Ordering | Sequence numbers from zero, monotonic, exactly one terminal chunk and it is last |

### 14.3 Cancellation across the boundary

The new risk. In Phase 1 cancellation is a `CancelToken` read by a runner in the same process. In
Phase 2 the runner is behind a socket, and the token cannot be read remotely.

**Design: cancellation is an out-of-band control frame on the same multiplexed connection**, carrying
the correlation id. The engine maps it to the in-flight generation and cancels it. Three
consequences worth stating:

1. **Cancel must not queue behind chunk traffic.** A cancel that waits for the stream it is
   cancelling is not a cancel. It is a separate frame type with priority.
2. **A lost cancel is not a leak.** If the connection breaks before the cancel lands, the engine's
   own deadline and the lease TTL both reclaim. The control frame is the fast path; the timeouts are
   the backstop.
3. **`FinishReason.CANCELLED` still arrives.** The stream terminates properly even when its
   termination was requested, because the terminal chunk is the ABI's only completion signal.

!!! warning "Prompt KV release on cancel is a named engine footgun"
    [F6](../architecture/implementation-feasibility-review-2026-07-26.md#f6-what-actually-works-in-the-compute-plane)
    calls it out: verify that cancellation frees KV blocks **promptly** rather than at request-object
    GC. This is a conformance-suite item (M-15) before it is engine code, and it is the difference
    between a cancel that returns memory and a cancel that returns a status.

---

## 15. Docker architecture

### 15.1 Two images

| | `spark-api` | `spark-engine` |
|---|---|---|
| Base image | `python:3.12-slim` — **unchanged** | NGC arm64 CUDA base for GB10 / `sm_121`. Resolved from NGC, not built from source on the first attempt |
| CUDA | **None**, enforced by import-linter | Matched to the host driver. Measured at M0, never assumed |
| Architecture | Any — x86 CI and a developer Mac | arm64 only |
| Contents | 12 `spark.*` packages + config | `spark_engine` + `spark.interfaces`/`spark.common` + the engine library |
| User | `spark`, uid 10001, non-root | Same |
| Rootfs | `read_only: true` | `read_only: true` |
| Scratch | tmpfs `/tmp`, `noexec,nosuid,nodev` | Same, **larger** — engine scratch is not small |
| Mounts | `./config:/etc/spark:ro` | `./config:/etc/spark:ro`, `${SPARK_MODEL_ROOT}:/models:ro` |
| IPC | UDS in a shared tmpfs mount, mode `0600` | Same |
| GPU | none | `deploy.resources.reservations.devices` + the `nvidia` runtime |
| Health check | `/health/live` | Engine liveness over UDS, distinct from model readiness |
| Named volumes | **none, in any phase** | **none, in any phase** |

### 15.2 The rules that survive Phase 2 unchanged

Every zero-persistence control from Phase 1 applies to both images and is asserted by
`test_compose_stateless.py`, which is mutation-proven: no named volumes, every bind carries `:ro`,
tmpfs is the only writable path with `noexec,nosuid,nodev`, `cap_drop: ALL`,
`no-new-privileges`, `ulimits.core: 0`, published ports on loopback only.

Two additions specific to the engine:

| Addition | Why |
|---|---|
| The UDS socket lives in a **shared tmpfs**, not a bind from the host | A socket on the host filesystem is a writable path outside tmpfs, which the auditor counts and the privacy metric would flag |
| `ulimits.core: 0` matters more | A core dump of the engine process is **the KV pool written to disk** — B9, and the reason the control exists |

### 15.3 Weights never enter an image layer

`/models` is a read-only bind, always. Baking weights into a layer would be a licensing exposure
(Gemma Terms travel with the artifact) and a 15 GB pull on every deploy. The manifest's
`metadata.license` field is required precisely so that obligation cannot be lost, and an image layer
is where it would be.

### 15.4 Startup and compose topology

!!! danger "CORRECTED 2026-07-30 — this section previously asserted both halves of a contradiction"
    As written, it said the supervisor *"spawns it, watches it, and restarts it"* **and** that
    *"in compose terms both containers exist"*. Those cannot both be true.
    `asyncio.create_subprocess_exec` starts a child in the **caller's own container**, so a peer
    container is not something a supervisor can spawn, watch, or SIGTERM.

    The compose file was written to one half of the sentence and the supervisor to the other. It
    went unnoticed because the image had never been built: the engine container exited instantly
    with `SPARK_ENGINE_ADDRESS is not set` while the API container spawned a second, GPU-less
    engine of its own. Resolution and the full trade-off table are in
    [the completion design](spark-runtime-phase2-completion.md) §6.5.

**There are two legitimate topologies, and the deployment must state which one it is using**
(`EngineLaunch` in `config/settings.py`; the choice is orthogonal to `EngineMode`):

- **`SPAWN`** — one container holds both processes. The supervisor starts the engine as a child
  and owns its lifecycle: watch, SIGTERM, bounded-back-off restart (M8). The address is assigned
  by the supervisor and handed to the child, so it cannot disagree. This is the default, every
  local run, and the only topology in which supervisor-owned restart exists.
- **`ATTACH`** — the two-container split, where only the engine holds the GPU. The orchestrator
  starts and restarts it (`restart: unless-stopped`); the supervisor connects. The socket path
  becomes **agreed configuration** that both sides must name identically, on a shared tmpfs —
  the default `/tmp/spark-engine.sock` is private per container and will never meet.

Under either topology the readiness signal is the **handshake**, not `depends_on: healthy` —
which would only prove a process started, not that the device reconciled. Under `ATTACH` the
supervisor additionally must not unlink a socket it does not own, and must not claim to restart
a peer it cannot start; both are enforced, and the latter fails closed as
`attach_mode_cannot_restart_peer` while admission is already refusing.

---

## 16. Configuration

### 16.1 What is added

Only what is required. The Phase 1 schema is well-formed; these are gaps.

| Section | Setting | Default | Why |
|---|---|---|---|
| `engine` | `socket_path` | `/tmp/spark/engine.sock` | UDS in tmpfs. Mode `0600` |
| `engine` | `spawn_timeout_ms` | `120_000` | Bounded. A hung spawn must not hang the boot |
| `engine` | `handshake_timeout_ms` | `30_000` | Device probe including the allocatable measurement |
| `engine` | `call_timeout_ms` | `150` | Inside the 200 ms admission budget, leaving headroom for the rest of the path |
| `engine` | `restart_max_attempts` | `3` | Then `FAILED`, which needs an operator |
| `engine` | `restart_backoff_ms` | `1_000` | Exponential. A crash-loop must not become a spawn storm |
| `engine` | `runner_kind` | **no default** | The engine selected at M0. No default, because a wrong guess is a silent fallback |
| `memory` | `allocatable_tolerance_pct` | `5.0` | How far the measured probe may fall below `total_device_bytes` before boot refuses |
| `memory` | `kv_capacity_tolerance_pct` | `10.0` | How far the engine's reported KV capacity may fall below `kv_pool_bytes` before readiness degrades |
| `models` | `max_llm_residents` | `1` | Makes B1's single-engine constraint a configuration invariant rather than a paragraph in a review |
| `scheduler` | `max_batch_width` | `32` | The MoE latency lever. Per-model `policy.max_batch_width` takes the minimum |

### 16.2 What does not change

Layered precedence (`base.toml` → profile → `SPARK_*` → CLI), deep merge, `extra="forbid"`, the
unknown-`SPARK_*` refusal, per-profile asserted invariants, secrets by environment or file path
only, and validation once at startup then frozen.

### 16.3 New production invariants

Asserted in `profiles.py`, not merely defaulted — a default can be overridden by a file, an
assertion cannot:

| Invariant | Reason |
|---|---|
| `production.engine.runner_kind_declared` | An engine chosen by default is an engine nobody chose |
| `production.models.single_llm_resident` | `max_llm_residents == 1`. A second co-resident LLM re-opens B1 and must be an explicit decision |
| `production.memory.allocatable_validated` | The handshake reconciliation ran and passed. Not a warning — a boot gate |

### 16.4 What must not be added

Stated as a boundary because the pressure will arrive with the first engine flag: **no `model` or
`gemma` section in `Settings`.** Engine tuning belongs in the manifest, resolved into `LoadProfile`.
A model-shaped section in the runtime configuration is how the runtime stops being model-agnostic
without anyone deciding that it should.

---

## 17. Health

### 17.1 Three probe kinds, two processes

The registry, the worst-of rollup and the three probe kinds are unchanged. Phase 2 adds providers
and one genuinely new question: **what does the API process report when the engine is gone?**

| Provider | Startup | Liveness | Readiness |
|---|---|---|---|
| `hostguard.auditor` | assertions passed | ok | re-checks the mount table — a mount can change under a running process |
| `memory.budget` (now remote) | authority reachable | socket alive | `DEGRADED` above 90 % utilisation; **`FAILING` when the authority is unreachable** |
| `models.manager` | registry scanned | ok | `FAILING` with zero serving models; `DEGRADED` with any quarantined |
| `scheduler.loop` | started | tick is advancing | queue depth within bounds |
| **`engine.supervisor`** *(new)* | process spawned and handshaken | process alive | `SERVING` → ok · `DEVICE_READY` → not ready · `LOST` → **failing** |
| **`engine.device`** *(new, engine-side)* | probe passed | CUDA context valid | KV saturation, allocation-failure rate, ledger-vs-device divergence |

### 17.2 The distinction that must not collapse

**Live means the process is running. Ready means it can serve.** A runtime with a healthy device and
no model loaded is live and not ready — the normal state during a rollout, and restarting it would
be a fault-recovery loop chasing a non-fault.

Phase 2 adds two states that specifically must not be reported as liveness failures:

| Situation | Liveness | Readiness | Why |
|---|---|---|---|
| Engine `LOST`, restart in progress | **ok** | failing | The API process is fine and is doing exactly the right thing. Killing it loses the restart |
| Runner up with zero free KV blocks | ok | failing | Up and unable to serve. `RunnerStats.kv_saturated` already expresses it; conflating it with liveness is how a wedged process keeps receiving traffic |

### 17.3 GPU diagnostics

A separate surface from health, on the admin port, loopback only. Health answers *should traffic
come here*; diagnostics answers *why not*.

| Endpoint | Returns |
|---|---|
| `GET /admin/gpu/device` | Compute capability, driver and CUDA versions, measured allocatable, measured bandwidth, unified-memory coherence result — the `DeviceProbe` report, verbatim |
| `GET /admin/gpu/memory` | `MemorySnapshot` **plus** the device figure, side by side, with the divergence computed. The M-9 check, on demand |
| `GET /admin/gpu/residency` | Every model: state, generation, lease, age in state, findings. A model `LOADING` for four minutes is stuck and nothing else says so |
| `GET /admin/gpu/runner/{digest}/stats` | `RunnerStats` including the new bandwidth field |
| `GET /admin/engine` | Engine state, uptime, restart count, last exit code and signal, handshake report |

All are read-only, content-free, and produce no side effects. Diagnostics that can change state is a
second admin API with no audit trail.

---

## 18. Metrics

### 18.1 The `gpu` family, declared in Phase 1 and unpopulated

Phase 1 declares seven metric families — `health`, `latency`, `scheduler`, `plugins`, `memory`,
`privacy`, and a `gpu` family *declared but unpopulated*. Phase 2 populates it.

| Metric | Type | Labels | Answers |
|---|---|---|---|
| `gpu_device_allocatable_bytes` | gauge | — | The measured probe. Set once at handshake |
| `gpu_device_used_bytes` | gauge | — | What the device reports now |
| `gpu_ledger_outstanding_bytes` | gauge | `pool` | What the ledger believes. **Divergence from the above is M-9** |
| `gpu_ledger_divergence_ratio` | gauge | — | The single number to alert on |
| `gpu_kv_capacity_bytes` | gauge | `digest` | Reported by the engine at load |
| `gpu_kv_used_bytes` | gauge | `digest` | From `RunnerStats` |
| `gpu_bandwidth_bytes_per_step` | gauge | `digest` | The new `RunnerStats` field. The input to the P3 ledger |
| `gpu_decode_step_seconds` | histogram | `digest` | The latency that actually matters at long context |
| `gpu_batch_width` | gauge | `digest` | MoE expert-scatter watch |
| `gpu_allocation_failures_total` | counter | `pool` | An allocation the ledger permitted and the device refused. **Should be zero** |

### 18.2 Engine lifecycle and existing families

| Metric | Type | Labels |
|---|---|---|
| `engine_state` | gauge per state | `state` — a per-state gauge, never a gauge whose *value* encodes an enum |
| `engine_restarts_total` | counter | `reason` |
| `engine_handshake_seconds` | histogram | — |
| `engine_call_seconds` | histogram | `method` — the IPC round trip, against the 200 ms admission budget |
| `engine_call_failures_total` | counter | `method`, `reason` |

Existing families gain meaning rather than members: `plugins_load_seconds` finally measures a real
load; `memory_denials_total{reason}` can now emit `no_capacity`; `plugins_quarantines_total` can fire
for a real over-run.

### 18.3 The two metrics that are correctness controls

| Metric | Required value | If violated |
|---|---|---|
| `privacy_disk_writes_outside_tmpfs_total` | **exactly 0** | Not a tuning failure. A privacy control that does not hold |
| `gpu_ledger_divergence_ratio` | within 5 % | The ledger is advisory — B1 reasserting itself. Blocker-class |

### 18.4 Cardinality

Every label above is bounded: pools (4), states (8–9), digests (single figures), methods (5), reasons
(closed enums). **No label is a tenant id, a session id, or a request id.** A metric keyed by tenant
in a fleet of desktops is an unbounded series, and it is also a privacy surface — tenant identity
belongs in the decision log, which has a six-hour retention, not in a time series that is scraped and
kept.

---

## 19. Logging

Unchanged in mechanism: structlog, content-free processors, the redaction allow-list, correlation
via contextvar, six-hour retention. Phase 2 adds a second process and one hard rule.

| Concern | Rule |
|---|---|
| Correlation across IPC | The `request_id` travels on every frame. An engine log line without one is unattributable, which defeats the point of having one |
| Engine logs | Same structlog configuration, same redaction, same retention. Interleaved by `request_id`, not by timestamp — two processes, two clocks |
| **The prompt** | `ExecuteRequest.prompt` crosses the boundary and is **never logged, at any level, in either process.** This is where the content-free invariant is most likely to be broken, because a stuck generation is exactly when someone wants to see the prompt |
| Engine crash | Exit code, signal, last known state, restart count. **Never a core dump** — that is the KV pool on disk |
| Decision log | Unchanged and still non-optional. Now records real byte figures instead of zeros |

The redaction processor should be extended to cover the engine's own log surface in M2, before the
engine has anything interesting to log — the same reasoning as the ABI fields.

---

## 20. Failure handling

### 20.1 The failure modes Phase 2 introduces

| # | Failure | Detection | Response |
|---|---|---|---|
| F-1 | Engine fails to spawn | Spawn timeout | `FAILED`. Boot fails closed in production; the API process does not serve a runtime with no compute |
| F-2 | Handshake reconciliation fails (allocatable < configured) | Handshake | `FAILED`, boot refuses. **Not a warning** — every later admission would be computed against memory that does not exist |
| F-3 | Capability mismatch (`sm_121` absent) | `DeviceProbe` | `FAILED`, boot refuses |
| F-4 | Engine dies mid-serve | Socket EOF / process reaped | `LOST` → admission fails closed → restart with backoff → in-flight streams terminate with `FinishReason.ERROR` |
| F-5 | Engine hangs (alive, unresponsive) | `call_timeout_ms` exceeded repeatedly | Treated as `LOST`. A hung authority is worse than a dead one, because it looks alive |
| F-6 | IPC call times out on the admission path | Per-call deadline | Refuse that request; do not mark the engine `LOST` on a single timeout. A threshold, not a single sample |
| F-7 | Model load fails | `LoadError` | `FAILED` residency state, lease released, engine stays up. A bad model is not a bad engine |
| F-8 | Reconciliation finds an over-run | `commit` returns `Quarantine` | `QUARANTINED`, lease released. Only an operator clears it |
| F-9 | Device allocation fails despite ledger approval | Allocation error in the engine | Increment `gpu_allocation_failures_total`, refuse the request, **degrade readiness**. The ledger and the device disagree |
| F-10 | KV exhausted at runtime | `RunnerStats.kv_saturated` | Readiness `FAILING`. Live but unable to serve |
| F-11 | Client disconnects mid-stream | Generator close | Cancel propagates, KV freed, lease released. **Normal, not an error** |
| F-12 | Restart budget exhausted | `restart_max_attempts` | `FAILED`. Terminal without an operator — a crash-loop that restarts forever is an outage that hides itself |

### 20.2 Recovery, and what is deliberately not recovered

```mermaid
flowchart LR
    S["SERVING"] -->|socket EOF| L["LOST"]
    L --> FC["Admission fails closed<br/>503 no_route"]
    L --> IF["In-flight streams:<br/>FinishReason.ERROR"]
    L --> LR["Leases: abandoned, not released"]
    L --> BO{"restarts<br/>&lt; max?"}
    BO -->|yes| SP["SPAWNING · backoff"]
    BO -->|no| F["FAILED · operator"]
    SP --> H["HANDSHAKING"]
    H --> DR["DEVICE_READY"]
    DR --> RL["Re-enable declared models"]
    RL --> S
```

**Leases are abandoned rather than released, and that is correct.** The memory they described died
with the process. Releasing them individually would be ceremony on a deadline; the new engine starts
with a fresh ledger built from a fresh device probe, which is the only ledger that could be right.
This is the same reasoning Phase 1 applies to shutdown.

**In-flight requests are not resumed.** Spark holds no durable state, the desktop owns the
conversation, and a retry is a new request. Attempting resumption would mean persisting partial
generations — state, in a plane whose defining property is that it holds none.

### 20.3 The rule that governs all of it

> **Every failure path either succeeds or refuses. None degrades into guessing.**

Concretely: no fallback ledger when the authority is gone (§9); no default KV rate when a model
cannot be priced (§13); no partial-compatibility probing when an ABI version mismatches; no
automatic un-quarantine; no unbounded restart. Each of these is a place where "keep serving" is the
tempting behaviour and "refuse honestly" is the correct one.

---

## 21. Security considerations

### 21.1 What Phase 2 changes

| Concern | Assessment |
|---|---|
| **New attack surface: the UDS** | Mode `0600`, owned by uid 10001, inside a container-private tmpfs. Not network-reachable, not host-reachable. The two processes are co-located by construction |
| **Content crosses a process boundary** | `ExecuteRequest.prompt` is the only content on the wire. One hop, one direction, never logged, never persisted. The reservation channel carries ids and byte counts only |
| **The engine runs untrusted code** | A model plugin is an artifact this project did not write. Signature verification is mandatory in production, `stateless: true` is mandatory in the manifest, and `writable_paths` is audited against the real mount table — a manifest cannot grant itself a writable path |
| **Weights are read-only** | `/models` is `:ro`. A plugin the runtime can modify is a plugin whose signature means nothing |
| **KV holds decoded user content** | `release(zeroize=True)`, and the receipt is the audit record. Core dumps disabled (B9): a dump of the engine is the KV pool on disk |
| **Swap and hibernation** | Asserted disabled in **both** processes independently. tmpfs spilling to swap is a privacy violation, and the engine is the process holding the interesting bytes |
| **Cross-tenant isolation** | Unchanged: `TenantId` is the device identity, KV handles are tenant-scoped, and the per-tenant share cap means one desktop cannot consume the pool |

### 21.2 What Phase 2 does not solve

Stated so it is not assumed: **mTLS is still absent.** Q4 resolved that production constructs an
identity provider that raises until mTLS ships, so a production deployment cannot start
unauthenticated — but that means Phase 2's production path is blocked on Phase 1b, not on Phase 2.
The dev-token path is what M0–M9 exercise, and no desktop should connect before mTLS lands.

Also unchanged and unsolved here: the MOAT signer relocation (P7 in the build sequence), the MCP
broker plane (P9), and OCI plugin pull with cosign (Phase 5).

### 21.3 Threat: a plugin that under-declares its memory

The one Phase 2 makes real. A manifest declaring 15 GB whose runner takes 20 GB makes every
subsequent admission decision wrong, and the runtime cannot detect it by introspection.

The defence is already built and finally becomes load-bearing: `load()` must report **measured**
bytes; reconciliation compares the measurement against the claim; over-run beyond 5 % quarantines;
quarantine is terminal without an operator. The asymmetry matters — under-run alerts, over-run
quarantines — because a conservative plugin is the safe kind and punishing it equally would be
wrong.

`NullRunner` cannot prove any of this: it reports the declared figure by construction and therefore
agrees with every manifest. **Reconciliation must be proven against the scripted double in
`tests/fixtures/runners.py`, where lying is the entire purpose** — and against the first real runner
in M4.

---

## 22. Testing strategy

### 22.1 The layers, and what Phase 2 adds

| Layer | Phase 1 | Phase 2 addition | Runs on |
|---|---|---|---|
| **Unit** | Mirrors `src/`, fake clock, no I/O, < 10 ms | Same, for `spark_engine` | x86 CI, no GPU |
| **Contract** | One parametrised suite per Protocol, against every implementation | **`RemoteBudgetClient` and `CudaBudgetManager` both run the `MemoryBudgetManager` suite.** This is what makes the process boundary a deployment detail | x86 CI (a fake engine satisfies the remote side) |
| **Conformance** | 17 checks, `NullRunner` passes | **The Gemma 4 runner must pass all 17**, plus the two new checks in §22.2 | GPU |
| **Scheduler** | Fake clock, scripted arrivals, assert on the decision log | Unchanged | x86 CI |
| **Memory** | Property-based: random reserve/release never exceeds budget, never leaks | **Extended with the leak property** (§22.3) | x86 CI |
| **API** | ASGI transport, full graph, `NullRunner` | Unchanged; still the fast gate | x86 CI |
| **Integration** | Real graph, `NullRunner`, no network | **+ a real graph across a real UDS with a fake engine** | x86 CI |
| **Architecture** | Layering, package layout, no-content, no-model-logic, no-free-bytes, compose | **+ the `spark_engine` boundary contract; no-model-logic extended to the engine** | x86 CI |
| **GPU integration** | — | **New tier.** The only tests requiring hardware | DGX Spark |

**The split that matters: everything except the last two tiers runs with no GPU.** That is
deliberate and it is what lets M1 and M2 proceed while M0 is still measuring.

### 22.2 New conformance checks

The suite grows by two. Both constrain behaviour that `NullRunner` satisfies trivially and a real
engine may not:

| Check | Asserts | Why it is new |
|---|---|---|
| `cancellation_frees_kv_within_the_bound` | After cancel, `RunnerStats.kv_bytes_used` drops by the sequence's cost within the declared bound | F6 names freeing at request-object GC as a real engine footgun. The existing check proves the *stream* stops; this proves the *memory* returns |
| `stats_report_bandwidth` | `bandwidth_bytes_per_step` is positive and moves with batch width | The new ABI field. A field nothing asserts is a field that will be returned as zero |

Adding to `CHECKS` is how the ABI grows — *a behaviour that is not in that tuple is not part of the
contract, whatever a docstring says*.

### 22.3 The leak property

The test that closes §11.2, and it is a property rather than an example because the leak was
invisible to every example test that existed:

> For any sequence of N requests — completed, cancelled, deadline-expired, disconnected, or
> rejected at any admission stage — after all streams are closed: **outstanding leases == 0** and
> **runner active_sequences == 0**, *without waiting for the TTL sweeper*.

The "without waiting for the sweeper" clause is the whole test. With the sweeper enabled and a
60-second TTL, a leak looks like a pass on any test that waits.

### 22.4 GPU integration tier

The only tests requiring hardware, run on the Spark box, gated behind a marker so the default suite
stays hermetic.

| Test | Proves |
|---|---|
| Device probe reports `sm_121` and coherent unified memory | M-1, F-3 |
| Measured allocatable within tolerance of `total_device_bytes` | M-1, F-2 |
| Gemma 4 loads; `actual_bytes` within 5 % of declared | M-3 |
| Reported KV capacity within tolerance of `kv_pool_bytes` | §12.2 |
| KV `g` and `C` solved from two context lengths match the manifest | M-5, M-6 |
| `--swa-full` in the resolved argv is refused **before** reservation | R4 / the forbidden-flags gate |
| A full generate streams, and the ledger returns to zero after | O-1, O-6 |
| Ledger and `nvidia-smi` agree within 5 % under 8-session load | M-9 |
| SIGKILL the engine mid-stream: admission fails closed, restart completes, service resumes | O-7, F-4 |
| `privacy_disk_writes_outside_tmpfs_total == 0` under a full run | M-19 |

### 22.5 What must not regress

The 634 existing tests are the regression suite and all must stay green. Three in particular are
tripwires that Phase 2 will be tempted to modify, and must not be:

| Test | Phase 2 treatment |
|---|---|
| `test_package_layout.py` | **Unchanged.** Twelve `spark.*` packages. The second distribution is why |
| `"Phase 1 has no GPU"` import contract | **Unchanged.** `torch` in `spark.scheduler` still fails CI, permanently |
| `test_no_model_specific_logic.py` | **Extended, never relaxed.** Now covers `spark_engine/src` |

---

## 23. Folder structure

```text
projects/spark/
├── pyproject.toml                    control plane. Deps UNCHANGED — no engine libraries
├── Dockerfile                        python:3.12-slim, any arch
├── docker-compose.yml                production shape, two services
├── docker-compose.dev.yml            the overlay that boots
├── config/                           base · development · testing · production
│
├── src/spark/                        TWELVE PACKAGES — unchanged, no thirteenth
│   ├── common/  interfaces/  config/  observability/  health/  hostguard/
│   ├── memory/  models/  plugins/  scheduler/  gateway/  bootstrap/
│   │
│   ├── interfaces/
│   │   ├── memory.py                 + nothing. MemoryBudgetManager is already right
│   │   ├── runner.py                 + LoadProfile.engine_args
│   │   │                             + RunnerStats.bandwidth_bytes_per_step        [M1]
│   │   ├── scheduler.py              + ScheduledRequest.lease / .fence             [M1]
│   │   └── engine.py                 NEW: EngineState · DeviceReport · EngineControl [M2]
│   │
│   ├── plugins/
│   │   ├── adapters/
│   │   │   ├── null.py               unchanged — still the CI runner
│   │   │   └── remote.py             NEW: RemoteRunnerProxy over UDS              [M2]
│   │   ├── args.py                   NEW: argv resolution, keyed by RunnerKind    [M4]
│   │   └── conformance.py            + 2 checks                                    [M1]
│   │
│   ├── memory/
│   │   ├── budget.py                 unchanged — still the CI implementation
│   │   └── remote.py                 NEW: RemoteBudgetClient                      [M2]
│   │
│   ├── enginectl/                    NEW PACKAGE? NO — see below
│   │
│   ├── scheduler/
│   │   ├── admission.py              + engine-state gate; lease onto the request  [M5]
│   │   └── loop.py                   + lease release; session fix                 [M5]
│   │
│   └── bootstrap/
│       ├── container.py              constructs remote impls instead of local
│       └── supervisor.py             NEW: EngineSupervisor — spawn · watch · restart [M2]
│
├── engine/                           THE SECOND DISTRIBUTION
│   ├── pyproject.toml                depends on: spark[interfaces], the engine library
│   ├── Dockerfile                    arm64 + CUDA base                            [M7]
│   └── src/spark_engine/
│       ├── __main__.py               engine entrypoint
│       ├── bootstrap.py              the engine's composition root
│       ├── device.py                 DeviceProbe — the ONLY module touching the device [M3]
│       ├── budget.py                 CudaBudgetManager — the authority            [M3]
│       ├── ipc/
│       │   ├── server.py             UDS server, framing, correlation             [M2]
│       │   └── protocol.py           frame types, shared with plugins/adapters/remote [M2]
│       └── runners/
│           ├── base.py               shared runner scaffolding, model-agnostic    [M4]
│           └── <engine>.py           the M0-selected engine's runner              [M4]
│
└── tests/
    ├── unit/  contract/  integration/  architecture/  fixtures/
    ├── engine/                       NEW: spark_engine unit + contract, no GPU
    └── gpu/                          NEW: the hardware tier, marker-gated
```

!!! note "`enginectl` is listed and struck through on purpose"
    The obvious place for supervisor code is a new `spark.enginectl` package, and it is the wrong
    place: it makes thirteen packages and forces `APPROVED_LAYERS` to change. `EngineSupervisor`
    belongs in `bootstrap`, which already owns process-lifetime concerns and is already the only
    module permitted to know concrete types. The IPC *client* belongs in `plugins/adapters` and
    `memory/`, beside the Protocols it implements.

---

## 24. Interfaces

Signatures are the design artifact. Bodies are omitted by intent.

### 24.1 ABI changes — all additive, all in M1

```python
# spark/interfaces/runner.py

@dataclass(frozen=True, slots=True)
class LoadProfile:
    digest: ModelDigest
    max_context_tokens: Tokens
    kv_pool_bytes: Bytes
    lease: LeaseId
    fence: int

    engine_args: tuple[str, ...] = ()          # NEW
    """The resolved engine invocation, already checked against forbidden_flags.

    Carried here rather than assembled in the runner so the gate has something to gate.
    A runner that built its own argv could not be refused for building the wrong one.
    """


@dataclass(frozen=True, slots=True)
class RunnerStats:
    kv_bytes_used: Bytes
    kv_bytes_capacity: Bytes
    active_sequences: int
    batch_width: int
    step_latency_ms: Millis

    bandwidth_bytes_per_step: Bytes = Bytes(0)  # NEW
    """Bytes re-read per decode step: KV traffic plus active weights.

    Contracted by the §4.4 ABI table and never carried until now. Defaulted to zero so
    the field is additive, and asserted non-zero by conformance so the default cannot
    quietly become the implementation.
    """
```

```python
# spark/interfaces/scheduler.py

@dataclass(frozen=True, slots=True)
class ScheduledRequest:
    ctx: RequestContext
    alias: ModelAlias
    needs: RequiredCapabilities
    payload: ExecuteRequest
    est_prompt_tokens: Tokens
    est_output_tokens: Tokens
    cost: Cost
    priority: Priority

    lease: LeaseId | None = None                # NEW
    fence: int = 0                              # NEW
    """The reservation admission took for this request.

    Without it the scheduler loop cannot release what admission acquired, which is
    exactly the leak this field exists to close. `None` means unpriced — reachable only
    on a path that was refused before reservation.
    """
```

### 24.2 The engine control interface

```python
# spark/interfaces/engine.py — NEW, imported by both processes

class EngineState(StrEnum):
    ABSENT = "absent";     SPAWNING = "spawning";   HANDSHAKING = "handshaking"
    DEVICE_READY = "device_ready"; SERVING = "serving"; DRAINING = "draining"
    LOST = "lost";         FAILED = "failed"

    @property
    def admits(self) -> bool:
        """Only SERVING. Every other state refuses, and LOST refuses fail-closed."""


@dataclass(frozen=True, slots=True)
class DeviceReport:
    """What the engine measured. The input to the handshake reconciliation.

    Every field is measured, not configured. A report that restated configuration
    would make the reconciliation gate compare a number to itself.
    """
    compute_capability: str
    architecture: str
    driver_version: str
    cuda_version: str
    allocatable_bytes: Bytes
    bandwidth_bytes_per_second: Bytes
    unified_memory_coherent: bool


class EngineControl(Protocol):
    """The API process's view of the engine. Implemented by EngineSupervisor."""

    @property
    def state(self) -> EngineState: ...

    async def start(self, deadline: Deadline) -> Outcome[DeviceReport, EngineFailure]: ...

    async def stop(self, deadline: Deadline) -> None:
        """SIGTERM, then SIGKILL at the deadline. A hung engine must not hold shutdown open."""

    async def restart(self) -> Outcome[DeviceReport, EngineFailure]:
        """Bounded by restart_max_attempts. Exhausting it is FAILED, not a loop."""
```

### 24.3 New engine-side interfaces

```python
# spark_engine/device.py

class DeviceProbe(Protocol):
    """The only component permitted to query the device.

    Concentrated for the same reason hostguard concentrates host access: it makes the
    checks reviewable in one place and mockable in every test that is not on hardware.
    """
    async def probe(self) -> Outcome[DeviceReport, ProbeFailure]: ...
```

```python
# spark_engine/budget.py

class CudaBudgetManager:
    """A MemoryBudgetManager that allocates what it accounts for.

    Satisfies the Protocol structurally and is exercised by the same contract suite as
    InMemoryBudgetManager. Note what is NOT here: no free_bytes(), for the same reason
    as Phase 1, and now with a real allocator behind the prohibition.
    """
    async def try_reserve(self, req: ReservationRequest) -> Outcome[Reservation, Denial]: ...
    async def commit(self, lease: LeaseId, actual_bytes: Bytes) -> Outcome[None, Quarantine]: ...
    async def release(self, lease: LeaseId, *, zeroize: bool) -> None: ...
    async def renew(self, lease: LeaseId) -> Outcome[Reservation, Denial]: ...

    def adopt_kv_capacity(self, digest: ModelDigest, reported: Bytes) -> Bytes:
        """Set the KV ceiling from what the engine actually pre-allocated.

        Returns the adopted ceiling: min(configured, reported). Never expands beyond
        configuration, and logs loudly when the report falls materially short — that
        divergence is the ledger and the device disagreeing (§12.2).
        """
```

### 24.4 What is deliberately unchanged

`MemoryBudgetManager`, `KVCostModel`, `KVSpecSource`, `KVBudget`, `ModelRegistry`, `AliasTable`,
`ResidencyController`, `AdmissionPolicy`, `FairnessPolicy`, `QueuePolicy`, `Router`,
`HealthProvider`, `MetricsSink`, `Component`. **Thirteen Protocols, zero signature changes.** That
is the return on Phase 1, and it is the evidence that the seams were drawn in the right places.

---

## 25. Class diagram

```mermaid
classDiagram
    direction LR

    class MemoryBudgetManager {
        <<interface>>
        +try_reserve(req) Outcome
        +commit(lease, actual) Outcome
        +release(lease, zeroize)
        +renew(lease) Outcome
    }
    class InMemoryBudgetManager {
        <<Phase 1 · CI>>
        -ledger: LeaseTable
    }
    class RemoteBudgetClient {
        <<Phase 2 · api>>
        -socket: UnixConnection
        -deadline_ms: Millis
    }
    class CudaBudgetManager {
        <<Phase 2 · engine>>
        -ledger: LeaseTable
        -device: DeviceProbe
        +adopt_kv_capacity(digest, reported) Bytes
    }
    MemoryBudgetManager <|.. InMemoryBudgetManager
    MemoryBudgetManager <|.. RemoteBudgetClient
    MemoryBudgetManager <|.. CudaBudgetManager
    RemoteBudgetClient ..> CudaBudgetManager : UDS

    class ModelRunner {
        <<interface>>
        +describe() RunnerDescription
        +load(profile) Outcome
        +execute(req, ctx) AsyncIterator
        +release(session) ReleaseReceipt
        +stats() RunnerStats
    }
    class NullRunner {
        <<Phase 1 · CI>>
    }
    class RemoteRunnerProxy {
        <<Phase 2 · api>>
        -correlation: RequestId
    }
    class EngineRunner {
        <<Phase 2 · engine>>
        -engine: InferenceEngine
        -args: tuple~str~
    }
    ModelRunner <|.. NullRunner
    ModelRunner <|.. RemoteRunnerProxy
    ModelRunner <|.. EngineRunner
    RemoteRunnerProxy ..> EngineRunner : UDS

    class EngineControl {
        <<interface>>
        +state EngineState
        +start(deadline) Outcome
        +stop(deadline)
        +restart() Outcome
    }
    class EngineSupervisor {
        -process: Process
        -restarts: int
        -backoff: Millis
    }
    EngineControl <|.. EngineSupervisor

    class AdmissionController {
        -memory: MemoryBudgetManager
        -cost_model: KVCostModel
        -kv_specs: KVSpecSource
        -engine: EngineControl
        +evaluate(req) AdmissionDecision
    }
    class ModelManager {
        -registry
        -aliases
        -residency
        -memory: MemoryBudgetManager
        -runners: RunnerFactory
        +enable(digest) Outcome
        +swap(alias, to) Outcome
        +disable(digest)
    }
    AdmissionController --> MemoryBudgetManager
    AdmissionController --> EngineControl
    ModelManager --> MemoryBudgetManager
    ModelManager --> ModelRunner

    style CudaBudgetManager fill:#2d3748,color:#fff
```

**The shape to read off it:** three implementations of one memory Protocol, three of one runner
Protocol, and the process boundary is a dotted line between two of them. Nothing above the
interfaces knows which implementation it holds.

---

## 26. Sequence diagrams

### 26.1 Cold start to first token

```mermaid
sequenceDiagram
    autonumber
    participant B as bootstrap (api)
    participant SUP as EngineSupervisor
    participant E as spark-engine
    participant DEV as DeviceProbe
    participant GRM as CudaBudgetManager
    participant MM as ModelManager
    participant R as EngineRunner
    participant C as Desktop

    B->>B: config · logging · metrics · HOST ASSERTIONS (fail closed)
    B->>SUP: start(deadline)
    SUP->>E: spawn
    E->>DEV: probe()
    DEV-->>E: DeviceReport{sm_121, allocatable=MEASURED, bandwidth}
    E->>GRM: build from MEASURED allocatable
    E->>E: bind UDS 0600
    E-->>SUP: DeviceReport
    SUP->>SUP: reconcile: allocatable >= total_device_bytes?
    alt shortfall beyond tolerance
        SUP-->>B: EngineFailure → BOOT REFUSES (exit 78)
    else reconciled
        Note over SUP: DEVICE_READY
        B->>MM: enable(digest) for each autoload alias
        MM->>MM: arch · ABI · FORBIDDEN-FLAGS gate
        MM->>GRM: try_reserve(WEIGHTS, declared)
        GRM-->>MM: Reservation
        MM->>R: load(LoadProfile{engine_args, kv_grant, lease, fence})
        R->>R: map weights · pre-allocate KV
        R-->>MM: LoadResult{actual_bytes, kv_capacity}
        MM->>GRM: commit(lease, actual) · adopt_kv_capacity(reported)
        MM->>R: warm-up (manifest-declared shapes)
        MM->>MM: READY → alias flip (one CAS)
        Note over SUP: SERVING
        B->>B: scheduler · identity · gateway binds LAST
        C->>C: /health/ready → 200
    end
```

### 26.2 A request, admitted and streamed, with memory returned

```mermaid
sequenceDiagram
    autonumber
    participant C as Desktop
    participant GW as Gateway
    participant AD as Admission
    participant GRM as CudaBudgetManager
    participant L as SchedulerLoop
    participant R as EngineRunner

    C->>GW: POST /v1/generate
    GW->>AD: evaluate(req)
    AD->>AD: cancelled? · engine SERVING? · price two-term
    AD->>GRM: try_reserve(KV, priced)
    GRM-->>AD: Reservation(lease, fence)
    AD->>AD: offer(req WITH lease) → QUEUE
    AD-->>GW: 202 + predicted_start_ms
    L->>L: tick → take(budget)
    L->>R: execute(payload, ctx)
    R->>GRM: charge KV under payload.session
    L->>GW: complete(future, wrapped_stream)
    GW-->>C: 200 text/event-stream
    loop decode
        R-->>GW: Chunk
        GW-->>C: data: {...}
    end
    R-->>GW: Chunk(finish=STOP)
    rect rgb(45,55,72)
        Note over GW,GRM: _wrap_stream finally — BOTH releases, always
        GW->>R: release(payload.session)
        R->>GRM: free KV · zeroize
        GW->>GRM: release(lease, zeroize=True)
    end
    Note over GRM: outstanding == 0. The sweeper did nothing
```

### 26.3 Engine death mid-stream

```mermaid
sequenceDiagram
    autonumber
    participant C as Desktop
    participant GW as Gateway
    participant AD as Admission
    participant SUP as EngineSupervisor
    participant E as spark-engine

    C->>GW: streaming in progress
    E--xSUP: process exits (OOM · segfault · SIGKILL)
    SUP->>SUP: socket EOF → LOST
    SUP->>SUP: log exit code + signal. NEVER a core dump
    GW-->>C: Chunk(finish=ERROR) — the stream terminates properly
    C->>GW: POST /v1/generate (retry)
    GW->>AD: evaluate
    AD->>SUP: state?
    SUP-->>AD: LOST
    AD-->>GW: REJECT no_route (FAIL CLOSED — no local ledger fallback)
    GW-->>C: 503
    SUP->>SUP: backoff
    SUP->>E: respawn
    E-->>SUP: DeviceReport (fresh probe, fresh ledger)
    SUP->>SUP: reconcile → DEVICE_READY → re-enable → SERVING
    C->>GW: POST /v1/generate
    GW-->>C: 200 streaming
```

---

## 27. Risks

| # | Risk | Severity | Mitigation |
|---|---|---|---|
| P2-1 | **Q1 fails — vLLM does not serve on arm64 + `sm_121`** | **BLOCKER** | M0 gates everything after M2. Fall back to llama.cpp: no paged KV, elastic-pool plans rebuild on the slot model. The ABI absorbs the change; the KV *design* does not |
| P2-2 | **Q1b fails — the engine cannot consume the Gemma 4 int4 artifact** | **BLOCKER** | M0. Re-quantize (invalidating Q3 and Q4, which must re-run) or fall back |
| P2-3 | **Q4 fails — QAT int4 degrades Japanese quality** | **BLOCKER** | M0. Rebuild the budget around the 12B. Never BF16 26B |
| P2-4 | **IPC round trip exceeds the 200 ms admission budget** | HIGH | M3 measures it. Known fallback: fuse the reservation into the dispatch call, paying the round trip once per tick |
| P2-5 | **Ledger and device diverge** | HIGH | `gpu_ledger_divergence_ratio`, alerted, degrading readiness. Blocker-class if it appears — it is B1 reasserting itself |
| P2-6 | **Measured allocatable is materially below 112 GB** | HIGH | Handshake reconciliation refuses boot. The KV pool is the elastic line that absorbs a re-budget |
| P2-7 | **The leak fix is incomplete** — one of the two paths closed, not both | HIGH | The §22.3 property test covers both, across five termination modes, without the sweeper |
| P2-8 | **Cancellation does not free KV promptly** | HIGH | A named engine footgun. New conformance check; fails the M6 gate |
| P2-9 | **Activation high-water exceeds 12 GB under long prefill** | MEDIUM | 4.5 GB slack absorbs it; then cap chunked-prefill width. Measured in M3 |
| P2-10 | **Engine restart storms** | MEDIUM | Bounded attempts and exponential backoff; `FAILED` is terminal and needs an operator |
| P2-11 | **Model-specific logic enters via argv resolution** | MEDIUM | `plugins/args.py` is table-driven and named as the review target; `test_no_model_specific_logic.py` extended to the engine |
| P2-12 | **The two-distribution split adds packaging friction** | MEDIUM | Real cost, accepted deliberately. The alternative weakens two tripwires permanently to save a `pyproject.toml` |
| P2-13 | **MoE batch width degrades per-stream latency** | MEDIUM | `max_batch_width` from the manifest; `gpu_batch_width` gauged. Measured in M6 |
| P2-14 | **Contract tests pass against a fake engine and fail on hardware** | MEDIUM | The GPU tier exists for exactly this. A fake proves the *shape*, never the behaviour |
| P2-15 | **mTLS still absent, so production cannot start** | MEDIUM | Known and correct (Q4 of Phase 1). Phase 1b is a parallel track; no desktop connects before it |
| P2-16 | **Scope creep into continuous-batching tuning** | LOW | §2.1 names it out of scope. vLLM owns batching; we own admission above it |

---

## 28. Implementation roadmap

### 28.1 Milestone dependency graph

```mermaid
flowchart LR
    M0["M0 · Engine selection<br/><i>GPU · the spike</i>"]
    M1["M1 · ABI completion<br/><i>no GPU</i>"]
    M2["M2 · Process split<br/><i>no GPU</i>"]
    M3["M3 · GPU init + GRM"]
    M4["M4 · First Gemma 4 plugin"]
    M5["M5 · Real KV + leak fix"]
    M6["M6 · Streaming + cancellation"]
    M7["M7 · Docker GPU image"]
    M8["M8 · Failure recovery"]
    M9["M9 · Observability + exit gate"]

    M1 --> M2 --> M3 --> M4 --> M5 --> M6 --> M8 --> M9
    M0 --> M3
    M0 --> M4
    M2 --> M7 --> M8
    M6 --> M9

    style M0 fill:#742a2a,color:#fff
    style M1 fill:#276749,color:#fff
    style M2 fill:#276749,color:#fff
```

**Green needs no GPU and starts immediately, in parallel with M0.** Red is the falsifier. Nothing
after M2 begins until M0 reports, because M3 and M4 both depend on knowing which engine is being
built against.

### 28.2 The Phase 2 exit gate

> A `POST /v1/generate` from an authenticated desktop, against a **Gemma 4 int4 model resident on
> GPU**, traverses gateway → admission (priced two-term against the real manifest) → memory
> reservation (granted by the authority in the engine process) → queue → router → engine runner →
> **streamed tokens over SSE** → release, and returns real generated text.
>
> `GET /health/ready` reports ready. `GET /admin/gpu/memory` shows the ledger and the device within
> 5 %. After N such requests, **outstanding leases and runner sequences are both zero without the
> TTL sweeper having fired.** SIGKILL the engine mid-stream: admission fails closed, the control
> plane stays live, restart completes and service resumes. `privacy_disk_writes_outside_tmpfs_total`
> is 0. The decision log explains every choice.
>
> All 634 Phase 1 tests still pass. `mypy --strict` clean. 8/8 import-linter contracts kept.
> `test_no_model_specific_logic.py` green across both distributions.

---
---

# Part II — Implementation plan

Nine milestones, strictly dependency-ordered. Every milestone ends with something that type-checks,
has tests, and could ship. No milestone depends on a later one.

**Read the parallelism first:** M1 and M2 require no GPU and begin immediately, alongside M0. That is
the whole scheduling value of Phase 1 having depended on no engine API.

---

## M0 — Engine selection

> **The falsifier. Everything from M3 onward assumes its answer.**

### Objectives

Answer Q1, Q1b and Q4 with evidence, on the real box, and select the inference engine. This is the
[P0 spike](../architecture/spark-p0-spike.md) executed, with the Q1b addition from the
[Phase 0 report §6.2](../architecture/spark-phase0-completion-2026-07-27.md#62-the-gap-in-q1).

### Deliverables

| # | Deliverable |
|---|---|
| 1 | Platform report: driver, CUDA, compute capability, **measured allocatable**, bandwidth, unified-memory coherence, swap state |
| 2 | **Q1** — does the candidate engine serve on arm64 + `sm_121`, with streaming, **tool calling**, chunked prefill, prefix caching |
| 3 | **Q1b** — does it load the Gemma 4 int4 artifact this project ships, **including the vision projector**, with the KV quantization the memory model assumes |
| 4 | **Q4** — Japanese quality regression against recorded baselines: keigo drafting, grounded contract Q&A, RAG Recall@5 90.3 % / citation 91.5 % |
| 5 | Q2, Q3, Q5 measured (prefill TFLOPS; KV `g` and `C` solved from two context lengths; spec-decode acceptance) |
| 6 | Port triage: an outcome per container, not an effort |
| 7 | **The engine decision, written down, with the evidence that made it** |

### Files to create

Measurement harness and results only — **no production code**. A spike that becomes an
implementation loses its value as a fast falsifier.

```text
docs/architecture/spark-p0-results-<date>.md    the filled results table + Q1–Q5 verdicts
tools/spike/                                     harness, gitignored or clearly marked throwaway
```

### Interfaces

None. M0 produces facts, not code.

### Tests

Not applicable. The measurement *is* the test. Two method rules are mandatory and each prevents a
specific real-looking wrong number: **discard the first call** (PTX JIT after an arm64 rebuild is
paid once), and **read the real layer geometry from `config.json`** before computing any FLOP or KV
figure — several projections still use Gemma-3-27B-family proxies.

### Dependencies

DGX Spark provisioned · models staged to NVMe · the frozen Japanese eval corpus reproducible on the
box.

### Completion criteria

- [ ] Every row of the results table filled. **A blank cell means the spike is not done**
- [ ] Q1, Q1b, Q2, Q3, Q4, Q5 each answered yes/no with evidence
- [ ] Port triage has an outcome per container
- [ ] The engine is named, in writing, with the measurement that selected it
- [ ] Any decision-matrix action is applied or explicitly deferred **with a named owner**
- [ ] Where a measurement contradicts a projection, the GPU OS document is updated

!!! success "M0 succeeds even when the answers are no"
    A clean "vLLM does not work here" on day three is the most valuable output this milestone can
    produce. Optimise for **speed of falsification**, not for confirming the design.

---

## M1 — ABI completion

> **Every breaking change, before a real runner exists to break.**

### Objectives

Land the three additive changes that become `ABI_VERSION` bumps the day M4 ships, and extend the
conformance suite to constrain them. **No GPU. Runs on x86 CI.**

### Deliverables

| # | Deliverable |
|---|---|
| 1 | `LoadProfile.engine_args` |
| 2 | `RunnerStats.bandwidth_bytes_per_step` |
| 3 | `ScheduledRequest.lease` and `.fence` |
| 4 | Two new conformance checks: `cancellation_frees_kv_within_the_bound`, `stats_report_bandwidth` |
| 5 | `NullRunner` satisfies both new checks |
| 6 | `test_no_model_specific_logic.py` extended to scan a second source root |

### Files to create / modify

```text
M  src/spark/interfaces/runner.py         + engine_args, + bandwidth_bytes_per_step
M  src/spark/interfaces/scheduler.py      + ScheduledRequest.lease, .fence
M  src/spark/plugins/conformance.py       + 2 checks in CHECKS
M  src/spark/plugins/adapters/null.py     honour engine_args (record); report bandwidth
M  src/spark/scheduler/request.py         build_scheduled_request carries lease=None
M  tests/architecture/test_no_model_specific_logic.py   second source root
A  tests/unit/test_plugins_conformance_kv.py            the two new checks, in isolation
```

### Interfaces

Three additive fields, all defaulted, all documented ([§24.1](#241-abi-changes-all-additive-all-in-m1)).
`ABI_VERSION` stays `1` — additive fields with defaults do not break a conforming runner.

### Tests

| Test | Asserts |
|---|---|
| `NullRunner` passes all **19** conformance checks | The suite grew and the reference runner still conforms |
| `stats_report_bandwidth` fails against a runner returning zero | The default cannot quietly become the implementation |
| `cancellation_frees_kv_within_the_bound` fails against a runner that frees at GC | The check has teeth — mutation-proven |
| All 634 existing tests green | Additive means additive |

### Dependencies

None. **Starts immediately, in parallel with M0.**

### Completion criteria

- [ ] 19 conformance checks; `NullRunner` passes all
- [ ] Both new checks mutation-proven against a deliberately non-conforming double
- [ ] 634 + new tests green; `mypy --strict` clean; 7/7 contracts kept
- [ ] `ABI_VERSION` unchanged, with the reasoning recorded

---

## M2 — Process split

> **Two processes, one Protocol set, still no GPU.**

### Objectives

Split the runtime into `spark-api` and `spark_engine` with a fake engine behind the socket. Prove
the boundary is a deployment detail by running the same contract suite on both sides.

### Deliverables

| # | Deliverable |
|---|---|
| 1 | The `spark_engine` distribution: `pyproject.toml`, package skeleton, entrypoint |
| 2 | The eighth import-linter contract bounding `spark_engine`'s imports |
| 3 | UDS IPC: framing, correlation, multiplexing, deadlines, out-of-band cancel frames |
| 4 | `RemoteBudgetClient` — a `MemoryBudgetManager` that is a socket |
| 5 | `RemoteRunnerProxy` — a `ModelRunner` that is a socket |
| 6 | `EngineSupervisor` — spawn, handshake, watch, restart with backoff |
| 7 | `EngineState`, `DeviceReport`, `EngineControl` in `spark.interfaces.engine` |
| 8 | A **fake engine** that serves `NullRunner` over the real socket |
| 9 | Redaction extended to the engine's log surface |

### Files to create / modify

```text
A  engine/pyproject.toml
A  engine/src/spark_engine/__init__.py  __main__.py  bootstrap.py
A  engine/src/spark_engine/ipc/protocol.py           frame types, shared
A  engine/src/spark_engine/ipc/server.py             UDS server
A  src/spark/interfaces/engine.py                    EngineState · DeviceReport · EngineControl
A  src/spark/memory/remote.py                        RemoteBudgetClient
A  src/spark/plugins/adapters/remote.py              RemoteRunnerProxy
A  src/spark/bootstrap/supervisor.py                 EngineSupervisor
M  src/spark/bootstrap/container.py                  construct remote impls
M  pyproject.toml                                    the 8th contract
A  tests/engine/                                     engine unit + contract
A  tests/integration/test_process_boundary.py        real UDS, fake engine
```

### Interfaces

[§24.2](#242-the-engine-control-interface). `MemoryBudgetManager` and `ModelRunner` gain
implementations, **not signatures**.

### Tests

| Test | Asserts |
|---|---|
| `MemoryBudgetManager` contract suite against `RemoteBudgetClient` | The remote implementation is behaviourally identical to the local one |
| `ModelRunner` conformance (19 checks) against `RemoteRunnerProxy` | The boundary does not change the ABI. **This is the test that makes the split a deployment detail** |
| Cancel frame is not queued behind chunk traffic | A cancel that waits for the stream it cancels is not a cancel |
| Socket EOF → `LOST`; admission refuses fail-closed | No local-ledger fallback, ever |
| Restart backoff bounded; exhaustion → `FAILED` | No spawn storms |
| Import-linter: `spark_engine` cannot import `spark.scheduler` | The boundary is enforced, not documented |
| `APPROVED_LAYERS` **unchanged** | Still twelve `spark.*` packages |

### Dependencies

M1 (the ABI must be final before it crosses a wire).

### Completion criteria

- [ ] A request traverses the full graph across a real UDS against the fake engine
- [ ] Both memory implementations pass one contract suite; both runners pass one conformance suite
- [ ] 8/8 import-linter contracts; `APPROVED_LAYERS` untouched; the no-GPU contract untouched
- [ ] Kill the fake engine mid-stream: admission fails closed, restart succeeds, service resumes
- [ ] Everything still runs on x86 CI with no GPU

---

## M3 — GPU initialisation and the real authority

> **First hardware milestone. The ledger starts describing device memory.**

### Objectives

Bring up the device in the engine process, measure allocatable memory, build `CudaBudgetManager`
from the measurement, and gate boot on the handshake reconciliation.

### Deliverables

| # | Deliverable |
|---|---|
| 1 | `DeviceProbe` — the only module touching the device |
| 2 | `CudaBudgetManager` — the authority, allocating what it accounts for |
| 3 | Handshake reconciliation as a **fail-closed boot gate** |
| 4 | Fence checking **inside the allocator**, on the write's critical section |
| 5 | Real zeroization on `release(zeroize=True)` |
| 6 | The `gpu` metric family, populated |
| 7 | `/admin/gpu/device` and `/admin/gpu/memory` diagnostics |
| 8 | **Measured**: IPC round trip against the 200 ms admission budget (P2-4) |

### Files to create / modify

```text
A  engine/src/spark_engine/device.py       DeviceProbe
A  engine/src/spark_engine/budget.py       CudaBudgetManager
A  engine/Dockerfile                       arm64 CUDA base (build only; deployment is M7)
M  src/spark/bootstrap/supervisor.py       handshake reconciliation gate
M  src/spark/config/settings.py            allocatable_tolerance_pct, kv_capacity_tolerance_pct
M  src/spark/config/profiles.py            production.memory.allocatable_validated
M  src/spark/gateway/routes/admin.py       gpu/device, gpu/memory
M  src/spark/observability/metrics.py      the gpu family
A  tests/gpu/test_device_probe.py
A  tests/gpu/test_cuda_budget.py
```

### Interfaces

[§24.3](#243-new-engine-side-interfaces). `CudaBudgetManager` satisfies `MemoryBudgetManager`
structurally — **no `free_bytes()`**, now with a real allocator behind the prohibition.

### Tests

| Test | Asserts |
|---|---|
| Contract suite against `CudaBudgetManager` | Three implementations, one behaviour |
| Property test: random reserve/release never exceeds budget, never leaks | Same property as Phase 1, now against a device |
| Measured allocatable within tolerance → boots; below → **refuses** | F-2. Not a warning |
| Compute-capability mismatch → refuses | F-3 |
| Stale fence rejected **inside** the allocator | The check cannot be raced on the client side |
| Ledger vs `nvidia-smi` within 5 % | M-9 |
| IPC round trip p99 < `call_timeout_ms` | P2-4. If it fails, fuse reservation into dispatch |

### Dependencies

**M0** (the engine is known) and **M2** (there is a process to put this in).

### Completion criteria

- [ ] `DeviceProbe` reports `sm_121`, coherent unified memory, measured allocatable and bandwidth
- [ ] Boot refuses when allocatable falls short of `total_device_bytes` beyond tolerance
- [ ] `CudaBudgetManager` passes the same contract suite as the other two implementations
- [ ] `gpu_ledger_divergence_ratio` within 5 % under synthetic load
- [ ] IPC latency measured and recorded against the admission budget

---

## M4 — The first Gemma 4 plugin

> **A real model loads. The runtime still contains no model-specific logic.**

### Objectives

Load Gemma 4 int4 through the five-method ABI, reconcile declared against measured, and enforce
`forbidden_flags` at the point it has never had.

### Deliverables

| # | Deliverable |
|---|---|
| 1 | The engine-native runner — model-agnostic, driven entirely by `LoadProfile` |
| 2 | `plugins/args.py` — argv resolution, **a table keyed by `RunnerKind`** |
| 3 | **The forbidden-flags gate** in `ModelManager`, before reservation (R4, deferred from the architecture revision) |
| 4 | The signed Gemma 4 `model.yaml` in the registry |
| 5 | Real reconciliation: measured `actual_bytes` against the manifest's claim |
| 6 | Warm-up executing manifest-declared shapes |
| 7 | `CapabilityRouter.get_capabilities` **wired** — it is `None` in Phase 1, so matching silently never runs |

### Files to create / modify

```text
A  engine/src/spark_engine/runners/base.py       shared scaffolding, model-agnostic
A  engine/src/spark_engine/runners/<engine>.py   the M0-selected engine
A  src/spark/plugins/args.py                     argv resolution
M  src/spark/models/manager.py                   forbidden-flags gate; real kv grant in LoadProfile
M  src/spark/bootstrap/container.py              wire get_capabilities
A  /models/gemma4-26b-a4b-qat@sha256:.../model.yaml + SIGNATURE   (registry artifact, not source)
A  tests/unit/test_plugins_args.py
A  tests/gpu/test_gemma_load.py
```

### Interfaces

None new. The runner satisfies the unchanged five-method ABI — **that is the milestone's central
claim.**

### Tests

| Test | Asserts |
|---|---|
| The runner passes all **19** conformance checks | It is a valid plugin, not a special case |
| `actual_bytes` within 5 % of declared | M-3; the reconciliation rule fires for real |
| A manifest over-declaring by 6 % → **quarantined** | The asymmetric rule, proven on hardware |
| `--swa-full` in resolved argv → refused **before** reservation | R4. The 6× flag finally has a gate |
| Argv resolution is table-driven, no family branch | `test_no_model_specific_logic.py` + review |
| A Japanese request does not route to an English-only manifest | Capability matching actually runs now |
| A second manifest of a **different family** enables and serves | **O-5.** The strongest test in Phase 2 |
| `test_no_model_specific_logic.py` green across both roots | No `gemma` in either `src/` |

### Dependencies

**M0** (which engine, which artifact format) and **M3** (a budget that can grant weight bytes).

### Completion criteria

- [ ] Gemma 4 int4 reaches `READY` and the alias flips
- [ ] All 19 conformance checks pass against the real runner
- [ ] The forbidden-flags gate refuses before any byte is reserved
- [ ] A second, non-Gemma manifest enables with **zero diff outside `/models`**
- [ ] No model family name in either source root

---

## M5 — Real KV accounting and the leak fix

> **The highest-severity carry-over from Phase 1. Two leaks, one path.**

### Objectives

Price admission against a real model's KV terms, adopt the pool ceiling from what the engine
actually pre-allocated, and close both leaks in [§11.2](#112-the-defect-the-loop-must-close).

### Deliverables

| # | Deliverable |
|---|---|
| 1 | `adopt_kv_capacity` — the ceiling set from the engine's report, clamped to configuration |
| 2 | **Leak 1 closed**: the lease travels on `ScheduledRequest`; `_wrap_stream` releases it in `finally` |
| 3 | **Leak 2 closed**: `_wrap_stream` releases `req.payload.session`, not `ctx.session` |
| 4 | The TTL sweeper becomes **a backstop with an alarm** — WARNING plus a counter, abnormal under normal load |
| 5 | The engine-state gate in admission (`LOST`/`ABSENT`/`DRAINING` → refuse before pricing) |
| 6 | The leak property test |

### Files to create / modify

```text
M  engine/src/spark_engine/budget.py         adopt_kv_capacity
M  src/spark/scheduler/admission.py          engine gate; attach lease to the request
M  src/spark/scheduler/loop.py               _wrap_stream: release lease + payload.session
                                             `del memory` becomes the release it stood in for
M  src/spark/models/manager.py               real kv_pool_bytes grant in LoadProfile
A  tests/unit/test_scheduler_leaks.py        the property test
A  tests/gpu/test_kv_reconciliation.py       g and C solved on hardware
```

### Interfaces

None new. `ScheduledRequest.lease` landed in M1 precisely so this milestone is a wiring change.

### Tests

| Test | Asserts |
|---|---|
| **The leak property** ([§22.3](#223-the-leak-property)) across completed / cancelled / deadline-expired / disconnected / rejected | Zero outstanding leases **and** zero runner sequences, **without the sweeper firing** |
| Session-less request leaves no runner sequence | Leak 2 specifically. This is the case the old code missed |
| Reverting either release makes the property fail | Mutation-proven, both halves independently |
| Engine `LOST` → refuse before pricing | No wasted manifest lookup, and an honest `no_route` rather than a misleading `memory_denied` |
| Reported KV capacity below configured → readiness degrades, ceiling clamps | §12.2 |
| KV `g` and `C` solved on hardware match the manifest within 10 % | M-5, M-6 |

### Dependencies

M4.

### Completion criteria

- [ ] The leak property passes across all five termination modes
- [ ] Both leaks mutation-proven independently
- [ ] `lease_expired` is **rare** under normal load — a non-zero rate is now a bug, not housekeeping
- [ ] KV coefficients measured on Spark and the manifest corrected if they differ

---

## M6 — Streaming and cancellation end to end

> **Real tokens, and a cancel that returns memory rather than a status.**

### Objectives

SSE from a real engine through the existing gateway, with cancellation crossing the process boundary
and freeing KV within one decode step.

### Deliverables

| # | Deliverable |
|---|---|
| 1 | SSE streaming from the engine runner, unchanged gateway |
| 2 | Out-of-band cancel frames, prioritised over chunk traffic |
| 3 | Bounded chunk buffering with cancel-on-overflow — **never an unbounded buffer**, which is state |
| 4 | Client disconnect → generator close → cancel → KV freed |
| 5 | Per-model concurrency from `policy.max_concurrent_sequences`; `max_batch_width` |
| 6 | Latency decomposition instrumented per phase |

### Files to create / modify

```text
M  engine/src/spark_engine/ipc/server.py        cancel frame handling, priority
M  engine/src/spark_engine/runners/base.py      cancellation within one decode step
M  src/spark/plugins/adapters/remote.py         bounded buffer; cancel propagation
M  src/spark/scheduler/dispatch.py              per-model concurrency in DispatchBudget
M  src/spark/observability/metrics.py           gpu_decode_step_seconds, latency phases
A  tests/gpu/test_streaming.py
A  tests/gpu/test_cancellation.py
```

### Interfaces

None new.

### Tests

| Test | Asserts |
|---|---|
| A full generate streams real tokens, terminal chunk carries `finish` | O-1 |
| `cancellation_frees_kv_within_the_bound` passes on hardware | P2-8; the named engine footgun |
| Client disconnect mid-stream frees KV and the lease | F-11 — normal, not an error |
| A slow client does not stall the engine | Bounded buffer; overflow cancels rather than growing |
| Deadline expiry terminates with `FinishReason.DEADLINE` | Distinguishable from cancel in the record |
| Latency decomposition recorded per phase | M-13. An aggregate number cannot be acted on |
| 8 concurrent sessions, mixed context: p50/p95 TTFT and ITL recorded | M-14 |

### Dependencies

M5 (memory must return before load testing means anything).

### Completion criteria

- [ ] Real generated text streams to a client over SSE
- [ ] Cancel frees KV within one decode step, proven by conformance on hardware
- [ ] Eight concurrent sessions sustained; latency decomposition recorded
- [ ] No unbounded buffer anywhere on the streaming path

---

## M7 — Docker GPU image

> **Two images. The control plane still builds anywhere.**

### Objectives

Ship the engine image and the two-service deployment, with every zero-persistence control intact and
asserted.

### Deliverables

| # | Deliverable |
|---|---|
| 1 | `engine/Dockerfile` — NGC arm64 CUDA base, non-root, read-only rootfs |
| 2 | Two-service compose with GPU reservation and the shared tmpfs for the UDS |
| 3 | `test_compose_stateless.py` extended to both services |
| 4 | **A container boot check** — the gap that let three defects reach `docker-compose.yml` |
| 5 | Engine health check distinct from model readiness |

### Files to create / modify

```text
M  engine/Dockerfile                              runtime stage, GPU deps
M  docker-compose.yml                             + spark-engine service
M  docker-compose.dev.yml                         dev overlay for both
M  tests/architecture/test_compose_stateless.py   both services
A  tests/gpu/test_container_boot.py               the missing gate
```

### Interfaces

None.

### Tests

| Test | Asserts |
|---|---|
| Both services: `read_only`, tmpfs with `noexec,nosuid,nodev`, `cap_drop: ALL`, `ulimits.core: 0` | Every Phase 1 control, both images |
| No named volumes; every bind carries `:ro` | Mutation-proven already; now over two services |
| **The container starts and answers `/health/live`** | The check that has never run |
| The UDS lives in tmpfs, not a host bind | Otherwise it is a writable path the auditor counts |
| Weights are not in any image layer | Licensing and pull size |
| `spark-api` still builds on x86 with no CUDA | The control plane stays portable |

### Dependencies

M2 (the process exists) and M3 (it needs a GPU base).

### Completion criteria

- [ ] `docker compose up` starts both services; `/health/live` answers; `/health/ready` is correct
- [ ] `spark-api` image contains no CUDA and builds on x86
- [ ] All compose assertions pass over both services
- [ ] Container boot is in CI, not a manual step

---

## M8 — Failure recovery

> **Engine death is survivable, and never degrades into guessing.**

### Objectives

Make every failure mode in [§20.1](#201-the-failure-modes-phase-2-introduces) either succeed or
refuse. Nothing falls back to a remembered number.

### Deliverables

| # | Deliverable |
|---|---|
| 1 | `LOST` detection: socket EOF, process reaping, and a **hang threshold** (F-5) |
| 2 | Restart with exponential backoff, bounded attempts, `FAILED` terminal |
| 3 | In-flight streams terminate with `FinishReason.ERROR` on engine death |
| 4 | Lease abandonment on restart, and a fresh ledger from a fresh probe |
| 5 | **`disable()` terminates the runner process** (B8) — the `note=` warning in the code becomes true |
| 6 | `gpu_allocation_failures_total` and readiness degradation on ledger/device disagreement (F-9) |
| 7 | `/admin/engine` diagnostics |

### Files to create / modify

```text
M  src/spark/bootstrap/supervisor.py       LOST detection, hang threshold, backoff
M  src/spark/models/manager.py             disable() terminates the process
M  src/spark/scheduler/loop.py             in-flight termination on LOST
M  src/spark/gateway/routes/admin.py       /admin/engine
A  tests/integration/test_engine_failure.py    fake engine, fault injection
A  tests/gpu/test_engine_kill.py               the real thing
```

### Interfaces

None new; `EngineControl.restart` landed in M2.

### Tests

| Test | Asserts |
|---|---|
| SIGKILL mid-stream → `LOST`, admission fails closed, restart, service resumes | O-7, F-4 |
| **No local-ledger fallback in `LOST`** | The single most important negative test in Phase 2 |
| A hung engine is treated as `LOST` | F-5. Alive and unresponsive is worse than dead |
| A single IPC timeout does **not** mark `LOST` | F-6. A threshold, not a sample |
| Restart budget exhausted → `FAILED`, no loop | F-12 |
| `disable()` terminates the process; device memory returns | B8; verified with `nvidia-smi` |
| Ledger/device divergence degrades readiness | F-9 |
| Never a core dump on crash | B9 — the KV pool must not reach disk |

### Dependencies

M6 (there must be streams to interrupt) and M7 (restart is process-level).

### Completion criteria

- [ ] Every F-1 … F-12 mode has a test and a defined response
- [ ] Fail-closed proven under `LOST` — no fallback ledger, mutation-proven
- [ ] `disable()` returns device memory, verified externally
- [ ] Restart is bounded; exhaustion needs an operator

---

## M9 — Observability and the exit gate

> **Prove it, then close Phase 2.**

### Objectives

Complete the metric surface and diagnostics, run the exit gate, and record the measured baseline
that replaces the declared one.

### Deliverables

| # | Deliverable |
|---|---|
| 1 | Every `gpu` metric populated; cardinality audited (no tenant/session/request labels) |
| 2 | Diagnostics complete: device, memory, residency, runner stats, engine |
| 3 | Decision log verified against real byte figures |
| 4 | `privacy_disk_writes_outside_tmpfs_total == 0` under a full run |
| 5 | **The Phase 2 exit gate**, executed |
| 6 | A **measured** baseline document replacing the declared figures in the budget |

### Files to create / modify

```text
M  src/spark/observability/metrics.py            completion + cardinality audit
M  src/spark/gateway/routes/admin.py             remaining diagnostics
A  tests/gpu/test_exit_gate.py                   the gate
A  docs/architecture/spark-phase2-baseline-<date>.md   measured, replacing declared
```

### Interfaces

None.

### Tests

The exit gate ([§28.2](#282-the-phase-2-exit-gate)), in full.

### Dependencies

M8.

### Completion criteria

- [ ] The exit gate passes end to end
- [ ] Zero leases and zero runner sequences after N requests, **sweeper never fired**
- [ ] Ledger and device within 5 % under load
- [ ] `privacy_disk_writes_outside_tmpfs_total == 0`
- [ ] 634 Phase 1 tests green; `mypy --strict` clean; 8/8 contracts kept
- [ ] The measured baseline is written down and the declared figures superseded

---

## Roadmap summary

| M | Milestone | GPU? | Depends on | The one thing it proves |
|---|---|---|---|---|
| **M0** | Engine selection | **Yes** | hardware | Which engine, with evidence |
| **M1** | ABI completion | No | — | Every breaking change landed before it breaks |
| **M2** | Process split | No | M1 | The boundary is a deployment detail |
| **M3** | GPU init + authority | Yes | M0, M2 | The ledger describes memory it allocated |
| **M4** | First Gemma 4 plugin | Yes | M0, M3 | A real model loads through an unchanged ABI |
| **M5** | Real KV + leak fix | Yes | M4 | Memory comes back |
| **M6** | Streaming + cancellation | Yes | M5 | Real tokens; cancel returns memory |
| **M7** | Docker GPU image | Yes | M2, M3 | It boots in a container |
| **M8** | Failure recovery | Yes | M6, M7 | Engine death is survivable |
| **M9** | Observability + exit gate | Yes | M8 | Phase 2 is done, and measured |

### Sequencing notes

- **M1 and M2 start now**, in parallel with M0. Neither needs a GPU, and both are on the critical
  path for everything after.
- **Nothing between M3 and M9 starts until M0 reports.** M3 and M4 both build against a specific
  engine, and building against the wrong one is the expense the spike exists to avoid.
- **M0 answering "no" to Q1 does not invalidate M1 or M2.** The ABI and the process split are
  engine-agnostic — which is the whole reason to do them first.
- If **Q1b** forces a re-quantization, **Q3 and Q4 re-run before M4**. A different quantization is a
  different model for both memory and quality.

---

## Related

- [Phase 1 foundation design](spark-runtime-phase1.md) — the control plane this builds on
- [Phase 0 Completion Report](../architecture/spark-phase0-completion-2026-07-27.md) — the four blockers M0 closes, and the measurement plan M3–M9 execute
- [Architecture Revision 2026-07-27](../architecture/spark-architecture-revision-2026-07-27.md) — the Gemma 4 baseline, the 128 GB budget, and R4 which M4 finally closes
- [Implementation Feasibility Review](../architecture/implementation-feasibility-review-2026-07-26.md) — B1, B7 and B8, which shape the process topology
- [SHINRAI GPU OS](../architecture/spark-gpu-os.md) — the serving architecture and the plugin ABI
- [Spark stateless compute](../architecture/spark-stateless-compute.md) — zero-persistence controls and the arm64 port list
- [P0 platform spike](../architecture/spark-p0-spike.md) — the specification M0 executes
