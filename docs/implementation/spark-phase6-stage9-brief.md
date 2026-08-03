---
title: Phase 6 Stage 9 — MCP broker + local servers brief
description: Executable brief for desktop MCP broker, eight local servers, policy/caps/pins.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 9 — MCP broker + eight local servers

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §14 · §29 |
| Code | `projects/shinrai/desktop/stage9/` |
| Venue | **Laptop/desktop** (no Spark required) |
| Gate | Policy denial · 256 KiB size caps · description-pin revocation |
| Evidence | `stage9/results/stage9-gate-win32-2026-08-03.json` (**33/33**) |

## Delivered

- Broker sole dispatch path (agent never talks to servers directly)
- Eight local servers: filesystem · workspace · git · retrieval · context · calendar · email · plugin-bridge
- Policy: disabled / ungranted root / git write / email mutate / cross-workspace
- Result cap 256 KiB + visible truncation marker + UNTRUSTED fence
- Description pin at approval; hash change → revoke + diff; reconnect re-verify
- Idempotent retry (`idem_key`); session dies with workspace; audit rows

## Run

```bash
cd projects/shinrai/desktop/stage9
npm install
npm run gate
```
