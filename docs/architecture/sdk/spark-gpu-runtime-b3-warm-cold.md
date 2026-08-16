---
title: Spark GPU Runtime — B3 Warm/Cold
description: Residency tiers, InflightTracker wiring, eviction honesty.
date: 2026-08-08
status: IMPLEMENTED (inflight wired); watermarks FUTURE
---

# Spark GPU Runtime — B3 Warm/Cold

> **Status:** **IMPLEMENTED** for PINNED/WARM/COLD policy + inflight-aware eviction  
> **Watermarks 75/85/93/97:** **FUTURE / DESIGNED ONLY** — do not claim

## Implemented

- `ResidencyPolicy.should_evict` — PINNED never; WARM after idle timeout; COLD when idle; **refuses while `inflight_count > 0`**
- `InflightTracker.enter/leave` called from `SchedulerLoop` dispatch / `_wrap_stream` finally
- Gauge `spark_plugins_inflight_requests` updated on enter/leave
- B1 genius/embed/rerank remain PINNED (eviction inert for those)

## Not implemented (honest)

| Item | Tag |
|------|-----|
| GPU-OS watermark ladder 75/85/93/97 | **FUTURE** — only `PRESSURE_RATIO=0.9` in budget today |
| Fake pressure tiers for dashboards | Forbidden |

## Root cause closed

Eviction previously always saw `inflight_count=0` because enter/leave were never called from the scheduler. Idle age and warm/cold decisions were wrong for non-PINNED models.
