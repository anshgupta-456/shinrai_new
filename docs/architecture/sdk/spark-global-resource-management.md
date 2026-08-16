---
title: Spark Global Resource Management (C1–C6)
description: >-
  Coordinated H200 GPU resource model for Spark-managed residents — budget,
  admission, WARM/COLD, cold promotion, pressure eviction, KV, recovery, OCR decision.
date: 2026-08-08
status: IMPLEMENTED (unit-proven; live H200 checks separate acceptance doc)
authority: >-
  ModelManager · BudgetPolicy · ResidencyPolicy · status_report ·
  h200-global-resource-management-acceptance.md
---

# Spark Global Resource Management (C1–C6)

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Scope:** Spark compute plane only — **no** Plugin Runtime, Marketplace, WR/SIL redesign, Product WS, second scheduler, fake NVML, or Spark-owned paged KV.

Every claim below is tagged.

---

## 1. 128 GB H200 topology

| Layer | Role | Tag |
|-------|------|-----|
| Physical HBM ≈ 128 GiB | Device capacity | **CONFIGURED** optional via `memory.physical_hbm_bytes`; else **UNAVAILABLE** (never invented) |
| Spark managed capacity | `memory.total_device_bytes` (base.toml ≈ 112 GiB = 128 − host/CUDA carve) | **CONFIGURED** |
| External reserved | `memory.external_reserved_bytes` (OCR / sibling GPU) | **CONFIGURED** (default 0) |
| Safety reserve | `memory.reserve_bytes` | **CONFIGURED** |
| Weights / KV / activation pools | Declared ceilings | **CONFIGURED** + **SPARK-LEDGER** outstanding |

Laptop Core `:3001` / FE `:3137`; AI ports SSH-forwarded to H200. Hermes, GBrain, ASR, ingest remain service-owned.

---

## 2–3. Spark managed vs external capacity

```
physical_hbm          → status only (CONFIGURED | UNAVAILABLE)
spark_managed         → total_device_bytes
external_reserved     → reduces allocatable with reserve_bytes
weights_* / kv_*      → ledger pools
headroom              → allocatable − outstanding (ledger)
hardware_utilization  → always UNAVAILABLE on control plane
```

**IMPLEMENTED** in `BudgetPolicy` + `MemorySettings` + `GET /v1/status` → `resources{}`.

---

## 4–6. PINNED / WARM / COLD

| Tier | Semantics | Tag |
|------|-----------|-----|
| PINNED | Never idle-evicted; never pressure-evicted | **IMPLEMENTED** + **UNIT-PROVEN** |
| WARM | Resident while useful; idle timeout when inflight=0; pressure-eligible | **IMPLEMENTED** |
| COLD | Not resident; `ensure_ready(alias)` loads if admission permits | **IMPLEMENTED** + **UNIT-PROVEN** |

Manifest knobs (**CONFIGURED**, soft defaults):

- `idle_timeout_s`
- `eviction_priority` (lower leaves first under pressure)
- `load_priority` (observability / doctrine; WorkloadClass enum unchanged)
- `minimum_residency` (blocks automatic eviction without claiming PINNED)

Factory VLM (`qwen35-9b-vision` / alias `factory-vlm`): WARM, `idle_timeout_s=600`, `eviction_priority=50`.

---

## 7. Automatic cold promotion

Bound alias → `ensure_ready` → ABSENT → admit → (optional pressure evict) → LOAD → READY.

Unknown alias → `404` / `UNKNOWN_DIGEST` / `unknown_alias` (**fail-closed**). No invented aliases; no client filesystem paths.

Manual `h200-spark-reenable-aliases.sh` remains operator escape hatch only.

**IMPLEMENTED** (B2) + pressure retry **IMPLEMENTED** (C1) + **UNIT-PROVEN**.

---

## 8–9. Eviction + inflight protection

Two paths, one residency machine:

1. **Idle loop** (existing): WARM/COLD after timeout; skips PINNED / minimum_residency / inflight.
2. **Pressure** (new): on `NO_MEMORY` / `CAPACITY_EXCEEDED` during enable, pick eligible idle READY victims via `ResidencyPolicy.pick_pressure_victims`, drain-disable under the manager lock (`_disable_unlocked`), retry once.

Blocked when: PINNED, `minimum_residency`, inflight>0, LOADING/WARMING/DRAINING/RESERVED/VALIDATING.

