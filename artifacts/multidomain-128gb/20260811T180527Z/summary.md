# Shinrai 128GB Multi-Domain Stress — Summary

- Run UTC: `20260811T180527Z`
- Mode: `full`
- Verdict: **PASS**

## A. Physical capacity
- Physical ceiling: **128.0 GB**
- Peak observed host memory used: **13.696 GB** (provenance=PSUTIL)
- Distance from physical ceiling: **114.304 GB**

## B. Spark runtime boundary
- Configured Spark runtime budget: **134.11 GB**
- Peak Spark usage (managed − headroom): **0.0 GB**
- Minimum observed headroom: **134.782 GB**
- physical_hbm provenance: `None` / `{'value': None, 'provenance': 'UNAVAILABLE'}`

## C. Queue boundary
- First observed queueing phase: `None`

## D. Admission boundary
- First protective admission / rejection phase: `None`

## E. Domain impact
- `baseline-corporate`: corp={'submitted': 1, 'accepted': 1, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 1, 'needs_clarify': 0, 'p50_terminal_ms': 531.0074000008171, 'p95_terminal_ms': 531.0074000008171, 'max_terminal_ms': 531.0074000008171, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} edu={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None} fac={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `baseline-education`: corp={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None} edu={'submitted': 1, 'accepted': 1, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 1, 'needs_clarify': 0, 'p50_terminal_ms': 342.45219999866094, 'p95_terminal_ms': 342.45219999866094, 'max_terminal_ms': 342.45219999866094, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} fac={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `baseline-factory`: corp={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None} edu={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None} fac={'submitted': 1, 'accepted': 1, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 1, 'needs_clarify': 1, 'p50_terminal_ms': 6208.973100001458, 'p95_terminal_ms': 6208.973100001458, 'max_terminal_ms': 6208.973100001458, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `pairwise-corp-edu`: corp={'submitted': 2, 'accepted': 2, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 2, 'needs_clarify': 0, 'p50_terminal_ms': 648.9699000012479, 'p95_terminal_ms': 721.638600006554, 'max_terminal_ms': 729.7129000071436, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} edu={'submitted': 2, 'accepted': 2, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 2, 'needs_clarify': 0, 'p50_terminal_ms': 738.4676000074251, 'p95_terminal_ms': 738.4744400071213, 'max_terminal_ms': 738.4752000070876, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} fac={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `pairwise-corp-fac`: corp={'submitted': 2, 'accepted': 2, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 2, 'needs_clarify': 0, 'p50_terminal_ms': 303.21795000782004, 'p95_terminal_ms': 318.17644501352333, 'max_terminal_ms': 319.83850001415703, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} edu={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None} fac={'submitted': 2, 'accepted': 2, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 2, 'needs_clarify': 2, 'p50_terminal_ms': 7538.614149998466, 'p95_terminal_ms': 8445.442224990256, 'max_terminal_ms': 8546.200899989344, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `pairwise-edu-fac`: corp={'submitted': 0, 'accepted': 0, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 0, 'needs_clarify': 0, 'p50_terminal_ms': None, 'p95_terminal_ms': None, 'max_terminal_ms': None, 'p50_queue_ms': None, 'p95_queue_ms': None} edu={'submitted': 2, 'accepted': 2, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 2, 'needs_clarify': 0, 'p50_terminal_ms': 434.5957500045188, 'p95_terminal_ms': 445.51981500844704, 'max_terminal_ms': 446.7336000088835, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} fac={'submitted': 2, 'accepted': 2, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 2, 'needs_clarify': 2, 'p50_terminal_ms': 7620.04529999831, 'p95_terminal_ms': 8531.958689998282, 'max_terminal_ms': 8633.28239999828, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `mixed-2-2-2`: corp={'submitted': 2, 'accepted': 2, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 2, 'needs_clarify': 0, 'p50_terminal_ms': 601.4817000032053, 'p95_terminal_ms': 603.4182299954409, 'max_terminal_ms': 603.6333999945782, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} edu={'submitted': 2, 'accepted': 2, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 2, 'needs_clarify': 0, 'p50_terminal_ms': 610.724250007479, 'p95_terminal_ms': 613.7355150109215, 'max_terminal_ms': 614.070100011304, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} fac={'submitted': 2, 'accepted': 2, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 2, 'needs_clarify': 2, 'p50_terminal_ms': 7621.9087000063155, 'p95_terminal_ms': 8524.15654000506, 'max_terminal_ms': 8624.406300004921, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `mixed-4-4-4`: corp={'submitted': 4, 'accepted': 4, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 4, 'needs_clarify': 0, 'p50_terminal_ms': 788.8664499987499, 'p95_terminal_ms': 794.7093049951945, 'max_terminal_ms': 795.4675999935716, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} edu={'submitted': 4, 'accepted': 4, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 4, 'needs_clarify': 0, 'p50_terminal_ms': 820.4033500005607, 'p95_terminal_ms': 826.7635650008742, 'max_terminal_ms': 827.337599999737, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} fac={'submitted': 4, 'accepted': 4, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 4, 'needs_clarify': 4, 'p50_terminal_ms': 10237.506149998808, 'p95_terminal_ms': 13024.86461000808, 'max_terminal_ms': 13332.296300010057, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `mixed-4-4-8`: corp={'submitted': 4, 'accepted': 4, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 4, 'needs_clarify': 0, 'p50_terminal_ms': 1135.5420000109007, 'p95_terminal_ms': 1146.3865600024292, 'max_terminal_ms': 1146.4177000016207, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} edu={'submitted': 4, 'accepted': 4, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 4, 'needs_clarify': 0, 'p50_terminal_ms': 1146.4702499943087, 'p95_terminal_ms': 1182.7287349959079, 'max_terminal_ms': 1187.8855999966618, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} fac={'submitted': 8, 'accepted': 8, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 8, 'needs_clarify': 8, 'p50_terminal_ms': 19919.400150007277, 'p95_terminal_ms': 26144.862615005695, 'max_terminal_ms': 26765.835099999094, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `mixed-8-4-4`: corp={'submitted': 8, 'accepted': 8, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 8, 'needs_clarify': 0, 'p50_terminal_ms': 1323.7473999979557, 'p95_terminal_ms': 1505.2382450114237, 'max_terminal_ms': 1519.9856000108412, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} edu={'submitted': 4, 'accepted': 4, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 4, 'needs_clarify': 0, 'p50_terminal_ms': 1469.5484499898157, 'p95_terminal_ms': 1495.2080000031856, 'max_terminal_ms': 1496.1080000066431, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} fac={'submitted': 4, 'accepted': 4, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 4, 'needs_clarify': 4, 'p50_terminal_ms': 9857.304249992012, 'p95_terminal_ms': 12821.087364987034, 'max_terminal_ms': 13166.988399985712, 'p50_queue_ms': None, 'p95_queue_ms': None}
- `mixed-4-8-4`: corp={'submitted': 4, 'accepted': 4, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 4, 'needs_clarify': 0, 'p50_terminal_ms': 1295.910199994978, 'p95_terminal_ms': 1342.2114250046434, 'max_terminal_ms': 1346.1031000042567, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} edu={'submitted': 8, 'accepted': 8, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 8, 'needs_clarify': 0, 'p50_terminal_ms': 1372.948299991549, 'p95_terminal_ms': 1429.1471849952359, 'max_terminal_ms': 1431.303499994101, 'p50_queue_ms': 0.0, 'p95_queue_ms': 0.0} fac={'submitted': 4, 'accepted': 4, 'queued': 0, 'rejected': 0, 'failed': 0, 'timeout': 0, 'completed': 4, 'needs_clarify': 4, 'p50_terminal_ms': 9952.178450002975, 'p95_terminal_ms': 12672.693694991904, 'max_terminal_ms': 12975.863899991964, 'p50_queue_ms': None, 'p95_queue_ms': None}

## F. Fairness / starvation (measured)
- corporate: baseline_p95=531ms mixed_2+2+2_p95=603ms (+14%)
- education: baseline_p95=342ms mixed_2+2+2_p95=614ms (+79%)
- factory: baseline_p95=6209ms mixed_2+2+2_p95=8524ms (+37%)

## G. Isolation
- Cross-tenant: **PASS**
- Cross-product: **PASS**

## Capacity conclusion

```
SAFE MIXED CAPACITY
Corporate: 8 concurrent users
Education: 8 concurrent users
Factory: 8 concurrent jobs
Maximum safe mixed profile: 4+8+4
First queueing: None
First admission protection: None
OOM observed: False
Pinned disruption: False
```

## Non-claims

This run does **not** prove enterprise ACL, internet-scale QPS, SLA, or answer correctness.
It measures multi-domain resource/job management under contention on this appliance.
