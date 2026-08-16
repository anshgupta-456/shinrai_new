# Shinrai 128GB Unified-Memory Stress Acceptance

- Run UTC: `20260811T190350Z`
- Mode: `pressure` intensity=`HEAVY`
- Overall: **CONDITIONAL GO**
- Multi-domain concurrency: **PASS**
- Spark memory management: **CONDITIONAL**
- Accounting integrity: **CONDITIONAL**

## 1. Hardware

```
Nominal capacity:     128.0 GB
Actual MemTotal:      15.352 GiB (16483872768 bytes)
Actual usable:        2.521 GiB available at start
Swap:                 {'SwapTotal': 20840697856, 'SwapFree': 18102218752}
```

Discrepancy note: Nominal marketing/physical ceiling=128.0 GB; host MemTotal=15.352 GiB (provenance=PSUTIL; MEASUREMENT_HOST_IS_CLIENT=True — laptop RAM ≠ H200 HBM); Spark resources.spark_managed_capacity_bytes=144000000000 (144.0 GB decimal, provenance=CONFIGURED); budget.total_device_bytes=150754820096 (150.755 GB decimal). Live cutover uses TOTAL_DEVICE_BYTES≈144–150.7e9 (H200 measured HBM − CUDA/reserve carve), not the base.toml 112e9 DGX default. physical_hbm_bytes=UNAVAILABLE (never invented). KV pool ceiling live=90e9 bytes; genius KV ≈ 13440 B/tok + 125829120 B/seq.

## 2. Spark

```
Configured capacity:  144.0 GB (144000000000 bytes)
Peak accounted usage: 15.375 GB (15374994144 bytes outstanding)
Minimum headroom:     129.38 GB
Peak KV:              9.694 GB (9694471680 bytes); peak kv_util=0.108 budget_util=0.106
Peak weights:         0 (start) — see accounting notes
Host pressure warn:   False (client=True, enforce_stop=False)
```

## 3. Actual observed memory

```
Peak host used:           13.983 GiB
Peak relevant process RSS:3.979 GiB
Physical HBM:             UNAVAILABLE
```

## 4. Pressure boundaries

- **75%** EXPECTED: stop speculative caching / defragment
  - OBSERVED: NOT_REACHED
  - RESULT: NOT_REACHED
- **85%** EXPECTED: demote warm candidates / refuse long-context
  - OBSERVED: NOT_REACHED
  - RESULT: NOT_REACHED
- **93%** EXPECTED: preempt lowest-priority sequence
  - OBSERVED: NOT_REACHED
  - RESULT: NOT_REACHED
- **97%** EXPECTED: hard shed RESOURCE_EXHAUSTED
  - OBSERVED: NOT_REACHED
  - RESULT: NOT_REACHED

## 5. Queue

```
First queue: None
Queue events recorded: 3
```

## 6. Admission

```
First rejection: None
RESOURCE_EXHAUSTED: NO
Admission events: 0
```

## 7. Preemption

```
Preemption observed: NOT IMPLEMENTED
Victims: 0
Successful resume: n/a (page preemption not implemented in live Spark)
Failed resume: n/a
```

## 8. Accounting integrity

```
Spark ledger delta/peak: 15374994144 / 15374994144 bytes
Observed host delta:     1238118400 bytes
Observed RSS delta:      782684160 bytes
Divergence:              False
```
- RESOURCE-MANAGEMENT-ENFORCEMENT GAP: models ready but weights_committed_bytes=0 (remote engine weights not reflected on control-plane ledger)

## 9. Domain impact

- factory: baseline_p95=66598ms mixed_2+2+2_p95=13809ms (-79%)

## 10. Fairness

