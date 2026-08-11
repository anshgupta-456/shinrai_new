# Spark GPU Runtime — Warm/Cold/KV/Admission/Batching Verification

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Date:** 2026-08-08  
> **Scope:** AUDIT ONLY — no code changes, no redesign, no WR/SIL/Scheduler/Spark modifications  
> **Topology:** Laptop → SSH tunnel → H200 (`192.168.2.69`)  
> **Product WS / public deploy / Plugin Runtime / Marketplace:** out of scope (unused)

---

## 1. Executive summary

On the **current H200 Spark B1 plane**, Spark is a **real control plane** that:

- admits generate/embed/rerank work through `AdmissionController`,
- owns **PINNED / WARM / COLD** residency policy + a residency state machine,
- prices and **ledger-reserves** a KV/weights/activation budget,
- spawns **one `llama-server` process per enabled model** under `gpurun`,
- serves `/v1/generate` (SSE) on **:8900**.

What is **automatic today when an inference request arrives** (models already enabled at bring-up):

1. Alias → ready-runner routing  
2. Request admission (engine state → KV price → fairness → memory reserve → queue)  
3. Scheduler dispatch into the resident llama.cpp engine  
4. Inference + **engine-owned KV** inside that process  

What is **not automatic on request**:

- Loading a model that is **not already resident** (no request-path auto-load)  
- GPU-OS watermark ladder (75/85/93/97), page-level KV preemption, paged KV, multi-replica warm pools  

**Classification headline:** Spark B1 is **sufficient for continued laptop↔H200 local development** with genius/embed/rerank already enabled. The aspirational “GPU OS” in `docs/architecture/spark-gpu-os.md` is largely **designed, not implemented**.

---

## 2. Actual laptop → H200 topology

```
Laptop (this checkout)
  Core BE        :3001
  Frontend       :3137
  Hermes         :8801
  GBrain         :8210
  Factory CAD    :8420–8422
  Qwen warm agent:8098   (Factory VLM sidecar path — NOT Spark)
  SSH LocalForward → H200 loopback

H200
  Spark gateway     :8900   = `gpurun … python -m spark`
  Genius OpenAI     :8910   = `ops/h200-genius-openai-proxy.py`  (sibling; NOT Spark ABI)
  SIL               :8700   = `projects/shinrai/intelligence/sil`
  llama-server      :8080+  = Spark-engine children (loopback; observed :8080 LISTEN via tunnel)
  Unlimited-OCR     :9010   (sidecar; outside Spark ABI)
  Paddle / ingest / ASR as configured
```

**Bring-up authority (H200):**

| Script | Role |
|---|---|
| `ops/shinrai-h200-up.sh` | One-command wrapper |
| `ops/h200-server-bringup.sh` | OCR/Paddle/ingest/ASR + Spark B1 + genius proxy |
| `ops/h200-spark-b1-bringup.sh` | Starts Spark, then **admin enable+flip** embed → rerank → genius |

**Product WS / `shinrai.shristyverse.com` / `shristyverse-win`:** not used in this audit.

---

## 3. Actual inference request path

### 3.1 Paths that exist today

There are **three** parallel inference seams (not one funnel):

| Path | Flow | Port / ABI |
|---|---|---|
| **A. Spark-native** | Core `sparkClient` → Spark gateway | `:8900` `/v1/generate\|embed\|rerank` |
| **B. SIL-orchestrated** | Core `silClient` → SIL → `SparkClient` → Spark | `:8700` → `:8900` |
| **C. Genius OpenAI** | Core `llm.ts` / Hermes → genius proxy → loopback llama-server | `:8910` `/v1/chat/completions` |

Default agent chat uses **Hermes → :8910**, not Spark `/v1/generate`, unless `SIL_ORCHESTRATOR=1`.

### 3.2 Spark-native generate (traced)

