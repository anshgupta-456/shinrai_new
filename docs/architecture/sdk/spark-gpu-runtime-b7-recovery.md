---
title: Spark GPU Runtime — B7 Recovery
description: Engine LOST → residency reset → flag-gated recover_residents.
date: 2026-08-08
status: IMPLEMENTED (flag-gated)
---

# Spark GPU Runtime — B7 Recovery

> **Status:** **IMPLEMENTED** under `reload_on_engine_recover` (default **true**)  
> **In-flight inference auto-resume:** **NOT IMPLEMENTED** (by design / WR sticky law)

## Sequence

1. `EngineSupervisor` detects LOST → bounded restart
2. `on_engine_lost`: `ModelManager.note_engine_lost()`  
   - Snapshots READY + recoverable digests  
   - `READY → DRAINING → ABSENT` (never illegal READY→ABSENT)  
   - Clears handles / inflight  
   - Then plugin registry clear + fail open completions
3. After restart reaches device_ready: `recover_residents()`  
   - Re-scan registry  
   - `_enable_locked` per pending digest  
   - Metric `spark_engine_recover_reloads_total{outcome=ready|failed}`

## Flag

- Settings: `models.reload_on_engine_recover`  
- Env: `SPARK_MODELS__RELOAD_ON_ENGINE_RECOVER=0` to disable

## Manual escape hatch

`ops/h200-spark-reenable-aliases.sh` — still valid for cold boot, flag-off, or partial failure.