Metrics: `spark_model_evictions_total`, `spark_model_eviction_blocked_inflight_total`, `spark_model_promotions_total`.

**UNIT-PROVEN** for pin / inflight / pressure free / minimum_residency refuse.

Live destructive eviction on H200: **NOT-PROVEN** (unsafe vs PatentLMM / production residents).

---

## 10. KV admission

Unchanged B4/B6 path: admit → reserve KV lease → dispatch → inflight enter → inference → finally leave + release.

llama-server owns real KV pages. Spark owns the **ledger** only.

**UNIT-PROVEN** in `test_scheduler_leaks.py` (release without sweeper). Control-plane status exposes `kv_*` from ledger with provenance **SPARK-LEDGER**.

---

## 11. Cancellation

B6 preserved: CLIENT_GONE → CancelToken → engine CANCEL → finally → inflight.leave → KV release.

Metric: `spark_scheduler_cancels_total{reason=...}`.

**UNIT-PROVEN** (B3/B6 suite). Live cancel: **PARTIAL** / prior Factory VLM acceptance.

---

## 12. Recovery

B7 preserved: engine LOST → fail in-flight (no resume of old request IDs) → `note_engine_lost` → supervisor restart → `recover_residents` for known pending digests only when `SPARK_MODELS__RELOAD_ON_ENGINE_RECOVER`.

**UNIT-PROVEN**. Live engine-kill: **NOT-PROVEN** this milestone.

---

## 13. Factory VLM

Alias `factory-vlm` → `qwen35-9b-vision` + mmproj; auxiliary WARM; co-resident with PINNED genius/embed/rerank when weights headroom allows.

Prior **LIVE-PROVEN** evidence: `factory-vlm-h200-acceptance.md`. This milestone does not regress that path; cold promote + pressure policy apply to the same manager.

---

## 14. OCR ownership decision

| Question | Evidence | Decision |
|----------|----------|----------|
| Process | Unlimited-OCR FastAPI on H200 `:9010` via `ops/h200-unlimited-ocr-bringup.sh` / `h200-1gpu-plane.sh` | Independent lifecycle |
| Model | `baidu/Unlimited-OCR` HF weights under `$HOME/ansh/models/unlimited-ocr` | Not a Spark `ModelPlugin` |
| GPU | `gpurun`; footprint ~7–8 GiB class | Co-resident risk if same GPU |
| Spark `/v1/ocr` | Architectural-only (P5-C4); product uses SIL → Unlimited-OCR `/v1/parse` | Not residency-managed |

**Decision: OCR remains service-owned.** Do **not** move into Spark residency for symmetry. Operators who co-locate OCR on the Spark GPU should set `SPARK_MEMORY__EXTERNAL_RESERVED_BYTES` to a measured carve-out so Spark stays inside its managed budget.

Tag: **IMPLEMENTED** (decision + budget knob) · **LIVE-PROVEN** process ownership (prior ops) · Spark-managed OCR **NOT** pursued (**NOT-PROVEN** / rejected).

---

## 15. Limitations

- No NVML on Spark control plane (`hardware_utilization = UNAVAILABLE`).
- No Spark paged-KV / watermark GPU-OS.
- Pressure eviction retries **once**; if still insufficient → truthful `NO_MEMORY`.
- `load_priority` is soft doctrine; queue WorkloadClass not redesigned.
- Remote engine weight budget is engine-owned; control plane pressure-evicts then re-reserves via RemoteBudgetClient.

---

## 16. Test evidence (exact)

| Suite | Result | Tag |
|-------|--------|-----|
| `tests/unit/test_c1_global_resource_management.py` | 9 passed (2026-08-08) | **UNIT-PROVEN** |
| `test_models_manager` + `test_b2` + shipped manifests (with C1) | 119 passed subset | **UNIT-PROVEN** |
| Full `tests/unit` | see acceptance doc | **UNIT-PROVEN** |
| Live H200 destructive eviction / engine kill | skipped this milestone | **NOT-PROVEN** / **LIVE-BLOCKED** where unsafe |

---

## Soft workload doctrine (not a new scheduler)

| Class | Aliases |
|-------|---------|
| INTERACTIVE | genius (PINNED) |
| RETRIEVAL | embed, rerank (PINNED) |
| FACTORY | factory-vlm (WARM) |
| DOCUMENT | OCR (service-owned) |