```
HTTP POST :8900/v1/generate
  → spark.gateway.routes.generate.generate
  → AdmissionController.evaluate          # scheduler/admission.py
       1 cancel
       2 engine state (LOST/ABSENT/DRAINING → NO_ROUTE)
       3 KV price via KVCostModel + model kv_spec
       4 fairness TokenBucket
       5 MemoryBudgetManager.reserve
       6 BoundedQueue enqueue
  → SchedulerLoop dispatch
  → CapabilityRouter.resolve(alias)       # must already have READY runner
  → Remote/OpenAICompat runner → spark_engine IPC → llama-server
  → GPU (under gpurun allocation)
```

**Where each concern happens:**

| Concern | Module (not “Spark” vaguely) |
|---|---|
| Model selected | Request `model` alias → `InMemoryAliasTable` + `CapabilityRouter` |
| Model loaded | **Only** via `ModelManager.enable` / admin `/admin/models/{digest}/enable` (bring-up), **not** on generate |
| GPU memory reserved (ledger) | `AdmissionController` → `InMemoryBudgetManager` / engine `CudaBudgetManager` |
| KV bytes physically allocated | **llama.cpp** at process start (`-c`, `-np`, `-ctk q8_0`, `-ctv q4_0`) in `plugins/args.py` |
| Batching | llama.cpp slot multiplexing (`-np`); Spark `max_batch_width` dispatch cap |
| Queue entry | `BoundedQueuePolicy` after admission |

### 3.3 Runtime proof (2026-08-08, laptop tunnels)

| Probe | Result |
|---|---|
| `GET :8900/health/live` + Bearer | `{"status":"ok",… "models.manager":"ok"}` |
| `GET :8900/health/ready` + Bearer | `{"status":"ok",…}` |
| `GET :8900/admin/engine` + Bearer | `{"state":"device_ready"}` |
| `GET :8700/health` | `spark_configured: true` |
| `GET :8910/v1/models` + Bearer | Gemma 4 26B-A4B Q4_0 resident (`n_ctx=32768`) |
| `POST :8900/v1/generate` alias `genius` | SSE chunks returned (`finish_reason=length`) — **admission + dispatch proven** |
| TCP | `:8900 :8910 :8700` listen; `:8080` listen (engine) |
| `GET :8900/metrics` | Body: `Metrics rendering not supported by current sink` — Prometheus text **not** exposed despite `metrics_enabled` default |

Unauthenticated `/health` returns `spark.request.identity` (token identity active on H200).

---

## 4. Model lifecycle

### 4.1 States that exist in code

**Residency machine** (`projects/spark/src/spark/models/residency.py`):

`ABSENT → VALIDATING → RESERVED → LOADING → WARMING → READY → DRAINING` (+ `FAILED`, `QUARANTINED`)

**Policy tiers** (`manifest.ResidencyTier` + `residency_policy.py`):

| Tier | Eviction rule (code) |
|---|---|
| `PINNED` | Never evict |
| `WARM` | Evict after `idle_timeout_s` idle |
| `COLD` | Evict as soon as idle |

B1 genius manifest: `tier: pinned`, `idle_timeout_s: 0` (`models/gemma-4-26b-a4b-qat/model.yaml`).

### 4.2 How models become resident TODAY

1. Spark process starts **without** serving models (`autoload_aliases` default **empty**).  
2. Bring-up calls `POST /admin/models/{digest}/enable` then `POST /admin/aliases/{alias}/flip` for embed, rerank, genius.  
3. `ModelManager.enable` reserves weights floor → spawns engine → warmup (`warmup_prompts`) → READY → alias flip.

**There is no request path that loads a non-resident model.**  
`CapabilityRouter` returns `NO_READY_RUNNER` if the alias’s digest has no ready handle (`scheduler/router.py`).

---

## 5. Warm / cold behavior

