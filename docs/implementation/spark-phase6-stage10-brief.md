---
title: Phase 6 Stage 10 — plugins brief
description: Executable brief for plugin runtime — malicious plugin cannot escape, exfiltrate, or hang.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 10 — Plugins

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §13 · §29 |
| Code | `projects/shinrai/desktop/stage10/` |
| Venue | **Laptop/desktop** |
| Gate | A malicious test plugin fails to escape, exfiltrate, or hang |
| Evidence | `stage10/results/stage10-gate-win32-2026-08-03.json` (**21/21**) |

## Delivered

- Two tiers: **compute** (WASM-shaped vm host · fuel/mem/timeout · no WASI) · **integration** (Core-mediated allowlists)
- Manifest: content-addressed bundle dir = sha256 · publisher signature · exact `net.fetch` hosts (no wildcards)
- Capabilities as handles — workspace-scoped, revoked on close; **no credentials**
- Lifecycle: consent → install → load → strikes (3 → auto-disable) → uninstall purges data
- Capability widening requires re-approval with diff

## Malicious proofs

| Attack | Result |
|---|---|
| `require('fs')` escape | `escape_blocked` |
| Infinite loop hang | `timeout_exceeded` |
| Fuel exhaustion | `fuel_exceeded` |
| `net.fetch` to non-allowlisted host | `egress_denied` |
| Read outside granted root | `path_escape` |

## Run

```bash
cd projects/shinrai/desktop/stage10
npm install
npm run gate
```
