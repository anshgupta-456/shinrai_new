# Spark B2 — Request-Path Residency + Observability

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Date:** 2026-08-08  
> **Status:** IMPLEMENTED (B2) — stop here; do not auto-proceed to B3 / GPU-OS  
> **Topology:** Laptop → SSH tunnel → H200 Spark plane only  
> **Product WS / public deploy / Plugin Runtime / Marketplace:** forbidden / unused

Authority for pre-B2 state: `docs/architecture/sdk/spark-gpu-runtime-audit.md`.

---

## 1. Current B1 behavior (before B2)

**IMPLEMENTED in B1 (unchanged):**

| Capability | Behavior |
|---|---|
| Admission | `AdmissionController` (engine → KV price → fairness → memory reserve → queue) |
| Fairness | Token buckets per workload class |
| Budget reservation | Ledger `MemoryBudgetManager` / engine CUDA budget |
| Queue | `BoundedQueuePolicy` (single queue plane) |
| Dispatch | Scheduler loop → capability router → resident runner → llama-server |
| Pinned models | Bring-up admin enable+flip; PINNED policy never auto-evicts |
| Engine | Existing Spark → `spark_engine` → llama-server (not replaced) |

**B1 gaps (audit):**

1. `GET /metrics` returned **501** under `SPARK_ENV=development` because `metrics_enabled=false` → `NullMetricsSink` had no `render()`.
2. Cold aliases required **manual** admin enable; request path never promoted residency.
3. No first-class `/v1/status` operator snapshot for residency/budget/queues.

---

## 2. B2 changes (IMPLEMENTED)

### Observability

- `NullMetricsSink.render()` returns empty Prometheus text → `/metrics` never 501.
- `development.toml` + H200 bring-up set `SPARK_OBSERVABILITY__METRICS_ENABLED=true` so live scrapes use `PrometheusMetricsSink`.
- `GET /v1/status` and `GET /admin/status` (admin gate) via `spark.observability.status_report`.
- GPU fields are **ledger_only** (`capability: ledger_only`); NVML utilization/temperature are `null` (control plane must not import `pynvml`). Honest nulls, never faked.

### Request-path residency

- `ModelManager.ensure_ready(alias)` under the existing manager lock (single-flight).
- Inference routes (`generate` / `embed` / `rerank` / `ocr`) call `ensure_alias_ready` **before** admission.
- Reuses existing enable / registry / budget / quarantine — **no** second scheduler, queue, or model manager.
- Unknown alias → `MODEL_RESIDENCY_UNAVAILABLE` (404). Capacity → `RESOURCE_EXHAUSTED` (503 + `retry_after_ms`). Other promotion failures → `MODEL_RESIDENCY_UNAVAILABLE` (503).
- No silent remapping to another model.

### Boundaries (unchanged)

- WR remains orchestration-only (no Spark imports).
- SIL remains the inference gateway to Spark.
- Spark owns admission, queue, dispatch, residency, promotion, observability.

---

## 3. Request lifecycle (IMPLEMENTED)

```
HTTP /v1/{generate|embed|rerank|ocr}
  → resolve model alias (request body)
  → ensure_alias_ready (B2)
       ├── disabled / no manager → skip
       ├── alias unknown → MODEL_RESIDENCY_UNAVAILABLE
       ├── digest READY → continue
       ├── digest ABSENT → _enable_locked (single-flight)
       └── capacity / quarantine / failed → deterministic error
  → AdmissionController.evaluate (existing)
  → queue → dispatch → llama-server
```

---

## 4. Model residency lifecycle (IMPLEMENTED)

| Event | Behavior |
|---|---|
| Alias unknown | Fail closed — never invent binding |
| Alias bound + READY | Return handle; no reload |
| Alias bound + ABSENT | Controlled `_enable_locked` (validate → reserve → load → warm → READY) |
| Alias bound + QUARANTINED | Refuse; operator must `clear_quarantine` |
| Concurrent cold promote | Serialized on `ModelManager._lock`; one load; waiters see READY or shared failure |
| PINNED genius | Policy unchanged — no automatic eviction of pinned residents |
| Promotion failure | Metrics `failed`; temporary reservation released by existing enable failure paths; Spark health preserved |

**Not implemented:** aggressive auto-eviction, watermark ladder, warm replicas.

---

## 5. Observability endpoints (IMPLEMENTED)

| Endpoint | Role |
|---|---|
| `GET /health/live` | Process alive (existing) |
| `GET /health/ready` | Ready to serve (existing) |
| `GET /metrics` | Prometheus text (Prometheus sink when enabled; Null sink empty comment) |
| `GET /v1/status` | Operator JSON: alive/ready, GPU ledger, budget, queues, aliases, models |
| `GET /admin/status` | Same payload; requires admin enabled |

Secrets/tokens are not included in status or metrics payloads.

---

## 6. Metrics (IMPLEMENTED / honest nulls)