| Question | Finding |
|---|---|
| Are WARM/COLD tiers implemented? | **Yes** — pure policy in `ResidencyPolicy.should_evict` |
| Is eviction loop active? | **Yes by default** — `ModelSettings.eviction_enabled=True`; wired in `bootstrap/container.py` |
| Does B1 genius warm→cold on idle? | **No** — genius is **PINNED**; policy never evicts it |
| Does a cold model auto-promote on request? | **No** — request cannot load; operator/admin enable required |
| GPU-OS WARM/ACTIVE/EVICTED page-cache semantics | **Designed only** (`spark-gpu-os.md`) — not this runtime |

**Status:** Policy + machine = **IMPLEMENTED**. Request-driven warm/cold promotion = **NOT IMPLEMENTED**. B1 operational posture = **PINNED residents set at bring-up**.

---

## 6. GPU admission

**Implemented and on the generate hot path.**

`AdmissionController.evaluate` (`scheduler/admission.py`):

1. Cancel check  
2. Engine state gate  
3. KV pricing (`KVCostModel` + per-alias `kv_spec`) — unpriceable → reject  
4. Fairness (`TokenBucketFairness`) → throttle with `retry_after_ms`  
5. Memory reserve (`MemoryBudgetManager`) → denial + optional `retry_after_ms`  
6. Bounded enqueue  

Also: model-level residency caps via `ResidencyPolicy.can_admit` (`max_llm_residents`, `max_non_llm_residents`) at **enable** time — not per generate.

| Dimension | Present? |
|---|---|
| Model-level admission (residency caps) | Yes (enable) |
| Request-level admission | Yes (evaluate) |
| KV-priced admission | Yes (ledger estimate) |
| GPU NVML free-bytes probe at admit | No — budget ledger + engine state |
| `RESOURCE_EXHAUSTED` watermark 97% | **Not found** (GPU-OS doc only) |

H200 B1 env (`h200-spark-b1-bringup.sh`):  
`SPARK_MEMORY__KV_POOL_BYTES=90000000000`, `MAX_LLM_RESIDENTS=1`, etc.

---

## 7. KV-cache behavior

### 7.1 What Spark owns

- Pool ceilings and reservations (`InMemoryBudgetManager`, engine `CudaBudgetManager.adopt_kv_capacity`)  
- Two-term KV cost model (`memory/kv_cost.py`) fed by measured coeffs in genius `model.yaml`  
- Declared pool size (H200: **90 GB** KV pool env)

### 7.2 What actually holds KV

**llama.cpp `llama-server`**, launched by `resolve_engine_argv` (`plugins/args.py`):

- `-c` = `max_context_per_session * max_concurrent_sequences`  
- `-np` = slot count  
- `-ctk q8_0 -ctv q4_0` + `-fa on`  
- KV is **preallocated at engine start** (confirmed by Spark GPU tests/comments: entire cache from `-c`/`-np`)

### 7.3 What does **not** exist

| GPU-OS claim | Code |
|---|---|
| PagedAttention / block tables | **Absent** (M0 selected llama.cpp; Phase-3 OAD-2 blocks paged KV) |
| Page-level reclamation | **Absent** |
| Speculative prefix cache control | Capability enum exists (`PREFIX_CACHE`); **not** wired into argv (`--cache-reuse` not emitted) |
| KV survives across Spark process restart | No — process death frees engine memory |

**Reclamation today:** release budget lease + kill/drain engine process on eviction/disable — **process granularity**, not page granularity.

---

## 8. Batching

| Mechanism | Status |
|---|---|
| Spark continuous / microbatch former | **NOT IMPLEMENTED** |
| llama.cpp multi-slot concurrency (`-np`) | **ACTIVE** (genius `max_concurrent_sequences: 4`) |
| Spark `max_batch_width` dispatch cap | **IMPLEMENTED** in scheduling interfaces / genius manifest (`max_batch_width: 4`) |
| Dynamic / continuous batching as in vLLM | **NOT** (vLLM argv is a never-booted sketch) |

Multiple concurrent `/v1/generate` calls share the **same** llama-server slots; that is engine slot multiplexing, **not** a Spark-assembled GPU batch object.