```
{
  "corporate": {
    "share_submitted": 0.333,
    "share_accepted": 0.923,
    "share_rejected": 0.0,
    "avg_terminal_ms": 994.0540000008276
  },
  "education": {
    "share_submitted": 0.333,
    "share_accepted": 0.923,
    "share_rejected": 0.0,
    "avg_terminal_ms": 1113.8739769219403
  },
  "factory": {
    "share_submitted": 0.333,
    "share_accepted": 1.0,
    "share_rejected": 0.0,
    "avg_terminal_ms": 16603.318253847716
  }
}
```

## 11. Recovery

```
{
  "name": "recovery-after-burst",
  "peak_outstanding_bytes": 15374994144,
  "drained": true,
  "drain_s": 9.95,
  "probe_admission": "ACCEPTED",
  "probe_taxonomy": "SUCCESS",
  "after_outstanding_bytes": 135398400,
  "isolation_ok": true,
  "protective_admission_seen": false,
  "admissions": [
    "ACCEPTED"
  ],
  "corp_n": 0,
  "edu_n": 0,
  "fac_n": 0,
  "spark_n": 1,
  "corporate": {
    "submitted": 0,
    "accepted": 0,
    "queued": 0,
    "rejected": 0,
    "failed": 0,
    "timeout": 0,
    "completed": 0,
    "needs_clarify": 0,
    "resource_exhausted": 0,
    "admission_rejected": 0,
    "tenant_throttled": 0,
    "p50_terminal_ms": null,
    "p95_terminal_ms": null,
    "max_terminal_ms": null,
    "p50_queue_ms": null,
    "p95_queue_ms": null,
    "taxonomies": []
  },
  "education": {
    "submitted": 0,
    "accepted": 0,
    "queued": 0,
    "rejected": 0,
    "failed": 0,
    "timeout": 0,
    "completed": 0,
    "needs_clarify": 0,
    "resource_exhausted": 0,
    "admission_rejected": 0,
    "tenant_throttled": 0,
    "p50_terminal_ms": null,
    "p95_terminal_ms": null,
    "max_terminal_ms": null,
    "p50_queue_ms": null,
    "p95_queue_ms": null,
    "taxonomies": []
  },
  "factory": {
    "submitted": 0,
    "accepted": 0,
    "queued": 0,
    "rejected": 0,
    "failed": 0,
    "timeout": 0,
    "completed": 0,
    "needs_clarify": 0,
    "resource_exhausted": 0,
    "admission_rejected": 0,
    "tenant_throttled": 0,
    "p50_terminal_ms": null,
    "p95_terminal_ms": null,
    "max_terminal_ms": null,
    "p50_queue_ms": null,
    "p95_queue_ms": null,
    "taxonomies": []
  },
  "spark": {
    "submitted": 1,
    "accepted": 1,
    "queued": 0,
    "rejected": 0,
    "failed": 0,
    "timeout": 0,
    "completed": 1,
    "needs_clarify": 0,
    "resource_exhausted": 0,
    "admission_rejected": 0,
    "tenant_throttled": 0,
    "p50_terminal_ms": 2052.8163999988465,
    "p95_terminal_ms": 2052.8163999988465,
    "max_terminal_ms": 2052.8163999988465,
    "p50_queue_ms": null,
    "p95_queue_ms": null,
    "taxonomies": [
      "SUCCESS"
    ]
  }
}
```

## 12. Isolation

- Cross-tenant: **PASS**
- Cross-product: **PASS**

## 13. Final capacity

```
Safe Corporate concurrency: 2
Safe Education concurrency: 2
Safe Factory concurrency:   2
Safe mixed profile:         2+2+2
First contention / queue:   None
First admission rejection:  None
Max measured Spark usage:   15.375 GB outstanding
Max measured physical host: 13.983 GiB
```

## Non-claims

Does not prove enterprise ACL, internet-scale QPS, SLA, or answer correctness.
GPU-OS 75/85/93/97 watermark ladder is architectural; live code uses PRESSURE_RATIO=0.9 readiness only.
Page-level KV preemption is NOT IMPLEMENTED.