**Prometheus (when `metrics_enabled=true`):** existing scheduler/admission/memory counters plus `spark_plugins_residency_promotions_total{outcome=…}` (`requested` / `ready` / `failed` / `already_ready` / `unknown_alias`).

**`/v1/status` GPU:**

| Field | Source |
|---|---|
| `capability` | always `ledger_only` |
| `utilization` / `temperature_c` / `gpu_id` | `null` |
| `memory_*` | ledger outstanding / allocatable / headroom when snapshot available |

Do not treat ledger bytes as NVML device telemetry.

---

## 7. Admission behavior (IMPLEMENTED)

Unchanged after residency gate:

1. Cancel / deadline checks  
2. Engine state  
3. KV pricing  
4. Fairness  
5. Memory reserve  
6. Queue enqueue  

B2 only ensures the alias’s digest can serve before step 1 of admission.

---

## 8. Concurrency / single-flight (IMPLEMENTED)

`ensure_ready` holds `ModelManager._lock` for the entire promotion. Concurrent callers for the same cold alias:

1. First caller runs `_enable_locked`.  
2. Others wait on the lock.  
3. On success → `already_ready` / returned handle.  
4. On quarantine/capacity/failure → waiters observe the post-failure state and return deterministic `Err` (no duplicate load).

---

## 9. Failure behavior (IMPLEMENTED)

| Condition | Code | HTTP |
|---|---|---|
| Unknown alias | `MODEL_RESIDENCY_UNAVAILABLE` | 404 |
| Capacity / no memory | `RESOURCE_EXHAUSTED` | 503 (+ retry_after_ms) |
| Quarantine / load failed / bad state | `MODEL_RESIDENCY_UNAVAILABLE` | 503 |

No silent fallback model. Temporary reservations released by existing enable error paths.

---

## 10. Recovery (IMPLEMENTED = existing; DESIGNED/FUTURE ≠ auto-heal)

- Failed promotion: mark failed/quarantined per existing machine; release reservation; return error.  
- Engine loss: **manual/admin bring-up** (`ops/h200-spark-b1-bringup.sh`) — no new auto-healing subsystem in B2.

---

## 11. Security (IMPLEMENTED)

- Auth / identity modes unchanged.  
- Tenant/product separation unchanged.  
- Moat / SIL boundaries unchanged.  
- No credentials in `/metrics` or `/v1/status`.  
- No Product WS configuration added.

---

## 12. Laptop → H200 topology (IMPLEMENTED ops)

```
Laptop: Core :3001 · FE :3137 · Hermes :8801 · GBrain :8210 · OCR tunnel
   SSH LocalForward
H200: Spark :8900 · Genius proxy :8910 · SIL :8700 · llama-server (engine children)
```

Bring-up: `ops/h200-spark-b1-bringup.sh` (B1 enable+flip preserved; B2 metrics env added).

---

## 13. Explicitly deferred (DESIGNED/FUTURE — not B2)

- Paged KV / KV preemption / page preemption  
- Speculative prefix caching  
- Continuous batching beyond llama.cpp `-np`  
- Warm replicas / dynamic replica scaling  
- GPU-OS 75/85/93/97 watermark policy  
- Aggressive automatic eviction of cold/warm models beyond existing policy tick  
- Plugin Runtime / Marketplace / Execution Graph / Planner  
- Replacing llama-server with vLLM / TensorRT-LLM  

**Recommended next milestone:** B3 only after founder gate — e.g. richer GPU device telemetry via an allowed sidecar **or** bounded cold-model capacity UX — still without GPU-OS watermarks.

---

## Verification matrix

| Capability | Before B2 | After B2 | Runtime verified |
|---|---|---|---|
| Admission | Active | Active (unchanged) | Unit + exit-gate |
| Fairness | Active | Active | Existing tests |
| Budget reservation | Active | Active | Existing tests |
| Queue | Active | Active | Existing + status depths |
| Dispatch | Active | Active | Existing |
| GPU observability | Metrics 501 / none | `/metrics` 200 + ledger status | Unit + exit-gate + H200 `/metrics` 200 |
| Model observability | Limited health | `/v1/status` models+aliases | Unit + exit-gate + H200 `/v1/status` 200 |
| Request-path residency | Manual only | `ensure_ready` on routes | Unit; H200 resident generate via existing path |
| Cold promotion | Manual admin | Controlled enable on request | Unit (H200 cold promote not soak-tested) |
| Single-flight loading | N/A | Manager lock | Unit |
| Pinned models | Bring-up PINNED | Preserved | Bring-up enable+flip unchanged on H200 |
| Status admission_possible | N/A | Aligns with admission (DEVICE_READY OK) | Unit + H200 after status_report fix |
| KV management | Engine-owned | Unchanged | Not claimed as B2 |
| Continuous batching | llama `-np` only | Deferred | — |
| Preemption | Designed only | Deferred | — |
| Warm replicas | Designed only | Deferred | — |
