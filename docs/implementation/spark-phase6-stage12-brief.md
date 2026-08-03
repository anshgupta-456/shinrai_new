---
title: Phase 6 Stage 12 — hardening soak + chaos brief
description: Executable brief for 200 open/close RSS soak, chaos, fleet telemetry, minimum spec.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 12 — Hardening soak + chaos

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §1.5 · §25 · §29 |
| Code | `projects/shinrai/desktop/stage12/` |
| Venue | **Laptop/desktop** |
| Gate | 200 open/close cycles return to baseline RSS |
| Evidence | `stage12/results/stage12-gate-win32-2026-08-03.json` (**16/16**) |

## Delivered

- Soak: 200 workspace open/close cycles (pool of 5); RSS returned to baseline (Δ ~2 MB)
- Memory pressure ladder 70% / 85% / 95%
- Chaos: dirty close recovery · derived index rebuildable · mid-open handle close
- Fleet telemetry allowlist (content-free)
- **Minimum spec published:** [spark-desktop-minimum-spec](spark-desktop-minimum-spec.md) — 4c / 8 GB / 10 GB free

## Measured (win32)

| Metric | Value |
|---|---|
| Cycles | 200 / 200, 0 errors |
| Baseline RSS | ~58 MB |
| After soak RSS | ~60 MB |
| Δ | ~2.1 MB (within slack) |

## Run

```bash
cd projects/shinrai/desktop/stage12
npm install
npm run gate
```
