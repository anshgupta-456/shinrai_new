---
title: Phase 6 Stage 6 — context + conversation offline brief
description: Executable brief for context budget, chat lifecycle, delta resume.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 6 — context + conversation offline

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §10 · §11 · §29 |
| Code | `projects/shinrai/desktop/stage6/` |
| Venue | **Laptop/desktop** |
| Gate | Reopen ≥6-month conversation offline; delta resume reduces prefill |
| Evidence | `stage6/results/stage6-gate-win32-2026-08-03.json` (**19/19**) |

## Delivered

- Context engine: required / elastic / optional + deterministic drop ladder + cache-stable assembly order
- Tokenizer fixture digest (SentencePiece stand-in; mismatch fails closed)
- Conversation manager on `catalog.db` only — offline page load, compaction as view, rolling summaries
- Delta resume: `HKDF(WDK,"prefix-salt-v1")` hash chain, block_size=512 (protocol); measurable savings

## Measured (win32)

| Metric | Value |
|---|---|
| Conversation span | 198 days |
| Offline load 50 turns | ~1.3 ms |
| Delta saved | 10 blocks · 408 tokens (demo block=32) |

## Run

```bash
cd projects/shinrai/desktop/stage6
npm install
npm run gate
```
