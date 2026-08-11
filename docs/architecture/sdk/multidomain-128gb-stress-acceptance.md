# Multi-Domain 128GB Unified-Memory Validation — Acceptance Note

> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> Date: 2026-08-12  
> Harness: `ops/h200-multidomain-128gb-stress.sh` + `ops/h200-multidomain-128gb-stress.py`  
> Primary artifacts: `artifacts/multidomain-128gb/20260811T190350Z/` (pressure)  
> Prove-plane: `artifacts/multidomain-128gb/20260811T185846Z/`  
> Prior concurrency-only run: `artifacts/multidomain-128gb/20260811T180527Z/` (ledger ≈0 — insufficient alone)

## Verdicts (separate)

| Plane | Result |
|-------|--------|
| Multi-domain concurrency | **PASS** |
| Spark memory management | **CONDITIONAL** |
| Accounting integrity | **CONDITIONAL** |
| **OVERALL** | **CONDITIONAL GO** |

## What changed vs the prior “PASS”

The earlier multi-domain run proved Corporate+Education+Factory concurrency but **did not exercise the Spark memory ledger** (peak Spark usage ≈0, no queue/admission). This harness closes that gap by driving real `POST /v1/generate|embed|rerank` (bulk queue) with intensity profiles, while still running domain ingest/Factory jobs.

## Hardware / capacity discrepancy (measured, not “fixed”)

| Quantity | Value | Unit / provenance |
|----------|-------|-------------------|
| Nominal marketing ceiling | 128 | GB (label) |
| Client host MemTotal | 15.352 | GiB (PSUTIL laptop — **not** H200) |
| Spark `spark_managed_capacity_bytes` | 144.0 | GB decimal (CONFIGURED) |
| Spark `budget.total_device_bytes` | 150.755 | GB decimal (live) |
| Spark KV pool ceiling | 90.0 | GB decimal (SPARK-LEDGER) |
| Safety reserve | 6.0 | GB decimal (CONFIGURED) |
| `physical_hbm_bytes` | UNAVAILABLE | never invented |

**Why Spark can report ~144–150 GB while marketing says 128 GB:** live cutover configures `TOTAL_DEVICE_BYTES` from H200 measured HBM minus CUDA/reserve carve (see `projects/spark/config/base.toml` H200 comments). That is a **configured ledger budget**, not a claim that the laptop’s 15 GiB MemTotal is 128 GB. Client MemAvailable must not be treated as H200 HBM (`MEASUREMENT_HOST_IS_CLIENT=1`, host stop not enforced).

## Spark ledger under real load (pressure run)

| Metric | Measured |
|--------|----------|
| Peak outstanding | **15.375 GB** |
| Peak KV reserved | **9.694 GB** |
| Peak KV pool utilisation | **0.108 (10.8%)** |
| Peak budget utilisation | ~0.106 |
| Min headroom | **129.38 GB** |
| First MEMORY_DENIED / RESOURCE_EXHAUSTED | **None** |
| GPU-OS 75/85/93/97 bands | **NOT_REACHED** |
| Page preemption | **NOT IMPLEMENTED** (code/docs) |
| Recovery after waves | **drained=true**; probe ACCEPTED |

Wave ladder (all ACCEPTED until n128 partial connect failures):

| Wave | Concurrency | Peak KV |
|------|-------------|---------|
| medium | 16 | 1.676 GB |
| heavy | 32 | 5.311 GB |
| pressure | 48 | 8.554 GB |
| pressure | 64 | 9.124 GB |
| pressure | 96–128 | **9.694 GB (plateau)** |

**Finding:** real `/v1/generate` **does** move the Spark KV ledger, but concurrent PRESSURE sessions plateau near ~10 GB KV (~17× ~0.57 GB/32k-session estimate) despite a 90 GB KV pool and up to 128 submits. Queue events were observed (3), but **memory-protective admission (`memory_denied`) was not reached**. Do **not** call 128GB memory-management boundary validated.

Likely effective ceiling is scheduler/engine concurrency / lease lifetime under one API tenant — **not** invented; report as **NOT REACHED** for 75%+ watermarks.

## Accounting integrity

- Timeline peak outstanding **15.37 GB** vs client host/RSS growth ≪ that (H200 remote) → no false ACCOUNTING_DIVERGENCE on laptop RSS.
- Gap note: at times `weights_committed_bytes=0` while aliases later show READY → **RESOURCE-MANAGEMENT-ENFORCEMENT GAP** (control-plane weights lease vs remote engine) — CONDITIONAL, not patched during the run.

## Isolation

Cross-tenant / cross-product checks **PASS** on pressure artifacts.

## Domain notes

- Intensity matrix `2+2+2` LIGHT→PRESSURE completed with isolation PASS.
- Factory `needs_clarify` remains a valid fail-closed CAD outcome.
- `SKIP_HEAVY_DOMAIN_RAMPS=1` used for this pressure run; full 4/8 mixed matrix remains evidenced by `20260811T180527Z`.

## Explicit non-claims

Does not prove enterprise ACL, internet-scale QPS, SLA, answer correctness, GPU-OS watermark ladder, or page-level preemption. Physical HBM/NVML = UNAVAILABLE.

## How to re-run

```bash
# Prove Spark ledger moves first
bash ops/h200-multidomain-128gb-stress.sh --prove-plane

# Pressure validation (default SPARK_PRESSURE_CONCURRENCY=128)
SKIP_HEAVY_DOMAIN_RAMPS=1 bash ops/h200-multidomain-128gb-stress.sh --pressure

# Full domain matrix + pressure
bash ops/h200-multidomain-128gb-stress.sh
```
