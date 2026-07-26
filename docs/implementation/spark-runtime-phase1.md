---
title: Spark Runtime — Phase 1 foundation design
description: Design for the Spark Runtime control-plane skeleton. Project structure, interfaces, dependency graph, configuration, Docker layout, testing strategy and implementation order. No inference, no CUDA, no models.
date: 2026-07-26
last_updated: 2026-07-26
---

# Spark Runtime — Phase 1 foundation design

!!! success "Blocking decisions resolved 2026-07-26 — design approved to implement"
    The four questions that could have changed interface signatures are answered in
    [§14.0](#140-resolved-decisions), and all four confirm the design as written, so **no signature
    in [§5](#5-interfaces) changes**. Implementation may proceed in the order given in
    [§15](#15-step-by-step-implementation-order). Six questions remain open
    ([Q5–Q10](#q5-repository-location-and-boundary)); each is scoped to a single module and its
    recommendation stands as the working default until overridden.

| Field | Value |
|---|---|
| Milestone | **Phase 1 — foundation only** |
| In scope | Project structure · interfaces · DI · config · logging · metrics · health · API skeleton · scheduler skeleton · plugin manager skeleton · model manager skeleton · memory budget manager skeleton · admission controller skeleton |
| Explicitly out of scope | Inference · CUDA · models · OCR · embeddings · reranker · Desktop · Hermes |
| Authority when documents disagree | [Implementation Feasibility Review 2026-07-26](../architecture/implementation-feasibility-review-2026-07-26.md) |
| Maps to | [`spark-gpu-os.md` §20](../architecture/spark-gpu-os.md#20-build-sequence) phase **P1**, minus the model |
| Language | Python 3.12, asyncio, FastAPI — [rationale](#21-why-python-and-why-that-is-forced-not-chosen) |

---

## 1. High-level implementation plan

### 1.1 What Phase 1 is

Phase 1 builds the **control plane and its seams**, and nothing that touches a GPU. The test of
success is not that anything infers — it is that a request can traverse the entire skeleton and come
back, with a full decision log, against a runner that returns a fixed string.

> **Phase 1 exit gate.** A `POST /v1/generate` from a client with a valid identity traverses
> gateway → middleware → admission → fairness → memory reservation → queue → router → `NullRunner`
> → release → metrics, and returns a stubbed response. `GET /health` reports every component.
> `GET /health/ready` reports **not ready** because zero model plugins are registered. The decision
> log for that request explains every choice made. `mypy --strict` and the import-linter contracts
> pass. No CUDA, no model, no GPU present on the build machine.

That gate is deliberately unglamorous and deliberately end-to-end. A skeleton that cannot carry one
request is not a skeleton, it is a folder tree.

### 1.2 The four decisions Phase 1 must get right

Everything else in Phase 1 is replaceable later at low cost. These four are not, because every call
site depends on their shape.

| # | Decision | Why it cannot be deferred |
|---|---|---|
| 1 | **The memory interface is an authority, not a ledger** | If the API exposes "how much is free?" and lets callers decide, [B1](../architecture/implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate) is rebuilt in a new language. The public surface must be `try_reserve()`, never `get_free_bytes()`. See [§5.3](#53-memory-the-interface-shape-is-the-enforcement) |
| 2 | **Every memory and runner call is `async` and transport-agnostic** | In Phase 1 the GRM is in-process. From Phase 2 it lives in the engine process, because that is where allocation happens. Sync signatures would force rewriting every call site. See [§14 Q1](#q1-which-process-owns-the-grm) |
| 3 | **`RequestContext` is threaded through everything from day one** | The feasibility review's [top observability requirement](../architecture/implementation-feasibility-review-2026-07-26.md#part-9-observability) is a request ID spanning the whole path. Retrofitting it is a change to every interface |
| 4 | **`RequestContext` structurally cannot carry user content** | Privacy is enforced by the type, not by reviewer discipline. See [§5.1](#51-common-the-request-context) |

### 1.3 Sequencing rationale

Phase 1 contains **no CUDA and no arm64-specific code**, which is a deliberate scheduling choice.
It means the entire foundation builds, type-checks and tests on x86 CI and on a developer Mac, while
the [P0 arm64 + sm_121 spike](../architecture/spark-p0-spike.md) runs in parallel on the real
hardware. The single largest programme risk — *does vLLM build on GB10* — is therefore isolated to
Phase 2 and cannot block Phase 1. If the spike fails and serving falls back to llama.cpp, Phase 1 is
unaffected: that is precisely what the runner ABI abstracts.

---

## 2. Architecture mapping to the source documents

### 2.1 Why Python, and why that is forced not chosen

| Constraint | Consequence |
|---|---|
| [B1](../architecture/implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate): the memory manager must live in the process that allocates | The allocating process is the inference engine |
| The engine is vLLM (or llama.cpp via `llama-cpp-python`) | vLLM exists only as a Python library. There is no C ABI, no sidecar protocol, no binding for another language |
| Therefore | The Spark Runtime is **Python**. Rust, Go and TypeScript were not viable — not preferable-but-rejected, *not viable*, because none can host the engine in-process |

Secondary confirmation: every existing Spark-side service (ingest, brain, factory, ASR) is already
Python, so the arm64 port list in
[`spark-stateless-compute.md` §8](../architecture/spark-stateless-compute.md#8-arm64-blackwell-port-list)
already assumes a Python toolchain on this box.

**Stack:** Python 3.12 · `asyncio` · FastAPI + uvicorn · `pydantic` v2 (manifests, DTOs) ·
`pydantic-settings` (config) · `structlog` (logging) · `prometheus-client` (metrics) ·
`pytest` + `pytest-asyncio` · `mypy --strict` · `ruff` · `import-linter` (architecture enforcement).

### 2.2 What Phase 1 takes verbatim from the documents

| Source | Contract Phase 1 must honour exactly |
|---|---|
| [`spark-gpu-os.md` §4.4](../architecture/spark-gpu-os.md#44-the-model-plugin-abi) | The runner ABI is **exactly five methods**: `Describe`, `Load`, `Execute`, `Release`, `Stats`. `Load` reports **actual** bytes; a plugin under-declaring by >5 % is quarantined. `Execute` honours cancellation within one decode step |
| [`spark-gpu-os.md` §4.4](../architecture/spark-gpu-os.md#44-the-model-plugin-abi) | The manifest is the entire contract; the runtime **never introspects weights**. `apiVersion: shinrai.model/v1`, and the KV cost model is the documented two-term form `n·kv_bytes_per_token + kv_seq_const_bytes` |
| [`spark-gpu-os.md` §4.4](../architecture/spark-gpu-os.md#44-the-model-plugin-abi) | **Alias indirection**: clients request `shinrai-genius`, never a version. Swap is an atomic pointer flip after the new runner proves healthy |
| [`spark-gpu-os.md` §4.2](../architecture/spark-gpu-os.md#42-the-residency-state-machine) | Residency states are modelled in Phase 1 even though no model loads |
| [`spark-stateless-compute.md` §7](../architecture/spark-stateless-compute.md#7-the-zero-persistence-enforcement-mechanism) | Read-only rootfs · tmpfs-only scratch · no writable volumes · content-free logging · bounded KV TTL · **auditor gates `/health`** |
| [`spark-stateless-compute.md` §13](../architecture/spark-stateless-compute.md#13-port-and-interface-registry) | Control plane binds `8900–8999`. Phase 1 uses 8900 / 8901 / 8902 |

### 2.3 What Phase 1 changes, on the feasibility review's authority

These are places where the older documents are superseded. Naming them prevents an engineer
implementing the earlier text.

| Older text | Superseded by | Phase 1 does |
|---|---|---|
| [§6.1](../architecture/spark-gpu-os.md#61-why-hierarchical-rather-than-global-or-per-model) hierarchical **two-level** scheduler | [F9](../architecture/implementation-feasibility-review-2026-07-26.md#f9-there-are-five-schedulers-and-no-final-authority): server admission is the single final authority | Implements **one** scheduler loop. The engine's internal batch scheduler is vLLM's and is not ours to write. We own exactly one loop |
| [§6.3](../architecture/spark-gpu-os.md#63-fairness-drf-over-two-resources) DRF fairness | [B10](../architecture/implementation-feasibility-review-2026-07-26.md#b10-fairness-is-specified-over-two-of-the-four-scarce-resources) | `FairnessPolicy` + a **per-tenant token bucket** over prefill cost. No DRF |
| §2.2 container-per-runner for all models | [B1](../architecture/implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate) | **One** in-process LLM runner; non-LLM runners stay out-of-process. Two transports, one ABI |
| §4.3 warm pools of multiple LLMs | B1 | Residency model supports it; Phase 1 policy config defaults to a single pinned LLM |
| vLLM `sleep_mode` for residency | [B7](../architecture/implementation-feasibility-review-2026-07-26.md#b7-vllm-sleep_mode-does-not-work-on-unified-memory) | Not modelled. Residency transitions are **process-granular** ([B8](../architecture/implementation-feasibility-review-2026-07-26.md#b8-model-unload-does-not-return-memory-to-the-pool)) |
| Health = liveness | [F6](../architecture/implementation-feasibility-review-2026-07-26.md#f6-what-actually-works-in-the-compute-plane) | Three distinct probe kinds: startup, liveness, **readiness** |
| Queue depth only | [F7](../architecture/implementation-feasibility-review-2026-07-26.md#f7-queue-sufficiency) | `AdmissionDecision` carries `predicted_start_ms` |
| Shutdown "quiesce, flush, checkpoint" | [Part 8](../architecture/implementation-feasibility-review-2026-07-26.md#part-8-lifecycle) | Every `stop()` takes a **deadline**. Unbounded shutdown is not expressible |

### 2.4 Process topology

This is the one place where an architecture document and a library's reality collide, and Phase 1
must take a position. [B1](../architecture/implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)
requires the memory manager to be in-process with the allocator. vLLM V1 runs its engine core in a
**separate process** by default, to escape the GIL. Both cannot be satisfied by putting the GRM in
the API process.

**Position taken: the GRM lives wherever allocation happens, and admission asks it.** Admission
never models memory; it calls an authority that can refuse. That preserves the substance of B1 — one
allocator that can actually say no — while conceding that the allocator does not live in the HTTP
process.

```mermaid
flowchart TB
    subgraph DESKTOPS["Desktops · own all permanent state"]
        D1["Desktop A"]
        D2["Desktop B"]
    end

    subgraph SPARK["Spark Runtime · owns compute only"]
        subgraph API["Process: spark-api  (Phase 1 builds ALL of this)"]
            GW["Gateway · ASGI<br/>middleware · DTO · routing"]
            SCHED["Scheduler loop<br/>queues · fairness · router"]
            ADM["Admission controller"]
            MM["Model Manager<br/>registry · aliases · residency"]
            HEALTH["Health aggregator"]
            OBS["Observability<br/>logs · metrics · decision log"]
            PLAT["Host assertions<br/>swap · hibernate · coredump · fs"]
        end

        subgraph ENGINE["Process: engine host  (Phase 2+)"]
            GRM["GPU Resource Manager<br/><b>the authority</b>"]
            LLM["single LLM runner<br/>in-process with GRM"]
        end

        subgraph SIDE["Processes: non-LLM runners  (Phase 4+)"]
            EMB["embed"]
            RR["rerank"]
            OCR["ocr / vision / asr"]
        end
    end

    D1 -->|mTLS| GW
    D2 -->|mTLS| GW
    GW --> ADM --> SCHED
    ADM -.->|"try_reserve() · binding"| GRM
    SCHED --> MM
    MM -->|in-process adapter| LLM
    MM -->|remote adapter| EMB
    MM -->|remote adapter| OCR
    HEALTH --- GRM
    PLAT --> HEALTH

    style ENGINE stroke-dasharray: 5 5
    style SIDE stroke-dasharray: 5 5
```

Phase 1 builds `spark-api` in full and stubs the dashed boxes behind their interfaces. **In Phase 1
the GRM runs in-process as an in-memory authority** — a real implementation of a real interface that
happens to account for a configured budget rather than CUDA memory. That is not a placeholder; it is
the same object graph with a different backing store, and it is fully testable.

---

## 3. Folder structure

```text
projects/spark/
├── pyproject.toml                    single source of deps, tool config, ruff/mypy/import-linter
├── README.md
├── Dockerfile
├── docker-compose.yml
├── docker-compose.dev.yml
├── config/
│   ├── base.toml                     defaults shared by all environments
│   ├── development.toml
│   ├── testing.toml
│   └── production.toml
├── src/spark/
│   ├── __init__.py
│   ├── __main__.py                   entrypoint: parse env, build, run, handle signals
│   │
│   ├── common/                       vocabulary. No policy, no I/O, no siblings imported
│   │   ├── ids.py                    RequestId, TenantId, SessionId, LeaseId, ModelDigest…
│   │   ├── context.py                RequestContext, TraceContext, Deadline
│   │   ├── cancel.py                 CancelToken, linked cancellation
│   │   ├── errors.py                 the error taxonomy, one class per failure mode
│   │   ├── clock.py                  Clock protocol + system/fake — determinism in tests
│   │   ├── result.py                 Outcome[T] for expected failure (denial, quarantine)
│   │   └── units.py                  Bytes, Tokens, Millis — no bare ints in signatures
│   │
│   ├── interfaces/                   Protocols ONLY. Imports common. Imports nothing else
│   │   ├── lifecycle.py              Component: start(), stop(deadline)
│   │   ├── memory.py                 MemoryBudgetManager, KVBudget, KVCostModel
│   │   ├── runner.py                 ModelRunner — the five-method ABI
│   │   ├── model_manager.py          ModelRegistry, AliasTable, ResidencyController
│   │   ├── scheduler.py              AdmissionPolicy, QueuePolicy, FairnessPolicy, Router
│   │   ├── health.py                 HealthProvider
│   │   ├── metrics.py                MetricsSink
│   │   └── plugin.py                 PluginSource, PluginValidator
│   │
│   ├── config/
│   │   ├── settings.py               the typed root: Settings and its nested models
│   │   ├── loader.py                 layering: base → env file → env vars → CLI
│   │   └── profiles.py               Environment enum + per-profile invariants
│   │
│   ├── observability/
│   │   ├── logging.py                structlog config, content-free processors
│   │   ├── redaction.py              the processor that drops anything not allow-listed
│   │   ├── metrics.py                Prometheus + Null sinks, the registry
│   │   ├── decisions.py              DecisionLog — why admission chose what it chose
│   │   └── correlation.py            contextvar binding of RequestContext to log records
│   │
│   ├── health/
│   │   ├── registry.py               components register themselves
│   │   ├── aggregator.py             worst-of rollup, per-probe-kind
│   │   └── probes.py                 Probe, ProbeKind, Status
│   │
│   ├── hostguard/                    the ONLY module permitted to touch the host OS
│   │   ├── assertions.py             swap off · hibernate masked · coredumps off · rootfs ro
│   │   ├── filesystem.py             tmpfs scratch, writable-path audit
│   │   └── auditor.py                ZeroPersistenceAuditor — gates readiness
│   │
│   ├── memory/
│   │   ├── budget.py                 InMemoryBudgetManager — the Phase 1 authority
│   │   ├── kv_cost.py                the two-term KV model. Pure arithmetic, fully testable
│   │   ├── leases.py                 Lease, fence tokens, TTL sweeper
│   │   └── snapshot.py               observability view. Never an admission input
│   │
│   ├── models/
│   │   ├── manifest.py               the model.yaml schema as pydantic. Strict, fail-closed
│   │   ├── registry.py               filesystem-backed plugin discovery + signature check
│   │   ├── aliases.py                alias → digest, atomic flip, rollback
│   │   ├── manager.py                ModelManager: discover, enable, drain, disable
│   │   ├── residency.py              the state machine from §4.2
│   │   └── reconcile.py              declared vs actual bytes, 5 % quarantine rule
│   │
│   ├── plugins/
│   │   ├── adapters/
│   │   │   ├── in_process.py         adapter for the single co-resident LLM runner
│   │   │   ├── remote.py             adapter for out-of-process runners over HTTP
│   │   │   └── null.py               NullRunner — deterministic, no GPU. Phase 1's runner
│   │   ├── conformance.py            the suite EVERY runner must pass, shipped as a fixture
│   │   └── capabilities.py           capability matching: request needs vs manifest declares
│   │
│   ├── scheduler/
│   │   ├── request.py                ScheduledRequest, WorkloadClass, Priority, Cost
│   │   ├── queues.py                 per-class queues, bounded, with drop policy
│   │   ├── admission.py              AdmissionController — the single final authority
│   │   ├── fairness.py               per-tenant token bucket over prefill cost
│   │   ├── router.py                 alias + capabilities → runner handle
│   │   ├── loop.py                   the one scheduler loop. Tick, drain, dispatch
│   │   └── prediction.py             predicted_start_ms from queue state
│   │
│   ├── gateway/
│   │   ├── app.py                    ASGI app assembly. Takes its deps as arguments
│   │   ├── middleware/
│   │   │   ├── correlation.py        mint/propagate RequestId, bind to log context
│   │   │   ├── identity.py           mTLS or token → TenantId. Fail closed
│   │   │   ├── limits.py             body size, concurrency window, timeouts
│   │   │   └── errors.py             error taxonomy → HTTP. The only place that maps
│   │   ├── routes/
│   │   │   ├── generate.py           POST /v1/generate  (skeleton, NullRunner)
│   │   │   ├── embed.py              POST /v1/embed     (skeleton, 501)
│   │   │   ├── health.py             GET /health, /health/live, /health/ready
│   │   │   ├── metrics.py            GET /metrics
│   │   │   └── admin.py              model enable/disable/alias. Loopback only
│   │   └── dto/
│   │       ├── requests.py           wire-in models
│   │       ├── responses.py          wire-out models
│   │       └── errors.py             the error envelope
│   │
│   └── bootstrap/
│       ├── container.py              the composition root. The ONLY module importing concretes
│       ├── wiring.py                 build order, dependency assertions
│       └── shutdown.py               ordered, deadline-bounded teardown
└── tests/
    ├── unit/                         mirrors src/ one-to-one
    ├── contract/                     Protocol conformance: every impl of every interface
    ├── integration/                  real object graph, NullRunner, no network
    ├── architecture/                 import-linter contracts, no-content-in-context lint
    └── fixtures/                     manifests, fake clock, fake identity, sample requests
```

### 3.1 Why every folder exists

| Folder | Single responsibility | Why it is separate, and what breaks if it is not |
|---|---|---|
| `common/` | The shared vocabulary — ids, context, errors, units, time | If ids and errors live with their users, every module invents its own and the boundaries blur. It imports **nothing**, so it can never create a cycle |
| `interfaces/` | Protocol definitions and nothing else | This is the seam that makes the system testable and the plugin system real. It is a leaf module by contract, verified in CI. Without the separation, `scheduler` imports `memory` concretely and the "GPU-independent" requirement quietly dies |
| `config/` | Turning untyped environment into one typed, validated object | Keeps `os.environ` out of every other module. Configuration errors then surface at startup, not on the first request at 3 a.m. |
| `observability/` | Logging, metrics, decision records, correlation | Cross-cutting, so it must not belong to any one subsystem. It also owns **redaction**, which is a privacy control and needs one place to be audited |
| `health/` | Probe collection and rollup | The gateway aggregates health but must not *know* about every component. Registry + aggregator inverts that dependency |
| `hostguard/` | The only module allowed to inspect the host OS | [B9](../architecture/implementation-feasibility-review-2026-07-26.md#b9-hibernation-writes-every-users-kv-cache-to-disk) requires asserting swap/hibernation/coredumps are off. Concentrating host access in one module makes that reviewable and mockable. Named `hostguard`, not `platform`, so that no module in the tree reads like the standard-library one — and because the name states the job |
| `memory/` | Budget authority and KV arithmetic | Must be GPU-independent per the milestone brief. Separation is what lets a CUDA-backed implementation replace it in Phase 2 with zero call-site changes |
| `models/` | What models exist, which alias points where, what state each is in | Model identity is a control-plane concern, distinct from *running* a model. Conflating them is how Gemma-specific logic leaks into the runtime |
| `plugins/` | How a runner is reached and whether it conforms | Keeps the transport (in-process vs HTTP) out of the model manager. The manager deals in `ModelRunner`; only adapters know the wire |
| `scheduler/` | Ordering, fairness, admission, routing | One folder, one loop, one authority per [F9](../architecture/implementation-feasibility-review-2026-07-26.md#f9-there-are-five-schedulers-and-no-final-authority). Splitting it invites a second scheduler to appear |
| `gateway/` | HTTP: parsing, identity, limits, error mapping | The only module that knows about HTTP. Everything below it is protocol-agnostic, so a future gRPC or MCP surface is additive |
| `bootstrap/` | Constructing the object graph | Every other module receives dependencies; only this one chooses them. This is what makes DI real without a framework |
| `tests/architecture/` | Enforcing the above as executable contracts | A layering rule that is not machine-checked is a comment |

---

## 4. Module responsibilities

The table states, for each module, what it owns and — as importantly — what it must never do.

| Module | Owns | Must never |
|---|---|---|
| `common` | Value types, error taxonomy, cancellation, clock | Do I/O. Import any sibling |
| `interfaces` | Protocols | Contain logic, defaults, or a single `import` from a concrete module |
| `config` | The typed `Settings` tree and its validation | Be read outside `bootstrap` and `__main__`. Modules receive their slice, not the root |
| `observability.logging` | Structured, content-free records | Emit anything not allow-listed by `redaction` |
| `observability.decisions` | A record per admission decision: inputs, choice, reason | Be optional. A decision without a record is a bug |
| `observability.metrics` | Counters, gauges, histograms | Contain business logic or make decisions |
| `health` | Registry, rollup, three probe kinds | Perform remediation. It reports; the scheduler and manager act |
| `hostguard.auditor` | Verifying the zero-persistence controls hold | Attempt to *fix* the host. It asserts and fails closed |
| `memory.budget` | The single authority on whether an allocation may proceed | Expose free-bytes as a decision input ([§5.3](#53-memory-the-interface-shape-is-the-enforcement)) |
| `memory.kv_cost` | The two-term KV estimate from a manifest | Guess. If a manifest lacks either term, loading is refused |
| `models.manifest` | The `shinrai.model/v1` schema, strictly | Accept unknown fields, or coerce. Fail closed |
| `models.registry` | Discovery, signature verification, immutable digests | Mutate a manifest, or trust an unsigned artifact |
| `models.aliases` | `alias → digest`, atomic flip, rollback | Let a client name a digest directly on the data path |
| `models.residency` | The residency state machine | Free memory by object deletion. Transitions are process-granular ([B8](../architecture/implementation-feasibility-review-2026-07-26.md#b8-model-unload-does-not-return-memory-to-the-pool)) |
| `models.reconcile` | Declared vs actual bytes; the 5 % quarantine rule | Let a runner that under-declares stay eligible |
| `plugins.conformance` | The behavioural contract every runner must satisfy | Be optional for "trusted" runners. There are no trusted runners |
| `scheduler.admission` | The **single final authority** on admitting GPU work | Be bypassed by any route, including admin |
| `scheduler.fairness` | Per-tenant prefill token bucket | Implement DRF ([B10](../architecture/implementation-feasibility-review-2026-07-26.md#b10-fairness-is-specified-over-two-of-the-four-scarce-resources)) |
| `scheduler.loop` | The one tick that drains queues and dispatches | Duplicate the engine's internal batching |
| `gateway.middleware.identity` | Mapping a credential to a `TenantId` | Default to an anonymous tenant. Fail closed |
| `gateway.middleware.errors` | Error taxonomy → HTTP status and envelope | Let any other module raise `HTTPException` |
| `bootstrap.container` | Construction and wiring | Contain policy. It assembles; it does not decide |

---

## 5. Interfaces

Signatures below are the design artifact under review. Bodies are omitted by intent.

### 5.1 `common`: the request context

```python
# spark/common/context.py
from typing import Final, NewType

RequestId = NewType("RequestId", str)   # ULID: time-ordered, sortable in logs
TenantId  = NewType("TenantId", str)    # the isolation AND fairness key — see §14 Q2
SessionId = NewType("SessionId", str)   # ephemeral KV handle. NOT a stored session

class WorkloadClass(StrEnum):
    INTERACTIVE = "interactive"   # a user is watching. Latency-critical
    BULK        = "bulk"          # ingest, embedding backfill. Throughput-oriented
    MAINTENANCE = "maintenance"   # warmup, eval, graph capture. Preemptible

@dataclass(frozen=True, slots=True)
class RequestContext:
    """Threaded through every call. Carries identity and intent — never content.

    Privacy invariant: this type has no field capable of holding user text,
    filenames, or answers. tests/architecture/test_no_content.py asserts that
    every field is an id, an enum, or a number. Adding a `str` payload field
    fails CI.
    """
    request_id:    RequestId
    tenant:        TenantId
    session:       SessionId | None
    workload:      WorkloadClass
    deadline:      Deadline
    received_at_ns: int
    cancel:        CancelToken
    attempt:       int = 0
```

The docstring is load-bearing: it names the invariant, and
[`tests/architecture`](#152-architecture-tests-the-unusual-ones) enforces it. This is how the
"content-free logging" control in
[`spark-stateless-compute.md` §7](../architecture/spark-stateless-compute.md#7-the-zero-persistence-enforcement-mechanism)
stops being a promise.

### 5.2 Lifecycle

```python
# spark/interfaces/lifecycle.py
class Component(Protocol):
    @property
    def component_id(self) -> ComponentId: ...

    async def start(self) -> None:
        """Idempotent. Raises StartupError to abort boot — fail closed."""

    async def stop(self, deadline: Deadline) -> None:
        """MUST return by `deadline`. Unbounded shutdown is not expressible.

        Every stage of teardown must be individually survivable if skipped:
        clean shutdown is an optimisation, never a correctness requirement.
        (Feasibility review, Part 8.)
        """
```

### 5.3 Memory: the interface shape *is* the enforcement

```python
# spark/interfaces/memory.py
class MemoryBudgetManager(Protocol):
    """The single authority on device memory.

    DESIGN RULE — do not add a `free_bytes()` to this Protocol.
    Exposing free memory as a queryable number lets callers decide for
    themselves, which is exactly the advisory-ledger defect that makes the
    GPU Resource Manager unenforceable (feasibility review B1). Callers may
    only *ask for* memory and be told yes or no.
    """

    async def try_reserve(self, req: ReservationRequest) -> Outcome[Reservation, Denial]:
        """Atomically reserve, or refuse with a machine-readable reason."""

    async def commit(self, lease: LeaseId, actual_bytes: Bytes) -> Outcome[None, Quarantine]:
        """Reconcile a reservation against reality. Over-run by >5 % quarantines
        the plugin (spark-gpu-os.md §4.4)."""

    async def release(self, lease: LeaseId, *, zeroize: bool) -> None: ...

    async def renew(self, lease: LeaseId) -> Outcome[Reservation, Denial]:
        """Leases expire. A holder that stops renewing loses the reservation."""

@dataclass(frozen=True, slots=True)
class Reservation:
    lease:      LeaseId
    bytes:      Bytes
    fence:      int          # monotonic. Stale-holder writes are rejected (F5)
    expires_at: Deadline
    pool:       PoolId       # weights | kv | activation | scratch

@dataclass(frozen=True, slots=True)
class Denial:
    reason:        DenialReason   # NO_CAPACITY | OVER_TENANT_QUOTA | POOL_EXHAUSTED …
    retry_after_ms: Millis | None
    would_need:    Bytes
```

```python
class KVCostModel(Protocol):
    """Pure arithmetic over a manifest. No GPU, fully testable in Phase 1."""

    def sequence_bytes(self, m: ModelManifest, n_tokens: Tokens) -> Bytes:
        """n_tokens * kv_bytes_per_token + kv_seq_const_bytes.

        Both terms are mandatory. The constant term is the iSWA local-window
        cost and dominates for short sequences — omitting it under-counts a
        4k session by ~70 %. (spark-gpu-os.md §3.1 / §21.0.)
        """

    def admit_estimate(self, m: ModelManifest, seqs: Sequence[Tokens]) -> Bytes: ...

class KVBudget(Protocol):
    """The future KV API required by the milestone brief. Shaped now, backed later."""
    async def try_admit_sequence(self, ctx: RequestContext, model: ModelDigest,
                                 est_tokens: Tokens) -> Outcome[KVHandle, Denial]: ...
    async def release_sequence(self, handle: KVHandle) -> None: ...
    async def sweep_expired(self, ttl: Millis) -> int:
        """Bounded KV TTL — stateless-compute §7. Default 15 min, hard cap."""
```

`MemorySnapshot` exists, in `memory/snapshot.py`, and is returned only by a metrics call — never by
the Protocol above. That asymmetry is the whole point.

### 5.4 The runner ABI — exactly five methods

```python
# spark/interfaces/runner.py
class ModelRunner(Protocol):
    """The plugin ABI from spark-gpu-os.md §4.4. Exactly five methods.

    Any implementation — vLLM, llama.cpp, CTranslate2, ONNX, or the NullRunner —
    is a valid runner if it passes plugins/conformance.py. The runtime contains
    no model-specific logic; everything it needs is declared in the manifest.
    """

    async def describe(self) -> RunnerDescription:
        """Echo capabilities. Must match the manifest or load is refused."""

    async def load(self, profile: LoadProfile) -> Outcome[LoadResult, LoadError]:
        """Map weights, warm up. MUST report actual_bytes, not the manifest's claim."""

    def execute(self, req: ExecuteRequest, ctx: RequestContext) -> AsyncIterator[Chunk]:
        """Stream results. MUST observe ctx.cancel within one decode step;
        conformance tests this explicitly."""

    async def release(self, session: SessionId) -> ReleaseReceipt:
        """Free KV, zeroize, confirm. The receipt is the audit record."""

    async def stats(self) -> RunnerStats:
        """KV occupancy, batch width, step latency, bandwidth estimate."""
```

### 5.5 Model manager

```python
# spark/interfaces/model_manager.py
class ModelRegistry(Protocol):
    async def discover(self) -> Sequence[DiscoveredPlugin]: ...
    async def manifest(self, digest: ModelDigest) -> Outcome[ModelManifest, ValidationError]: ...
    async def verify_signature(self, digest: ModelDigest) -> Outcome[None, SignatureError]: ...

class AliasTable(Protocol):
    """Clients name aliases; only the manager knows digests."""
    async def resolve(self, alias: ModelAlias) -> Outcome[ModelDigest, UnknownAlias]: ...
    async def flip(self, alias: ModelAlias, to: ModelDigest, *, fence: int) -> Outcome[None, ConflictError]: ...
    async def rollback(self, alias: ModelAlias) -> Outcome[ModelDigest, NoPreviousVersion]: ...

class ResidencyController(Protocol):
    async def state(self, digest: ModelDigest) -> ResidencyState: ...
    async def enable(self, digest: ModelDigest) -> Outcome[RunnerHandle, EnableError]: ...
    async def drain(self, digest: ModelDigest, deadline: Deadline) -> DrainReport: ...
    async def disable(self, digest: ModelDigest) -> None:
        """Process-granular. Object deletion does not return memory (B8)."""

class ResidencyState(StrEnum):
    ABSENT = "absent"; VALIDATING = "validating"; RESERVED = "reserved"
    LOADING = "loading"; WARMING = "warming"; READY = "ready"
    DRAINING = "draining"; QUARANTINED = "quarantined"; FAILED = "failed"
```

### 5.6 Scheduler

```python
# spark/interfaces/scheduler.py
class AdmissionPolicy(Protocol):
    async def evaluate(self, req: ScheduledRequest) -> AdmissionDecision: ...

@dataclass(frozen=True, slots=True)
class AdmissionDecision:
    outcome:            AdmissionOutcome     # ADMIT | QUEUE | REJECT
    reason:             DecisionReason       # machine-readable, always populated
    predicted_start_ms: Millis | None        # F7: the desktop shows this to the user
    queue:              QueueId | None
    inputs:             DecisionInputs       # what was true when we decided — for the log

class FairnessPolicy(Protocol):
    """Per-tenant token bucket over prefill cost. NOT DRF (B10)."""
    def try_charge(self, tenant: TenantId, cost: Cost) -> Outcome[None, Throttled]: ...
    def refund(self, tenant: TenantId, cost: Cost) -> None: ...
    def snapshot(self, tenant: TenantId) -> BucketState: ...

class QueuePolicy(Protocol):
    async def offer(self, req: ScheduledRequest) -> Outcome[QueueTicket, Rejected]: ...
    async def take(self, budget: DispatchBudget) -> Sequence[ScheduledRequest]: ...
    def depth(self, queue: QueueId) -> int: ...

class Router(Protocol):
    async def resolve(self, alias: ModelAlias,
                      needs: RequiredCapabilities) -> Outcome[RunnerHandle, RoutingError]: ...
```

### 5.7 Health and metrics

```python
# spark/interfaces/health.py
class ProbeKind(StrEnum):
    STARTUP = "startup"; LIVENESS = "liveness"; READINESS = "readiness"

class HealthProvider(Protocol):
    @property
    def component_id(self) -> ComponentId: ...
    async def probe(self, kind: ProbeKind) -> Probe: ...

@dataclass(frozen=True, slots=True)
class Probe:
    status: Status                 # OK | DEGRADED | FAILING
    detail: ProbeDetail           # structured. Never free text
    checked_at_ns: int
```

Readiness must be able to express *up but unable to serve* — a runner with zero free KV blocks is
live and not ready ([F6](../architecture/implementation-feasibility-review-2026-07-26.md#f6-what-actually-works-in-the-compute-plane)).

```python
# spark/interfaces/metrics.py
class MetricsSink(Protocol):
    def counter(self, name: MetricName, labels: Labels) -> Counter: ...
    def gauge(self, name: MetricName, labels: Labels) -> Gauge: ...
    def histogram(self, name: MetricName, labels: Labels, buckets: Buckets) -> Histogram: ...
```

Metric families defined in Phase 1, emitted as they become meaningful: `health`, `latency`
(per-phase, matching the [§22 latency budget](../architecture/spark-gpu-os.md#22-latency-engineering)),
`scheduler` (queue depth, wait, admission outcomes by reason), `plugins` (residency, quarantines,
conformance), `memory` (reservations, denials by reason, lease churn), `privacy`
(`disk_writes_outside_tmpfs_total`, which must stay 0), and a `gpu` family declared but unpopulated.

---

## 6. Dependency graph

The rule is one sentence: **only `bootstrap` may import a concrete class.** Everything else depends
on `interfaces`. It is enforced by `import-linter` contracts in CI, not by convention.

```mermaid
flowchart BT
    COMMON["common<br/><i>imports nothing</i>"]
    IFACE["interfaces<br/><i>imports common only</i>"]
    CONFIG["config"]
    OBS["observability"]
    HEALTH["health"]
    PLATFORM["hostguard"]
    MEMORY["memory"]
    MODELS["models"]
    PLUGINS["plugins"]
    SCHED["scheduler"]
    GATEWAY["gateway"]
    BOOT["bootstrap<br/><b>the only module that<br/>knows concrete types</b>"]

    IFACE --> COMMON
    CONFIG --> COMMON
    OBS --> COMMON
    HEALTH --> IFACE
    PLATFORM --> IFACE
    MEMORY --> IFACE
    MODELS --> IFACE
    PLUGINS --> IFACE
    SCHED --> IFACE
    GATEWAY --> IFACE
    MEMORY --> OBS
    MODELS --> OBS
    SCHED --> OBS
    GATEWAY --> OBS
    BOOT --> CONFIG
    BOOT --> MEMORY
    BOOT --> MODELS
    BOOT --> PLUGINS
    BOOT --> SCHED
    BOOT --> GATEWAY
    BOOT --> HEALTH
    BOOT --> PLATFORM

    style BOOT fill:#2d3748,color:#fff
    style IFACE fill:#2b6cb0,color:#fff
    style COMMON fill:#276749,color:#fff
```

Forbidden edges, each with a CI contract:

| Forbidden | Why |
|---|---|
| `scheduler → memory`, `scheduler → models`, `scheduler → plugins` | The scheduler must be replaceable and testable without a memory or model implementation |
| `gateway → scheduler` (concrete) | The gateway receives an `AdmissionPolicy`; it must not construct one |
| anything `→ bootstrap` | Bootstrap is a sink. An import of it is a cycle |
| `interfaces → *` except `common` | Protects the seam that makes the plugin system real |
| `* → hostguard` except `bootstrap`, `health` | Host access stays auditable in one place. `hostguard` therefore sits *below* `health` in the layers contract rather than beside it, because layer siblings are mutually forbidden |
| `* → config` except `bootstrap`, `__main__` | Modules receive their settings slice, never the root |

### 6.1 Dependency injection without a framework

Constructor injection, one composition root, no container library, no decorators, no service locator.
At this size a DI framework adds indirection and a startup-order failure mode while solving a problem
we do not have. `bootstrap/container.py` is an explicit, readable, ~150-line function that builds the
graph in dependency order and returns a `SparkRuntime` holding the component list. Its readability
*is* the architecture documentation that cannot drift.

---

## 7. Class diagram

```mermaid
classDiagram
    direction LR

    class Component {
        <<interface>>
        +component_id: ComponentId
        +start() async
        +stop(deadline) async
    }

    class MemoryBudgetManager {
        <<interface>>
        +try_reserve(req) Outcome
        +commit(lease, actual) Outcome
        +release(lease, zeroize) async
        +renew(lease) Outcome
    }
    class InMemoryBudgetManager {
        -total: Bytes
        -reserve: Bytes
        -leases: dict
        -fence_seq: int
    }
    class CudaBudgetManager {
        <<Phase 2>>
    }

    class KVCostModel {
        <<interface>>
        +sequence_bytes(manifest, n) Bytes
    }
    class TwoTermKVCostModel {
        +sequence_bytes() Bytes
    }

    class ModelRunner {
        <<interface>>
        +describe() RunnerDescription
        +load(profile) Outcome
        +execute(req, ctx) AsyncIterator
        +release(session) ReleaseReceipt
        +stats() RunnerStats
    }
    class NullRunner
    class InProcessRunnerAdapter {
        <<Phase 2>>
    }
    class RemoteRunnerAdapter {
        <<Phase 4>>
    }

    class ModelManager {
        -registry: ModelRegistry
        -aliases: AliasTable
        -residency: ResidencyController
        -memory: MemoryBudgetManager
        +enable(digest) Outcome
        +swap(alias, digest) Outcome
    }

    class AdmissionController {
        -fairness: FairnessPolicy
        -memory: MemoryBudgetManager
        -queues: QueuePolicy
        -decisions: DecisionLog
        +evaluate(req) AdmissionDecision
    }
    class TokenBucketFairness
    class SchedulerLoop {
        -admission: AdmissionPolicy
        -queues: QueuePolicy
        -router: Router
        -clock: Clock
        +tick() async
    }

    class HealthAggregator {
        -providers: list
        +rollup(kind) SystemHealth
    }
    class ZeroPersistenceAuditor

    class SparkRuntime {
        -components: list
        +start() async
        +stop(deadline) async
    }

    Component <|.. InMemoryBudgetManager
    Component <|.. ModelManager
    Component <|.. SchedulerLoop
    Component <|.. ZeroPersistenceAuditor
    MemoryBudgetManager <|.. InMemoryBudgetManager
    MemoryBudgetManager <|.. CudaBudgetManager
    KVCostModel <|.. TwoTermKVCostModel
    ModelRunner <|.. NullRunner
    ModelRunner <|.. InProcessRunnerAdapter
    ModelRunner <|.. RemoteRunnerAdapter

    AdmissionController --> MemoryBudgetManager
    AdmissionController --> TokenBucketFairness
    SchedulerLoop --> AdmissionController
    ModelManager --> MemoryBudgetManager
    ModelManager --> ModelRunner
    ModelManager --> TwoTermKVCostModel
    HealthAggregator --> ZeroPersistenceAuditor
    SparkRuntime --> SchedulerLoop
    SparkRuntime --> ModelManager
    SparkRuntime --> HealthAggregator
```

Note what the diagram makes visible: `AdmissionController` depends on the memory **Protocol**, so
swapping `InMemoryBudgetManager` for `CudaBudgetManager` in Phase 2 touches exactly one line of
`bootstrap/container.py`.

---

## 8. Sequence diagrams

### 8.1 Startup — fail closed

```mermaid
sequenceDiagram
    autonumber
    participant M as __main__
    participant C as bootstrap.container
    participant CFG as config.loader
    participant PL as hostguard.assertions
    participant AUD as ZeroPersistenceAuditor
    participant MEM as InMemoryBudgetManager
    participant MM as ModelManager
    participant SCH as SchedulerLoop
    participant GW as Gateway (uvicorn)

    M->>CFG: load(profile from SPARK_ENV)
    CFG-->>M: Settings (validated) or exit 78
    M->>C: build(settings)
    C->>PL: assert_host_invariants()
    Note over PL: swap off · hibernation masked · coredumps off<br/>rootfs read-only · scratch is tmpfs (B9)
    alt any invariant violated
        PL-->>C: HostInvariantError
        C-->>M: abort — exit non-zero, no listener opened
    end
    C->>AUD: construct(paths, settings.privacy)
    C->>MEM: construct(total, reserve)
    C->>MM: construct(registry, aliases, residency, MEM)
    C->>SCH: construct(admission, queues, router, clock)
    C-->>M: SparkRuntime
    M->>SCH: start()
    M->>MM: start()  ->  discover plugins (0 in Phase 1)
    M->>GW: serve on 8900
    Note over GW: /health/live = OK<br/>/health/ready = NOT READY (no model plugins)
```

Readiness is false at the end of a *successful* Phase 1 boot, and that is correct: the process is
healthy and cannot serve inference. Conflating the two is the [F6](../architecture/implementation-feasibility-review-2026-07-26.md#f6-what-actually-works-in-the-compute-plane)
defect.

### 8.2 A request traversing the Phase 1 skeleton

```mermaid
sequenceDiagram
    autonumber
    participant D as Desktop
    participant MW as Middleware
    participant R as routes.generate
    participant ADM as AdmissionController
    participant FAIR as TokenBucketFairness
    participant MEM as MemoryBudgetManager
    participant Q as QueuePolicy
    participant LOOP as SchedulerLoop
    participant RT as Router
    participant RUN as NullRunner
    participant DEC as DecisionLog

    D->>MW: POST /v1/generate  (mTLS or token)
    MW->>MW: mint RequestId (ULID), bind log context
    MW->>MW: identity -> TenantId (fail closed)
    MW->>MW: enforce body size, concurrency window, deadline
    MW->>R: RequestContext + DTO
    R->>ADM: evaluate(ScheduledRequest)
    ADM->>FAIR: try_charge(tenant, estimated prefill cost)
    FAIR-->>ADM: ok
    ADM->>MEM: try_reserve(kv estimate from KVCostModel)
    MEM-->>ADM: Reservation(lease, fence)
    ADM->>Q: offer(req)
    Q-->>ADM: QueueTicket
    ADM->>DEC: record(inputs, outcome, reason, predicted_start_ms)
    ADM-->>R: AdmissionDecision(QUEUE, predicted_start_ms=0)
    LOOP->>Q: take(DispatchBudget)
    Q-->>LOOP: [req]
    LOOP->>RT: resolve(alias, capabilities)
    RT-->>LOOP: RunnerHandle(NullRunner)
    LOOP->>RUN: execute(req, ctx)
    RUN-->>LOOP: stream: Chunk("phase-1-stub")
    LOOP->>RUN: release(session)
    LOOP->>MEM: release(lease, zeroize=True)
    LOOP-->>R: completion
    R-->>D: 200 + stubbed body + X-Request-Id
```

Every arrow in that diagram is Phase 1 work. The only thing that changes in Phase 2 is which object
`RT` returns and which class `MEM` is.

### 8.3 Cancellation and deadline

```mermaid
sequenceDiagram
    autonumber
    participant D as Desktop
    participant MW as Middleware
    participant LOOP as SchedulerLoop
    participant RUN as Runner
    participant MEM as MemoryBudgetManager

    D->>MW: disconnect / explicit cancel
    MW->>MW: cancel_token.cancel(reason=CLIENT_GONE)
    MW->>LOOP: propagate (linked token)
    alt still queued
        LOOP->>LOOP: drop from queue
        LOOP->>MEM: release(lease) — refund fairness charge
    else executing
        LOOP->>RUN: token observed
        RUN-->>LOOP: stops within one decode step (conformance-tested)
        LOOP->>RUN: release(session)
        LOOP->>MEM: release(lease, zeroize=True)
    end
    Note over MEM: A lease is never orphaned by cancellation.<br/>The TTL sweeper is the backstop, not the mechanism.
```

---

## 9. Configuration layout

Strongly typed root, layered resolution, validated once at startup, never re-read.

**Precedence** (lowest to highest): `config/base.toml` → `config/{environment}.toml` →
`SPARK_*` environment variables → explicit CLI flags. Secrets arrive **only** by environment
variable or a file path read at boot; they are never in a TOML file and never logged.

```python
# spark/config/settings.py  (shape, abbreviated)
class Environment(StrEnum):
    DEVELOPMENT = "development"; TESTING = "testing"; PRODUCTION = "production"

class ServerSettings(BaseModel):
    host: IPvAnyAddress = "127.0.0.1"
    gateway_port: Port = 8900        # control-plane range 8900-8999
    admin_port:   Port = 8901        # loopback only, never exposed
    metrics_port: Port = 8902        # loopback only, scraped
    request_timeout_ms: PositiveInt = 30_000
    max_body_bytes: PositiveInt = 32 * 1024 * 1024
    max_inflight_requests: PositiveInt = 256

class MemorySettings(BaseModel):
    total_device_bytes: PositiveInt          # no default: must be declared
    reserve_bytes:      PositiveInt          # never allocated. The safety margin
    kv_pool_bytes:      PositiveInt
    lease_ttl_ms:       PositiveInt = 60_000
    kv_session_ttl_ms:  PositiveInt = 900_000   # 15 min, stateless-compute §7
    @model_validator(mode="after")
    def _fits(self): ...   # reserve + kv_pool <= total, else refuse to start

class SchedulerSettings(BaseModel):
    tick_interval_ms: PositiveInt = 10
    queue_depth: dict[WorkloadClass, PositiveInt]
    fairness: FairnessSettings          # bucket rate, burst, per-tenant
    admission_timeout_ms: PositiveInt = 200

class PrivacySettings(BaseModel):
    require_readonly_rootfs: bool = True
    require_swap_disabled:   bool = True     # B9
    require_hibernation_masked: bool = True  # B9
    require_coredumps_disabled: bool = True  # B9
    allowed_writable_paths: tuple[Path, ...] = (Path("/tmp"),)
    log_retention_hours: PositiveInt = 6     # server logs are metadata, not permanent

class Settings(BaseSettings):
    environment: Environment
    server: ServerSettings
    memory: MemorySettings
    scheduler: SchedulerSettings
    models: ModelSettings
    privacy: PrivacySettings
    observability: ObservabilitySettings
    model_config = SettingsConfigDict(env_prefix="SPARK_", env_nested_delimiter="__",
                                      extra="forbid", frozen=True)
```

**Per-environment invariants** live in `profiles.py` and are asserted, not merely defaulted:

| Setting | development | testing | production |
|---|---|---|---|
| Identity enforcement | token, dev cert allowed | in-memory fake | **mTLS required** |
| `require_swap_disabled` | false (laptops swap) | false | **true, fail closed** |
| Log level / format | DEBUG, console | WARN, captured | INFO, JSON |
| Metrics sink | Null | Null | Prometheus |
| Admin API | loopback | disabled | loopback + explicit auth |
| Model registry | local fixtures | fixtures | signed artifacts only |

Production refusing to start when a privacy control is off is the mechanism that makes
[B9](../architecture/implementation-feasibility-review-2026-07-26.md#b9-hibernation-writes-every-users-kv-cache-to-disk)
real rather than documented. `extra="forbid"` means a typo in an env var is a boot failure, not a
silently-ignored setting.

---

## 10. Docker layout

```text
projects/spark/
├── Dockerfile                  multi-stage: builder -> runtime
├── docker-compose.yml          production shape. read-only, tmpfs, no named volumes
├── docker-compose.dev.yml      overlay: source mount, debug, relaxed privacy asserts
└── .dockerignore
```

**Dockerfile**, two stages and non-negotiables:

| Element | Why |
|---|---|
| `builder` stage installs deps into a venv | Keeps compilers out of the runtime image |
| `runtime` stage: slim base, venv copied | Small, and nothing at runtime can install |
| `USER spark` (non-root, fixed uid) | Least privilege; also makes read-only rootfs realistic |
| No CUDA base image in Phase 1 | Phase 1 has no GPU code, so the image builds on **any** arch and CI runs anywhere. Isolates arm64 risk to Phase 2 |
| `HEALTHCHECK` → `/health/live` | Liveness, not readiness — a not-ready container is not a broken one |
| No `VOLUME` directive | Volumes are how state creeps back in |

**docker-compose.yml** encodes the zero-persistence controls as configuration, so CI can assert
them:

```yaml
services:
  spark-api:
    read_only: true                      # stateless-compute §7
    tmpfs:
      - /tmp:size=2g,noexec,nosuid,nodev # the ONLY writable path
    volumes:
      - ./config:/etc/spark:ro           # config, read-only
      - ${SPARK_MODEL_ROOT}:/models:ro   # future model registry, read-only
    ports:
      - "127.0.0.1:8900:8900"            # gateway. Loopback until mTLS lands
    environment:
      SPARK_ENV: production
    security_opt: [ "no-new-privileges:true" ]
    cap_drop: [ ALL ]
    ulimits:
      core: 0                            # B9: no core dumps of the KV pool
```

A CI assertion parses this file and fails the build if any service declares a **named volume**, is
missing `read_only: true`, or writes outside `tmpfs`. That is the
[stateless-compute §7](../architecture/spark-stateless-compute.md#7-the-zero-persistence-enforcement-mechanism)
"CI assertion over compose" control, implemented in Phase 1 while the file is still small.

**Environment structure.** `.env` holds only non-secret pointers (`SPARK_ENV`, `SPARK_MODEL_ROOT`).
Secrets are injected by the deployment, never committed, never in an image layer.

**Volume layout, stated as a rule:** exactly two mounts, both read-only — config and the model
registry. There is no writable volume in any Spark service, in any phase. If a future service needs
one, that is a design change requiring review, not a compose edit.

---

## 11. Future extension points

Each is a seam that exists in Phase 1 and is filled later without touching call sites.

| Extension point | Phase 1 provides | Later fills it with |
|---|---|---|
| `MemoryBudgetManager` | `InMemoryBudgetManager` | `CudaBudgetManager` in the engine process (P2) |
| `KVBudget` | interface + cost model | paged block allocator over vLLM (P2) |
| `ModelRunner` | `NullRunner` + conformance suite | vLLM in-process runner (P2), then llama.cpp, embed, rerank, vision, ASR (P4+) |
| `PluginSource` | filesystem registry | OCI artifact pull + cosign verification ([Q3](#q3-is-oci-in-scope-for-phase-1)) |
| `AdmissionPolicy` | threshold policy | bandwidth-ledger-aware policy (P3) |
| `FairnessPolicy` | token bucket | weighted buckets, per-workload classes |
| `QueuePolicy` | bounded FIFO per class | deadline-aware / preemptive (P3) |
| `Router` | alias + capability match | load-aware routing across runners (P4) |
| `MetricsSink` | Null + Prometheus | unchanged; new metric families only |
| Gateway protocol | HTTP/JSON | SSE streaming (P2), MCP broker plane (P9) — additive routes, same core |
| `HealthProvider` | registry | GPU, KV occupancy, bandwidth probes (P2–P3) |
| Identity | token / mTLS interface | device-certificate identity per desktop-runtime §19 |

The test of a good seam is that filling it changes one line in `bootstrap/container.py`. Every row
above satisfies that.

---

## 12. Risks

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| 1 | **Phase 1 interfaces mis-predict vLLM's real shape**, forcing rework in Phase 2 | Medium — some signature churn | The [P0 spike](../architecture/spark-p0-spike.md) runs **in parallel** with Phase 1 and reports before Phase 2 starts. Deliberately, Phase 1 depends on no vLLM API |
| 2 | **Over-abstraction.** Eleven Protocols where four classes would do | High for maintainability. This is the most likely way Phase 1 goes wrong | Rule, enforced at review: no Protocol exists without **two planned implementations**, at least one of which is real (a test fake alone does not count). Every interface in §5 satisfies this today |
| 3 | **GIL contention** between the ASGI loop and engine-side Python work | High for tail latency, but not Phase 1 | Already accounted for by the process split in [§2.4](#24-process-topology). Measure in P2 |
| 4 | **Async GRM across a process boundary adds admission latency** | Medium — admission has a 200 ms budget | Local socket, small payloads, one round trip. Measure in P2; if it exceeds budget, batch the reservation with the dispatch call |
| 5 | **The skeleton stays a skeleton** — plausible structure, never load-bearing | High. This is how foundations rot | The exit gate ([§1.1](#11-what-phase-1-is)) requires an end-to-end traversal, not module presence |
| 6 | **Python typing cannot express "no content in this type"** | Medium privacy risk | An architecture test walks `RequestContext` fields and fails CI on any free-text field |
| 7 | **Config sprawl** — settings added ad hoc until nobody knows the surface | Medium | `extra="forbid"`, one typed root, and a test that every setting is referenced by exactly one module |
| 8 | **Two runner transports diverge** — in-process and remote behave differently | Medium | One shared conformance suite runs against **both** adapters. A behaviour that is not conformance-tested is not part of the ABI |
| 9 | Fairness key chosen wrong ([Q2](#q2-is-the-fairness-and-isolation-key-the-tenant-the-user-or-the-device)) | Medium — rework of the bucket and every metric label | Resolve before coding. It is a `NewType`, so the compiler helps once chosen |
| 10 | **Phase 1 has no GPU, so nothing proves the memory design** | Accepted, by design | The KV cost model is validated against the documented measurement anchor (3.3 GB @ 131 072 tokens × 4 sequences), which is a real test with a real oracle |

---

## 13. Assumptions

Stated so they can be contradicted now rather than discovered later.

1. **Phase 1 targets no GPU and no arm64.** It builds and tests on x86 CI and on a developer Mac.
2. **One Spark, one gateway, one scheduler loop, one authority for admission.** Not clustered, not
   replicated, no service discovery.
3. **20–30 active concurrent users** is the sizing target, per the feasibility review. Queue depths,
   bucket sizes and inflight caps are set for that and are configuration, not constants.
4. **Desktops are the only clients.** No browser, no public internet exposure, no anonymous access.
5. **The desktop owns all permanent state.** Spark holds nothing across a request beyond an
   ephemeral, TTL-bounded KV handle.
6. **Every model is described by a manifest.** The runtime never inspects weights and contains no
   model-specific branch. "Gemma" appears nowhere in `src/`, and a test asserts that.
7. **The engine's internal batch scheduler is not ours.** vLLM owns continuous batching; we own
   admission and ordering above it.
8. **Prometheus pull is the metrics transport**, scraped on loopback. Server logs are metadata and
   have a short retention (default 6 h).
9. **Signature verification is required in production**, and a local fixture registry is acceptable
   in development and testing.
10. **Phase 1 delivers no user-visible feature.** Its value is that Phases 2–11 are cheap.

---

## 14. Questions that must be resolved before coding

The first four changed interface signatures and therefore blocked the start of work. **All four are
now resolved** ([§14.0](#140-resolved-decisions)). The rest can be answered during Phase 1, but each
before the module that depends on it.

### 14.0 Resolved decisions

Decided **2026-07-26**. These are binding; changing one is a design change requiring review.

| # | Decision | Consequence for the code |
|---|---|---|
| **Q1** | **The GRM lives with the allocator** in the engine process. Admission calls it as an authority over a local socket and never models memory itself | Every method on `MemoryBudgetManager`, `KVBudget` and `ModelRunner` is `async`, exactly as written in [§5](#5-interfaces). In Phase 1 the same interface is satisfied in-process by `InMemoryBudgetManager`; Phase 2 swaps the implementation, not the call sites |
| **Q2** | **`TenantId` is the desktop's device identity.** A separate `principal` field is added only if per-user accounting inside a shared desktop is ever required | `TenantId` is minted by `gateway.middleware.identity` from the client credential. It is the key for the fairness bucket, every metric label, and KV-handle scoping. No email or user name enters the runtime, which reinforces the content-free invariant in [§5.1](#51-common-the-request-context) |
| **Q3** | **Filesystem plugin registry in Phase 1**, with strict manifest validation and minisign signature verification. OCI pull becomes a second `PluginSource` implementation in Phase 5 | `models/registry.py` reads a read-only mounted directory. The manifest schema and the five-method ABI are identical under both sources, so Phase 5 adds a class and changes one line of `bootstrap/container.py` |
| **Q4** | **Identity interface with a bearer-token development implementation and a production stub that fails closed.** Real mTLS lands as Phase 1b, before any desktop connects | `IdentityProvider` is a Protocol. The production implementation raises `StartupError` until mTLS exists, so a production deployment **cannot** start unauthenticated — the failure is at boot, not at the first request |

Two properties of this set are worth noting. First, none of the four required a signature change,
which is weak evidence that the interface boundaries were drawn in the right places. Second, all four
resolutions are *deferrals of implementation behind an interface that already exists* — which is the
property Phase 1 exists to create.

### Q1 — Which process owns the GRM?

!!! success "Resolved 2026-07-26 — GRM lives with the allocator; memory methods stay `async`"

[B1](../architecture/implementation-feasibility-review-2026-07-26.md#b1-the-gpu-resource-manager-cannot-own-memory-it-does-not-allocate)
says the memory manager must be in-process with the allocator. vLLM V1 runs its engine core in a
separate process by default to escape the GIL. **My recommendation:** the GRM lives with the
allocator (engine process), and admission calls it as an authority — which is why every memory method
in [§5.3](#53-memory-the-interface-shape-is-the-enforcement) is `async`. **Accepted as recommended** —
the signatures stand.

### Q2 — Is the fairness and isolation key the tenant, the user, or the device?

!!! success "Resolved 2026-07-26 — `TenantId` is the device identity"

The GPU-OS documents say "tenant". The desktop model is one desktop per user, so the natural key is a
device or user identity. This determines `TenantId`'s meaning, every fairness bucket, and every
metric label. **Recommendation:** `TenantId` = the desktop's device identity, with a separate
`principal` field if per-user accounting inside a shared desktop is ever needed. **Accepted as
recommended.**

### Q3 — Is OCI in scope for Phase 1?

!!! success "Resolved 2026-07-26 — filesystem registry now, OCI as a second `PluginSource` in Phase 5"

[§4.4](../architecture/spark-gpu-os.md#44-the-model-plugin-abi) specifies model plugins as OCI
artifacts with cosign signatures. An OCI client plus signature verification is real work with real
dependencies, and the feasibility review already asked whether the
[OCI plugin runtime can wait](../architecture/implementation-feasibility-review-2026-07-26.md#f6-what-actually-works-in-the-compute-plane).
**Recommendation:** Phase 1 implements `PluginSource` with a **filesystem** registry plus manifest
validation and minisign verification; OCI pull becomes a second `PluginSource` in Phase 5. The
manifest schema and ABI are unchanged either way. **Accepted as recommended.**

### Q4 — mTLS in Phase 1, or an interface with a dev bypass?

!!! success "Resolved 2026-07-26 — interface plus dev token; the production implementation fails closed until mTLS ships"

Build-sequence P1 includes mTLS. Certificate issuance, distribution, rotation and revocation across
a desktop fleet is a project in itself. **Recommendation:** Phase 1 defines the identity middleware
interface and ships a bearer-token implementation for development plus a **failing stub** for
production, so production genuinely cannot start without the real thing. mTLS lands as Phase 1b
before any desktop connects. **Accepted as recommended.**

### Q5 — Repository location and boundary

New top-level `projects/spark/` inside the SHINRAI monorepo, or a separate repository? A separate
repo enforces the ownership boundary but complicates shared schema evolution.
**Recommendation:** `projects/spark/` in the monorepo, with an import-linter contract forbidding any
import of `projects/shinrai/**` — the boundary enforced by tooling rather than by distance.

**Settled 2026-07-26 by step 1**, as recommended: the tree lives at `projects/spark/` and the
contract *"Spark does not depend on the legacy SHINRAI plane"* forbids `shinrai_gbrain`,
`shinrai_ingest`, `shinrai_asr`, and `factory_kernel`. Reaching into a sidecar would import its
persistence assumptions along with its code, which is the one thing a stateless plane cannot inherit.

### Q6 — Cancellation semantics for non-interruptible work

"Within one decode step" is well-defined for an LLM. OCR and embedding are batch operations that
cannot stop mid-kernel. **Recommendation:** the conformance suite requires cancellation to be
observed within a manifest-declared `max_cancel_latency_ms`, defaulting to one decode step for
generative runners and to the batch duration for others — making the bound explicit and testable per
plugin rather than universal and false.

### Q7 — What does `Cost` measure, exactly?

[B10](../architecture/implementation-feasibility-review-2026-07-26.md#b10-fairness-is-specified-over-two-of-the-four-scarce-resources)
says to meter prefill. Prefill cost is quadratic in context length
([§21.1](../architecture/spark-gpu-os.md#211-correction-prefill-is-quadratic-and-i-under-costed-it)),
so charging linearly in tokens under-charges long contexts — the exact case the bucket exists to
control. **Recommendation:** charge the manifest-derived FLOP estimate, not token count. It is
arithmetic over declared values and needs no GPU.

### Q8 — Does the admin API exist in Phase 1?

Model enable/disable/alias-flip is meaningless with zero models, but the routes shape the model
manager. **Recommendation:** implement the routes against the real `ModelManager`, returning honest
errors for an empty registry. It makes Phase 5 hot-swap a fill-in rather than a new surface.

### Q9 — Streaming in Phase 1?

`Execute` returns an `AsyncIterator`, so the runner side streams. Does the HTTP surface stream too?
**Recommendation:** yes — SSE on `/v1/generate` from day one. Adding streaming later means revisiting
middleware, error mapping and cancellation, which is more work than doing it now with a `NullRunner`
that yields three chunks.

### Q10 — Server log retention

Server-side logs are content-free but are still metadata about user activity (timing, sizes, counts).
The feasibility review asks for an explicit policy.
**Recommendation:** 6 hours by default, configurable, and included in the "Spark forgets everything"
claim rather than exempted from it.

---

## 15. Step-by-step implementation order

Strictly dependency-ordered. Every step ends with something that type-checks and has tests; no step
depends on a later one.

| Step | Deliverable | Done when |
|---|---|---|
| **0** | Answer Q1–Q4 | ✅ **Done 2026-07-26** — recorded in [§14.0](#140-resolved-decisions). No signature changed |
| **1** | Repo skeleton: `pyproject.toml`, ruff + mypy strict + import-linter config, CI workflow, empty package tree | ✅ **Done 2026-07-26** at `projects/spark/`. Six layering contracts kept; ruff, ruff-format and mypy strict clean over 25 files; 3 architecture tests green. CI runs the gate on Linux **and** Windows. **The architecture contracts exist before the code they constrain** |
| **2** | `common/` — ids, units, errors, clock, cancellation, `RequestContext` | Unit tests; `test_no_content.py` passes |
| **3** | `interfaces/` — every Protocol in [§5](#5-interfaces) | Import-linter proves it imports only `common`. No implementations exist yet, by design |
| **4** | `config/` — typed settings, three profiles, layered loader | Bad env var fails boot with a precise message; per-profile invariants asserted |
| **5** | `observability/` — logging + redaction, metrics interface + Null + Prometheus, `DecisionLog`, correlation | A log record carries `request_id` and drops a content field |
| **6** | `health/` — probes, registry, aggregator | Rollup returns DEGRADED when one provider fails; three probe kinds distinguished |
| **7** | `hostguard/` — host assertions, `ZeroPersistenceAuditor` | Production profile refuses to start with swap on ([B9](../architecture/implementation-feasibility-review-2026-07-26.md#b9-hibernation-writes-every-users-kv-cache-to-disk)) |
| **8** | `memory/kv_cost.py` | **Reproduces the documented anchor**: 3.3 GB at 131 072 tokens × 4 sequences. A real test with a real oracle |
| **9** | `memory/` — `InMemoryBudgetManager`, leases, fences, TTL sweeper, snapshot | Concurrent reservations never exceed budget; stale fence rejected; expired lease reclaimed |
| **10** | `models/manifest.py` — the `shinrai.model/v1` schema | Valid fixture parses; unknown field, missing KV term, and arch mismatch all fail closed |
| **11** | `models/` — registry, aliases, residency, reconcile, manager | Alias flip is atomic and reversible; a plugin over-declaring by 6 % is quarantined |
| **12** | `plugins/` — `ModelRunner` Protocol wiring, `NullRunner`, conformance suite, capability matching | `NullRunner` passes conformance, including cancellation within its declared bound |
| **13** | `scheduler/` — request model, queues, token bucket, admission, prediction, router, loop | Deterministic under a fake clock; every decision produces a log record; throttled tenant is refunded on cancel |
| **14** | `gateway/` — middleware chain, DTOs, error mapping, routes, health and metrics endpoints | Error taxonomy maps exhaustively to HTTP; no other module raises `HTTPException` |
| **15** | `bootstrap/` + `__main__` | Graph builds in dependency order; ordered, deadline-bounded shutdown |
| **16** | Docker + compose + the compose CI assertion | Image builds non-root and read-only; assertion rejects a named volume |
| **17** | **Exit-gate integration test** | The [§8.2](#82-a-request-traversing-the-phase-1-skeleton) traversal passes end to end |

Steps 1 and 3 before any implementation is deliberate: the architecture contracts and the interfaces
land **before** the code they govern, so the first violation is caught by CI on the first commit that
could have introduced it rather than in review three months later.

### 15.1 Testing strategy

No tests are executed in this milestone; this is the strategy for how each module will be tested.

| Layer | Scope | Approach | Non-negotiables |
|---|---|---|---|
| **Unit** | One module, mirrored `tests/unit/` layout | Real objects, fakes for Protocol dependencies. Fake clock everywhere time matters | No network. No sleeping. No GPU. Under 10 ms per test |
| **Contract** | Every implementation of every Protocol | One parametrised suite per Protocol, run against all implementations | A new implementation is not done until it passes. This is what keeps in-process and remote runners honest |
| **Plugin conformance** | The runner ABI | `plugins/conformance.py` shipped as a pytest fixture, usable by third parties | Must cover: manifest/`describe` agreement, `load` reporting actual bytes, cancellation within the declared bound, `release` idempotency, `stats` monotonicity |
| **Scheduler** | Ordering, fairness, admission | Fake clock + scripted arrivals; assert on the **decision log**, not on internals | Determinism: identical input, identical decisions. Includes a starvation test and an oscillation test |
| **Memory** | Budget authority | Property-based (`hypothesis`): random reserve/release sequences never exceed the budget and never leak a lease | Plus the KV cost model against the documented anchor |
| **API** | Gateway | ASGI transport, no live server. Full object graph with `NullRunner` | Error mapping is exhaustive over the taxonomy; every response carries `X-Request-Id` |
| **Integration** | The real graph, end to end | `NullRunner`, in-memory budget, fixture registry | The [§1.1](#11-what-phase-1-is) exit gate lives here |
| **Architecture** | Structural rules | See below | Failures block merge |

#### 15.2 Architecture tests — the unusual ones

These encode design decisions as executable checks. They are the reason this design can survive
twelve months of team churn.

| Test | Asserts |
|---|---|
| `test_layering.py` | Every import-linter contract from [§6](#6-dependency-graph). `interfaces` imports only `common`; only `bootstrap` imports concretes. Also that Phase 1 imports **no** GPU, model or inference package — `torch`, `vllm`, `transformers`, `llama_cpp`, `pynvml`, `cupy`, `numpy` — so the milestone cannot silently become Phase 2 |
| `test_package_layout.py` | The top-level package set equals the approved twelve. import-linter constrains the edges between layers but says nothing about a layer being deleted or a thirteenth appearing; this closes that gap, so the design must change before the tree does |
| `test_no_content.py` | No field of `RequestContext` or any log record type can hold free text |
| `test_no_model_specific_logic.py` | The strings `gemma`, `qwen`, `llama` appear nowhere in `src/` outside test fixtures |
| `test_no_free_bytes.py` | `MemoryBudgetManager` exposes no method returning free capacity ([§5.3](#53-memory-the-interface-shape-is-the-enforcement)) |
| `test_single_scheduler.py` | Exactly one class implements the dispatch loop ([F9](../architecture/implementation-feasibility-review-2026-07-26.md#f9-there-are-five-schedulers-and-no-final-authority)) |
| `test_bounded_shutdown.py` | Every `Component.stop` accepts a deadline and returns within it |
| `test_compose_stateless.py` | No named volumes, `read_only: true` everywhere, scratch is tmpfs |
| `test_settings_referenced.py` | Every setting is read by exactly one module — no dead or duplicated config |

---

## 16. What this milestone deliberately does not do

Recorded so that scope creep is visible: no inference, no CUDA, no model loading, no OCR, no
embeddings, no reranking, no vision, no speech, no desktop code, no Hermes, no MCP, no agent runtime,
no retrieval, no continuous batching, no chunked prefill, no CUDA graphs, no OCI registry, no mTLS
certificate authority, no arm64 build.

Each of these has a named seam in [§11](#11-future-extension-points). None of them can be added by
editing a call site; each is filled by constructing a different object in
`bootstrap/container.py`. That property is the entire deliverable of Phase 1.