---

## 9. Preemption

| Claim | Reality |
|---|---|
| GPU-OS: at 93% preempt lowest-priority sequence | **DOCUMENTED ONLY** (`spark-gpu-os.md`) |
| Code comment | `scheduler/request.py`: *“With no paged KV there is **no page-level preemption**”* |
| Pause / victim / KV release / resume | **NOT IMPLEMENTED** |

Fairness is enforced **at admission** (token bucket + prefill cost), not mid-flight.

---

## 10. Memory pressure

| Source | Thresholds |
|---|---|
| **Code** | Single `PRESSURE_RATIO = 0.9` in `memory/budget.py` → readiness **DEGRADED** (not FAILING) |
| **GPU-OS doc** | 75% / 85% / 93% / 97% ladder with speculative-cache stop, demote, preempt, hard shed |
| **Env `MEMORY_PRESSURE`** | **Not found** |

No evidence the 75/85/93/97 ladder exists in Spark source or H200 bring-up env.

---

## 11. Replica management

| Question | Finding |
|---|---|
| Multiple warm replicas per model? | **No** — `max_llm_residents=1`; one runner handle per digest |
| Load balancing across replicas? | **No** |
| Auto scale-out/in replicas? | **No** |
| Multiple *different* non-LLM residents? | **Yes** — embed + rerank co-resident beside genius (`max_non_llm_residents=4`) |

Do not confuse “three llama-server processes (genius+embed+rerank)” with “managed replicas of one model.”

---

## 12. Recovery

| Mechanism | Status |
|---|---|
| Health live/ready | **ACTIVE** — proven on H200 |
| Engine `LOST` / `ABSENT` → admit `NO_ROUTE` | **IMPLEMENTED** |
| Quarantine / FAILED residency | **IMPLEMENTED** in state machine |
| Automatic re-enable after failure | **Not proven** — operator re-runs enable/bring-up |
| Genius proxy crash | Independent of Spark gateway; product chat path fails separately |

---

## 13. WR / Spark boundary audit

| Layer | Owns | Evidence |
|---|---|---|
| **WR-4** (`BE/src/lib/workspace/scheduler.ts`) | Task queue, deps, retries, cancel | Header: *“NEVER owns inference, Spark admission, GPU residency, batching…”*; `sanitizeTaskMetadata` strips `spark`, `gpu`, `kv_cache`, `llm`, `model`, … |
| **SIL** | Orchestration → HTTP to Spark | `sil/spark_client/client.py`; rate limit is SIL ingress, not GPU |
| **Spark** | Admission, residency, budget, runners | As above |
| **:8910 proxy** | OpenAI chat façade to loopback engine | Explicitly *not* Spark Phase-3 ABI |

**Architecture violation (WR doing GPU/KV)?** **Not found.**  
**Note (not a WR violation):** Core can bypass SIL and call Spark or :8910 directly — intentional multi-path.

---

## 14. Documentation-vs-implementation matrix

