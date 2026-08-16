---
title: Phase 6 Stage 5 — index + retrieval brief
description: Executable brief for Sudachi wakati, FTS5 BM25, dense tiers, RRF fusion.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 5 — index + retrieval

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §8 · §9 · §29 |
| Code | `projects/shinrai/desktop/stage5/` |
| Venue | **Laptop/desktop** (Spark embed/rerank still remote; Stage 5 proves local path) |
| Gate | Sudachi = Stage 0 golden; hybrid retrieval; 500k binary scan &lt;20 ms |
| Evidence | `stage5/results/stage5-gate-win32-2026-08-03.json` (**12/12**) |

## Delivered

- Sudachi **mode C** via Stage 0 venv (`sudachi_cli.py`) — byte-parity with `stage0/fixtures/ja_tokens.jsonl`
- FTS5 over `wakati` shadow column + BM25
- Dense tiers (int8 + binary threshold) with lexical hash-embed stand-in for Spark
- RRF **k=60 · dense 0.7 · bm25 0.3** (GBrain constants)
- Query planner: `in:project` pre-filter, JA/EN path
- Offline-capable BM25; local retrieve ~4.5 ms on fixture corpus

## Measured (win32)

| Metric | Value | Budget |
|---|---:|---:|
| JA hybrid retrieve | ~4.5 ms | &lt;20 ms local |
| 500k binary Hamming (dim=64 JS) | ~15 ms | &lt;20 ms |

Full 1024-d SIMD remains a native index-worker follow-up; algorithm + rowid discipline match §8.3.

## Run

```bash
cd projects/shinrai/desktop/stage5
npm install
# requires stage0/.venv with sudachipy
npm run gate
```
