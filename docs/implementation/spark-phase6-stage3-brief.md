---
title: Phase 6 Stage 3 — process model brief
description: Executable brief for Main/Core IPC, single-instance lock, cold start, kill recovery, F9 local arbiter.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 3 — process model + F9 desktop arbiter half

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §2 · §17 · §20 · §24 · §29 |
| F9 | [feasibility F9](../architecture/implementation-feasibility-review-2026-07-26.md#f9-there-are-five-schedulers-and-no-final-authority) — desktop = local only |
| Code | `projects/shinrai/desktop/stage3/` |
| Venue | **Laptop/desktop** (not H200/Spark) |
| Gate | Cold start **&lt;500 ms**; forced-kill recovery **&lt;800 ms** |
| Evidence | `stage3/results/stage3-gate-win32-2026-08-03.json` (**17/17**) |

## Delivered

- Main `Supervisor` — single-instance lock, forks Core, typed IPC client (no user-data logic)
- Core child — bootstrap, workspace open/close with shutdown markers + journal replay
- Typed IPC schema v1 (`req` / `res` / `event` / `cancel`) with version + method validation
- Clean-shutdown marker written **last**; missing/false → Recovering
- `LocalArbiter` (F9 half) — P0–P4 local CPU/disk only; **never** admits `gpu` / `spark` / remote embed
- Gate uses `SHINRAI_DEVICE_KEY_PLAIN=1` so cold-start measures the process model (DPAPI/PowerShell remains Stage 1 interim install path, not the §24.1 40 ms key budget)

## Measured (win32 laptop)

| Metric | Value | Budget |
|---|---:|---:|
| Interactive cold start | ~245 ms | &lt;500 ms |
| Forced-kill recovery open | ~417 ms | &lt;800 ms |

## Run

```bash
cd projects/shinrai/desktop/stage3
npm install
npm run gate
```