| Capability | Architecture says | Code exists | Config enabled | Runtime proven | Status |
|------------|--------------------|-------------|----------------|----------------|--------|
| Model auto-load (on request) | Desired in GPU-OS narrative | No request-path load; admin `enable` only | `autoload_aliases=()` empty | Generate requires ready runner | **E/F** |
| Warm state (policy tier) | Arch Rev §7 | Yes `ResidencyTier.WARM` | Eviction loop on | Genius is PINNED, not WARM | **B** |
| Cold state (policy tier) | Arch Rev §7 | Yes `ResidencyTier.COLD` | Eviction loop on | No COLD model in B1 set | **B** |
| Model eviction | Arch Rev §7 | Yes `_eviction_loop` / `should_evict` | `eviction_enabled=True` | PINNED genius never evicted | **B** |
| GPU admission | Scheduler authority | Yes `AdmissionController` | Always on generate path | Generate SSE succeeded | **A** |
| KV allocation (ledger) | Budget pools | Yes budget + kv_cost | H200 90GB pool env | Engine device_ready + generate | **B** |
| KV allocation (bytes in engine) | llama.cpp | Yes argv `-c/-np/-ctk/-ctv` | Manifest slots | Genius `/v1/models` n_ctx=32768 | **A** |
| KV reclamation (paged) | GPU-OS | No | N/A | N/A | **E** |
| Prefix caching | GPU-OS speculative | Capability enum only; no argv | Off | Not proven | **E** |
| Dynamic batching (Spark) | GPU-OS continuous | No Spark batcher | N/A | N/A | **E** |
| Continuous batching (engine slots) | llama.cpp `-np` | Yes | genius np=4 | Indirect (engine up) | **B** |
| Preemption | GPU-OS 93% | Explicitly absent | N/A | N/A | **E/F** |
| Memory pressure ladder | 75/85/93/97 | Only `PRESSURE_RATIO=0.9` | 0.9 | Ready was `ok` (not degraded) | **D** |
| Warm replicas | GPU-OS | No multi-replica | `max_llm_residents=1` | Single genius process | **F** |
| Model health | Required | `/health/live|ready`, probes | Token auth | Live+ready ok | **A** |
| Recovery | Implied | Quarantine/NO_ROUTE | — | Partial (no auto re-enable proven) | **D** |

**Status letters (Part 15):** A=impl+active+runtime · B=impl+active, not fully proven · C=impl disabled · D=partial · E=docs only · F=not implemented.

---

## 15. Final classification (Part 15)

| # | Capability | Class |
|---|---|---|
| 1 | Automatic model loading **on request** | **F** (admin/bring-up only; empty `autoload_aliases`) |
| 2 | Warm/cold model residency **policy + machine** | **B** |
| 3 | Model promotion/demotion (admin flip / hot-swap) | **B** (operator-driven; not request-driven) |
| 4 | Model eviction (idle WARM/COLD) | **B** (active loop; irrelevant for PINNED genius) |
| 5 | GPU admission control | **A** |
| 6 | KV-cache allocation (llama.cpp process) | **A** |
| 7 | KV-cache reclamation (paged) | **E** / process-kill **D** |
| 8 | Memory-pressure handling (0.9 degraded) | **D** |
| 9 | Request batching (Spark continuous) | **F**; engine slots **B** |
| 10 | Request prioritization / fairness | **B** |
| 11 | Preemption | **F** (docs **E**) |
| 12 | Warm replicas | **F** |
| 13 | Model health/readiness | **A** |
| 14 | Recovery after model/runtime failure | **D** |
| 15 | GPU-OS watermark/preempt/paged-KV design | **E** |

---

## 16. Runtime evidence (summary)

Captured 2026-08-08 via laptop → tunnel → H200 (no service restarts, no manual unload):

- Spark live/ready **ok**; admin engine **device_ready**  
- Genius OpenAI models list shows Gemma Q4_0, `n_ctx=32768`  
- SIL reports `spark_configured: true`  
- Authenticated `/v1/generate` to alias `genius` returned SSE tokens  
- Metrics sink did **not** render Prometheus text  
- `:8080` listening (engine side)

---

## 17. Configuration evidence (H200 B1)

From `ops/h200-spark-b1-bringup.sh` (exported into `python -m spark`):

```
SPARK_MODELS__MAX_LLM_RESIDENTS=1
SPARK_MODELS__MAX_NON_LLM_RESIDENTS=4
SPARK_MEMORY__TOTAL_DEVICE_BYTES=144000000000
SPARK_MEMORY__RESERVE_BYTES=6000000000
SPARK_MEMORY__WEIGHTS_POOL_BYTES=29500000000
SPARK_MEMORY__ACTIVATION_POOL_BYTES=12000000000
SPARK_MEMORY__KV_POOL_BYTES=90000000000
SPARK_ENGINE_KV_POOL_BYTES=90000000000
SPARK_ENGINE__MODE=remote
SPARK_ENGINE__LAUNCH=spawn
```

