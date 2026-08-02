---
title: Phase 2 M0-b — HARDWARE-BLOCKED (DGX Spark / arm64 / sm_121)
description: >-
  Status and runbook for the only Phase 0/2 leftover that cannot close without DGX Spark
  hardware. H200 path is complete; M0-b remains empirical and blocked in this environment.
date: 2026-08-02
last_updated: 2026-08-02
---

# M0-b — HARDWARE-BLOCKED

| Field | Value |
|---|---|
| Milestone | Phase 0 / Phase 2 **M0-b** — arm64 + Blackwell `sm_121` empirical |
| Status | **HARDWARE-BLOCKED** (2026-08-02) |
| Why blocked | No DGX Spark / GB10 / `sm_121` host available in the implementing environment |
| H200 substitute | Phase 2 + Phase 3 exit gates **closed** on H200 (`sm_90`) — not a substitute for M0-b answers |

---

## What M0-b must answer (from Phase 0 / GPU OS P0)

Reproduce on **real DGX Spark** hardware; do not invent numbers from H200:

1. arm64 image builds and loads the selected engine
2. `sm_121` PTX / JIT behaviour (throughput on the **second** call after JIT)
3. Sustained TFLOPS / memory bandwidth vs the budget assumptions
4. Unified-memory coherence behaviour that H200 discrete GPU does not exercise
5. Q1–Q5 from [`spark-p0-spike.md`](../architecture/spark-p0-spike.md) with evidence

---

## Runbook (when hardware appears)

```bash
# On the DGX Spark host, from projects/spark:
# 1. Build arm64 engine image / native llama-server for the box
# 2. Point SPARKGATE_* at local GGUFs
# 3. Run Phase 0 spike probes + Phase 2 hardware gates
# 4. Record answers in spark-p0-spike.md (fill the empty evidence table)
# 5. Update spark-phase2-baseline and foundation checklist M0-b → Done
```

Until those evidence cells are filled, **M0-b stays open**. Do not mark it done from H200 results.

---

## Explicit non-claims

- Closing Phase 3 OADs does **not** close M0-b
- Shipping on H200 does **not** prove DGX Spark / `sm_121`
- SIL / Phase 4 must not assume M0-b is done

## Related

- [P0 spike](../architecture/spark-p0-spike.md)
- [Phase 2 baseline](../architecture/spark-phase2-baseline-2026-07-29.md)
- [OAD closure](spark-phase3-oad-closure-2026-08-02.md)
