# Shinrai 128GB Multi-Domain Stress — Summary

- Run UTC: `20260811T180346Z`
- Mode: `dry-run`
- Verdict: **CONDITIONAL GO**

## A. Physical capacity
- Physical ceiling: **128.0 GB**
- Peak observed host memory used: **13.621 GB** (provenance=PSUTIL)
- Distance from physical ceiling: **114.379 GB**

## B. Spark runtime boundary
- Configured Spark runtime budget: **134.11 GB**
- Peak Spark usage (managed − headroom): **-0.703 GB**
- Minimum observed headroom: **134.813 GB**
- physical_hbm provenance: `None` / `{'value': None, 'provenance': 'UNAVAILABLE'}`

## C. Queue boundary
- First observed queueing phase: `None`

## D. Admission boundary
- First protective admission / rejection phase: `None`

## E. Domain impact
- `baseline-corporate`: corp={'submitted': 1, 'accepted': 1, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 1, 'needs_clarify': 0, 'p50_terminal_ms': 599.5296000037342, 'p95_terminal_ms': 599.5296000037342, 'max_terminal_ms': 599.5296000037342, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} edu={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None} fac={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `baseline-education`: corp={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None} edu={'submitted': 1, 'accepted': 1, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 1, 'needs_clarify': 0, 'p50_terminal_ms': 481.69899999629706, 'p95_terminal_ms': 481.69899999629706, 'max_terminal_ms': 481.69899999629706, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} fac={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `baseline-factory`: corp={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None} edu={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None} fac={'submitted': 1, 'accepted': 1, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 1, 'needs_clarify': 1, 'p50_terminal_ms': 6259.743500006152, 'p95_terminal_ms': 6259.743500006152, 'max_terminal_ms': 6259.743500006152, 'p50_queue_ms': None, 'p95_queue_ms': None}

## F. Fairness / starvation (measured)
- (insufficient samples)

## G. Isolation
- Cross-tenant: **PASS**
- Cross-product: **PASS**

## Capacity conclusion

```
SAFE MIXED CAPACITY
Corporate: None concurrent users
Education: None concurrent users
Factory: None concurrent jobs
Maximum safe mixed profile: None
First queueing: None
First admission protection: None
OOM observed: False
Pinned disruption: False
```

## Non-claims

This run does **not** prove enterprise ACL, internet-scale QPS, SLA, or answer correctness.
It measures multi-domain resource/job management under contention on this appliance.
