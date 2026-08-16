---
title: Phase 6 Stage 1 — storage foundation brief
description: Executable brief for Stage 1 directory layout, stores, migration, backup/restore.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 1 — storage foundation

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §3 · §5.4–5.5 · §21.1 · §29 |
| Code | `projects/shinrai/desktop/stage1/` |
| Venue | **Laptop/desktop** (not H200/Spark) |
| Gate | Restore backup → **new** workspace id + invariants |
| Evidence | `stage1/results/stage1-gate-win32-2026-08-03.json` |

## Delivered

- Platform data root (`%LOCALAPPDATA%\SHINRAI` / override `SHINRAI_DATA_ROOT`)
- Device bootstrap (`device.json`, DPAPI-wrapped device key on win32)
- Workspace ULID dirs + `workspace.json` + three stores (catalog SQLCipher · index · cache)
- Forward-only migrations with `VACUUM INTO` snapshot + refuse newer schema
- Precious-only backup + restore into new id (derived stores rebuilt empty)
- AEAD envelope on catalog snapshot (`HKDF(WDK,"backup-v1")`)

## Hard-won (carried into Stage 2)

Node 22 `crypto.hkdfSync` returns `ArrayBuffer`. Always wrap with `Buffer.from(...)` before hex/encoding — otherwise all workspaces get the same catalog passphrase.
