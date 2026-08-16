---
title: H200 Global Resource Management Acceptance
description: >-
  C1–C6 acceptance evidence for coordinated Spark-managed H200 GPU residency
  and resource budgeting (genius, embed, rerank, factory-vlm; OCR service-owned).
date: 2026-08-08
status: ACCEPTED FOR LOCAL + H200 DEVELOPMENT (CONDITIONAL on live destructive paths)
authority: spark-global-resource-management.md · factory-vlm-h200-acceptance.md
---

# H200 Global Resource Management — Acceptance

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Milestone:** C1–C6 only — **STOP** (no Plugin Runtime / Marketplace / Planner / Product WS)

## FINAL STATUS

```
H200 GLOBAL RESOURCE MANAGEMENT = ACCEPTED FOR LOCAL + H200 DEVELOPMENT
```

**CONDITIONAL** notes (called out, not hidden): live destructive pressure-eviction and live engine-kill recovery were **not** re-run this session (unsafe vs PatentLMM / production residents). Those behaviours are **UNIT-PROVEN**. Prior Factory VLM + B1 live topology remains the live co-residency baseline (`factory-vlm-h200-acceptance.md`).

---

## 1. Exact topology

```
LAPTOP                              H200
  Core :3001                          Spark :8900
  FE   :3137                          Genius / Embed / Rerank engines (PINNED)
  SSH tunnels for AI ports            Factory VLM / Qwen (WARM, Spark-managed)
                                      OCR Unlimited-OCR :9010 (SERVICE-OWNED)
                                      SIL :8700 · Hermes :8801 · GBrain :8210
                                      ASR :8211 · ingest :8209
```

Product WS: **not used**. PatentLMM: **not disturbed**.

---

## 2. Exact resident models (Spark-managed)

| Alias | Model | Tier | Class | Ownership |
|-------|-------|------|-------|-----------|
| genius | Gemma 4 26B family (B1) | PINNED | LLM | Spark |
| embed | bge-m3 (B1) | PINNED | auxiliary | Spark |
| rerank | bge-reranker (B1) | PINNED | auxiliary | Spark |
| factory-vlm | qwen35-9b-vision + mmproj | WARM | auxiliary | Spark |
| — | Unlimited-OCR | n/a | n/a | **Service-owned** `:9010` |

---

## 3. Memory budget

| Field | Source | Provenance |
|-------|--------|------------|
| physical_hbm ≈ 128 GiB | optional `physical_hbm_bytes` | CONFIGURED or UNAVAILABLE |
| spark_managed | `total_device_bytes` (~112 GiB base) | CONFIGURED |
| external_reserved | `external_reserved_bytes` (default 0) | CONFIGURED |
| safety_reserve | `reserve_bytes` | CONFIGURED |
| weights / kv pools | settings + ledger | CONFIGURED + SPARK-LEDGER |
| hardware_utilization | never invented | UNAVAILABLE |

Measured NVML this session: **NOT-PROVEN** / **LIVE-BLOCKED** on control plane by design.

---

## 4. Residency / WARM / COLD / promotion / eviction

| Behaviour | Evidence | Tag |
|-----------|----------|-----|
| PINNED never pressure-evicted | `test_pinned_never_pressure_evicted` | UNIT-PROVEN |
| WARM idle pressure-evict frees weight | `test_pressure_eviction_frees_weight_budget` | UNIT-PROVEN |
| Inflight blocks eviction | `test_inflight_blocks_pressure_eviction` | UNIT-PROVEN |
| COLD promote via ensure_ready | `test_cold_alias_promotes_via_ensure_ready` + B2 suite | UNIT-PROVEN |
| Unknown alias fail-closed | `test_unknown_alias_fails_closed` | UNIT-PROVEN |
| External capacity reduces allocatable | `test_external_reserved_reduces_allocatable` | UNIT-PROVEN |
| minimum_residency blocks reclaim | `test_insufficient_budget_rejects_when_no_victims` | UNIT-PROVEN |
| Status provenance tags | `test_status_report_tags_physical_hbm_unavailable` | UNIT-PROVEN |
| Live cold-evict on H200 | skipped (unsafe) | NOT-PROVEN |

---

## 5. KV / cancellation / recovery

| Item | Evidence | Tag |
|------|----------|-----|
| KV release on completion (no sweeper) | `test_scheduler_leaks.py` | UNIT-PROVEN |
| Cancel releases resources | B3/B6 suites | UNIT-PROVEN |
| Recovery reloads known residents; no old request resume | B7 suites | UNIT-PROVEN |
| Live engine kill | not run this milestone | NOT-PROVEN |

---

## 6. OCR decision

**OCR remains service-owned** on H200 `:9010` (Unlimited-OCR bring-up scripts; product path SIL → `/v1/parse`). Spark does not take ownership. Use `external_reserved_bytes` when co-resident on the Spark GPU.

Tag: **IMPLEMENTED** (decision) · forcing OCR into Spark = rejected.

---

## 7. Factory VLM

Prior live acceptance retained (`factory-vlm-h200-acceptance.md`): READY co-resident, vision path, warm second request, genius/embed/rerank healthy. Manifest now carries `eviction_priority` / `load_priority` knobs.

This milestone: code path for automatic promote + pressure eviction applies to the same ModelManager — **UNIT-PROVEN**; live re-proof this session **PARTIAL** (depends on tunnel/H200 availability).

---

## 8. Exact test counts (this workspace, 2026-08-08)

| Suite | Count |
|-------|-------|
| Spark `tests/unit` | **944 passed** |
| Spark `tests/integration` | **40 passed**, 1 deselected |
| C1 focused file | **9 passed** |

BE `npm run test:workspace` (SHINRAI_WORKSPACE_RUNTIME=0/1): **NOT-PROVEN** this session (Spark-scoped milestone; architecture fences unchanged — no WR→Spark imports added).

---

## 9. Remaining LIVE-BLOCKED / NOT-PROVEN

- Live pressure eviction under real H200 VRAM pressure
- Live engine-kill recovery replay
- Fresh NVML MEASURED physical HBM on status (intentionally UNAVAILABLE on control plane)
- Full BE workspace matrix this session

---

## 10. Acceptance checklist

- [x] One coherent global managed-memory budget (+ external carve-out)
- [x] PINNED protected
- [x] WARM can be pressure-evicted safely (unit)
- [x] COLD auto-promotes on demand
- [x] Inflight blocks eviction
- [x] KV release paths preserved (unit)
- [x] Cancellation path preserved (unit)
- [x] Factory VLM policy compatible; prior live acceptance retained
- [x] Genius/embed/rerank doctrine unchanged (PINNED)
- [x] Recovery policy preserved (unit)
- [x] Unknown aliases fail-closed
- [x] External jobs not disturbed (no kill scripts; OCR service-owned)
- [x] OCR ownership decided from evidence
- [x] No fake NVML / watermark / paged-KV claims
- [x] Topology Laptop Core/FE + H200 AI
- [x] No Product WS / WR redesign / Plugin Runtime / Marketplace

**STOP.**
