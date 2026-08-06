---
title: Hermes SessionDB retirement path (SIL Phase 5)
description: Read-only / migrate path — do not grow SessionDB for SIL recipes.
date: 2026-08-02
last_updated: 2026-08-06
---

# Hermes SessionDB retirement path (SIL)

## Law

**Do not grow** Hermes `SessionDB` for SIL recipes. Permanent conversation /
workspace / semantic memory for SIL lives on the **desktop MemoryPort**
(`SIL_STATE_MODE=desktop` → SQLite co-located at `SIL_DESKTOP_STORE`, schema v2+).

Spark never persists product memory. Core moat approve/land is unchanged.

## Current ownership

| Surface | Owner | Notes |
|---|---|---|
| SIL `memory.recall` / `memory.write` | Desktop MemoryPort | P5-M6 |
| SIL run journal | Desktop RunStore | P5-M2 |
| Hermes tool-loop when `SIL_ORCHESTRATOR` off | SessionDB (legacy) | Default Era B laptop posture |
| Tool-loop when `SIL_ORCHESTRATOR=1` | **SIL** (Phase 6 exit) | Matrix row `agent.tool_loop_v1` → `sil`; cutover landed 2026-08-03 |
| Moat drafts / land | Core | Untouched |

## Retirement stages

1. **Freeze growth (now)** — New SIL recipes must not read/write SessionDB.
   Import-linter forbids `sil` → Hermes. Eval: chat resume uses desktop store only.
2. **Read-only legacy** — Hermes SessionDB may remain for historical Hermes turns;
   no new SIL conversation keys.
3. **Migrate (optional, founder-gated)** — Export remaining product-visible
   conversation windows into desktop MemoryPort; keep SessionDB offline archive.
4. **Delete** — Only after sustained live SIL_ORCHESTRATOR=1 proof + migrate
   (tool-loop cutover already landed in code at Phase 6 exit).

## Operator contract

```text
SIL_STATE_MODE=desktop
SIL_DESKTOP_STORE=<absolute path>   # runs + memory schema v2
# Do NOT point SIL at Hermes SessionDB paths
```

`/health` reports `memory.hermes_sessiondb: false` and `oad_p5_6_sessiondb: do_not_grow`.

## Explicit non-goals

- Rewriting Hermes SessionDB schema
- Dual-writing SIL memory into SessionDB
- Claiming P5-C1–C3 (live Gemma / embed / OCR) via this slice
