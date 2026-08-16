---
title: Phase 6 Stage 11 — offline / sync / update / telemetry brief
description: Executable brief for offline capability table CI + sync/update/telemetry.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 11 — Offline / sync / update / telemetry

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §18 · §21.3 · §22 · §23 · §29 |
| Code | `projects/shinrai/desktop/stage11/` |
| Venue | **Laptop/desktop** |
| Gate | Offline capability table passes as a CI scenario |
| Evidence | `stage11/results/stage11-gate-win32-2026-08-03.json` (**47/47**) |

## Delivered

- §18 capability table (11 rows) asserted in CI
- Reachability = Spark health probe (Wi-Fi alone insufficient)
- Feature degrade (never full-app error); ingest/workflows queue and resume
- Sync manager: 180s base, battery/metered slowdown, auth hard-backoff + reconnect affordance; no device↔device v1
- Update manager: staged · schema hold · never mid-session · crash rollback · protocol skew
- Telemetry: allowlisted aggregates only · unknown keys dropped · enterprise default off · inspectable payload

## Run

```bash
cd projects/shinrai/desktop/stage11
npm install
npm run gate
```
