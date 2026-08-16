---
title: Phase 6 Stage 2 — workspace runtime brief
description: Executable brief for WorkspaceManager, handle API, lifecycle, isolation gate.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 2 — workspace runtime

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §4 · §4.2–4.4 · §29 |
| Code | `projects/shinrai/desktop/stage2/` (imports Stage 1 stores) |
| Venue | **Laptop/desktop** (not H200/Spark) |
| Gate | Cross-workspace isolation mutations — each layer neutered in turn |
| Evidence | `stage2/results/stage2-gate-win32-2026-08-03.json` (**18/18**) |

## Delivered

- Opaque `WorkspaceHandle` — Core APIs refuse string workspace ids / ambient “current”
- `WorkspaceManager` — sole open/close owner; max 3 open; one active; LRU eviction
- Path-bound index worker capability (`PATH_ESCAPE` blocked)
- Crypto isolation: per-workspace WDK (HKDF salt = workspace id) + `Buffer.from(hkdfSync…)` so catalog passphrases differ
- Edu⟂Corp product flags on handles; separate filesystem dirs
- Closed handle unusable; WDK zeroized on close

## Hard-won (gate)

Node 22 `crypto.hkdfSync` returns `ArrayBuffer`. Calling `.toString("hex")` on it yields `"[object ArrayBuffer]"` for every workspace → identical SQLCipher passphrases and a false “cross-read”. Fix: always `Buffer.from(hkdfSync(...))` in Stage 1 `keys.js` / WDK mint.

## Run

```bash
cd projects/shinrai/desktop/stage2
npm install
npm run gate
```
