# Shinrai 128GB Unified-Memory Stress Acceptance

- Run UTC: `20260811T183336Z`
- Mode: `pressure` intensity=`HEAVY`
- Overall: **CONDITIONAL GO**
- Multi-domain concurrency: **PASS**
- Spark memory management: **PASS**
- Accounting integrity: **CONDITIONAL**

## 1. Hardware

```
Nominal capacity:     128.0 GB
Actual MemTotal:      15.352 GiB (16483872768 bytes)
Actual usable:        1.757 GiB available at start
Swap:                 {'SwapTotal': 20840697856, 'SwapFree': 18157039616}
```

Discrepancy note: Nominal marketing/physical ceiling=128.0 GB; host MemTotal=15.352 GiB (provenance=PSUTIL); Spark spark_managed_capacity_bytes=144000000000 (144.0 GB decimal) provenance=CONFIGURED. Live cutover uses TOTAL_DEVICE_BYTES≈144e9 (H200 comment: measured HBM − CUDA carve), not the base.toml 112e9 DGX default. physical_hbm_bytes=UNAVAILABLE (never invented).

## 2. Spark

```
Configured capacity:  144.0 GB (144000000000 bytes)
Peak accounted usage: 8.273 GB (8272829664 bytes outstanding)
Minimum headroom:     136.482 GB
Peak KV:              2.592 GB (2592307200 bytes)
Peak weights:         0 (start) — see accounting notes
```

## 3. Actual observed memory

```
Peak host used:           13.672 GiB
Peak relevant process RSS:4.213 GiB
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
Queue events recorded: 0
```

## 6. Admission

```
First rejection: spark-wave-heavy-n16
RESOURCE_EXHAUSTED: NO
Admission events: 18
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
Spark ledger delta/peak: 8272829664 / 8272829664 bytes
Observed host delta:     82702336 bytes
Observed RSS delta:      17809408 bytes
Divergence:              False
```
- RESOURCE-MANAGEMENT-ENFORCEMENT GAP: models ready but weights_committed_bytes=0 (remote engine weights not reflected on control-plane ledger)

## 9. Domain impact

- factory: baseline_p95=180000ms mixed_2+2+2_p95=7454ms (-96%)

## 10. Fairness

```
{
  "corporate": {
    "share_submitted": 0.333,
    "share_accepted": 0.98,
    "share_rejected": 0.0,
    "avg_terminal_ms": 4248.718879590101
  },
  "education": {
    "share_submitted": 0.333,
    "share_accepted": 0.98,
    "share_rejected": 0.0,
    "avg_terminal_ms": 920.6416938763957
  },
  "factory": {
    "share_submitted": 0.333,
    "share_accepted": 0.98,
    "share_rejected": 0.0,
    "avg_terminal_ms": 16559.56802857156
  }
}
```

## 11. Recovery

```
{
  "name": "recovery-after-burst",
  "peak_outstanding_bytes": 8272829664,
  "drained": true,
  "drain_s": 12.19,
  "probe_admission": "ACCEPTED",
  "probe_taxonomy": "SUCCESS",
  "after_outstanding_bytes": 0,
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
    "p50_terminal_ms": 1639.3934000079753,
    "p95_terminal_ms": 1639.3934000079753,
    "max_terminal_ms": 1639.3934000079753,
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
Safe Corporate concurrency: 8
Safe Education concurrency: 8
Safe Factory concurrency:   8
Safe mixed profile:         4+4+8
First contention / queue:   None
First admission rejection:  spark-wave-heavy-n16
Max measured Spark usage:   8.273 GB outstanding
Max measured physical host: 13.672 GiB
```

## Non-claims

Does not prove enterprise ACL, internet-scale QPS, SLA, or answer correctness.
GPU-OS 75/85/93/97 watermark ladder is architectural; live code uses PRESSURE_RATIO=0.9 readiness only.
Page-level KV preemption is NOT IMPLEMENTED.