Entrypoint: `gpurun -g $GPU_ID … python -m spark`  
Models: staged GGUF symlinks under `projects/spark/models/{bge-m3,bge-reranker-v2-m3,gemma-4-26b-a4b-qat}/`

---

## 18. Missing capabilities (vs GPU-OS design)

1. Request-triggered auto-load / cold→warm promotion  
2. Paged KV + block allocator  
3. Page-level preemption / resume  
4. Watermark ladder 75/85/93/97  
5. Speculative prefix-cache policy under pressure  
6. Spark continuous batcher  
7. Multi-replica warm pools  
8. Prometheus metrics rendering on this H200 sink (config says enabled; runtime said unsupported)  
9. Automatic recovery re-enable without admin/bring-up  

---

## 19. Risks

1. **Docs oversell “Spark owns KV”** — Spark owns **accounting**; bytes live in **llama-server**. Operators may expect page reclaim that cannot happen.  
2. **PINNED genius + `max_llm_residents=1`** — cannot co-load a second LLM (e.g. Qwen) inside Spark; Qwen must stay a **sidecar** (`:8009` / gpurun).  
3. **Two product LLMs paths** (`:8900` generate vs `:8910` chat) — failure modes differ; chat can work while Spark generate is unhealthy and vice versa.  
4. **No request auto-load** — if bring-up enable fails or alias flip missed, clients get `NO_ROUTE` / 503, not a slow load.  
5. **Metrics sink gap** — reduces observability for admission/denial/utilisation in this deployment.  
6. **Long generations cannot be preempted** — fairness only at admit; a hogging session holds slots until finish/cancel.

---

## 20. Recommendations (AUDIT-ONLY — do not implement here)

1. Treat **B1 PINNED genius + embed + rerank** as the supported H200 posture for local development.  
2. Keep Qwen Factory VLM as **sidecar auto-warm**, not Spark-resident, until a deliberate OAD raises `max_llm_residents` or adds a second device.  
3. Next **implementation milestone** (if any) should be chosen explicitly among:  
   - (a) request-path auto-enable for declared WARM aliases, or  
   - (b) metrics sink fix for production observability, or  
   - (c) GPU-OS paged-KV/preemption (large; blocked by llama.cpp M0 choice — would be engine replacement).  
4. Do **not** start Plugin Runtime / Marketplace / Phase 7.1 from this finding.  
5. Update operator docs to say: *Spark schedules and budgets; llama.cpp holds KV; residency is bring-up + admin, not per-request warm.*

---

## STOP answers (required)

1. **Automatic TODAY:** admission, fairness, budget reserve, queue, dispatch to already-resident llama.cpp; health probes; PINNED residency hold; engine multi-slot concurrency.  
2. **Manual TODAY:** model enable/flip (bring-up/admin); Qwen VLM warm (sidecar agent); any second LLM; recovery re-enable after hard failure.  
3. **Designed but not implemented:** GPU-OS watermarks, paged KV, page preemption, speculative prefix-cache policy, Spark continuous batching, warm replicas, request auto-load.  
4. **Implemented but disabled / inert on B1:** WARM/COLD eviction rules (inert for PINNED genius); vLLM runner sketch; `autoload_aliases`; Prometheus metrics rendering on this host.  
5. **WR-4 vs Spark separation:** **Correct** — WR does not manage GPU/KV/admission.  
6. **Sufficient for continued local laptop↔H200 development?** **Yes**, with tunnels + B1 residents + genius proxy; Factory VLM remains sidecar.  
7. **Next milestone (suggestion only):** pick observability (metrics sink) or explicit request-path residency policy — **not** full GPU-OS rewrite — after founder priority.

---

*End of audit. No code, config, WR, SIL, Scheduler, or Spark changes were made for this task.*
