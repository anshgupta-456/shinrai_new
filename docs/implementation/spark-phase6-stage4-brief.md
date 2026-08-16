---
title: Phase 6 Stage 4 — documents / ingest / watcher brief
description: Executable brief for blob store, F5 job leases, checkpointed ingest, watcher.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 4 — documents, ingest, watcher, F5 leases

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §6 · §7 · §29 |
| F5 | [feasibility F5](../architecture/implementation-feasibility-review-2026-07-26.md#f5-job-leases-without-fencing-tokens) |
| Code | `projects/shinrai/desktop/stage4/` |
| Venue | **Laptop/desktop** (Spark extract/embed remain stubs — real OCR stays server-side) |
| Gate | Ingest **2000 pages**, **three kills** mid-run, finish correct |
| Evidence | `stage4/results/stage4-gate-win32-2026-08-03.json` (**18/18**) |

## Delivered

- Content-addressed blob store (`blobs/sha256/ab/cd/…`) with AEAD `HKDF(WDK,"blob:"+hash)`
- Durable jobs + monotonic **fence** — stale fence writes rejected (`STALE_FENCE`)
- Document state machine through `partially_ready` → `ready`
- Checkpointed local extract stub (page-by-page); Spark OCR not on the laptop path
- Watcher: debounce hints + reconcile on `(path, mtime, size)`; ignore rules are path-segment safe

## Measured (win32)

| Metric | Value |
|---|---|
| Pages | 2000 |
| Kills | 3 (pages 400 / 900 / 1400) |
| Final chunks | 2000 |
| Elapsed | ~5 s |

## Run

```bash
cd projects/shinrai/desktop/stage4
npm install
npm run gate
```
