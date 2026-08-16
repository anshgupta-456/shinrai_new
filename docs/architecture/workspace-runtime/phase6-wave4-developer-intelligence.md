---
title: Phase 6 Wave 4 — Developer Intelligence
date: 2026-08-07
status: complete-wave4
authority: OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · Workspace Runtime SoR (frozen) · Waves 1–3
---

# Phase 6 Wave 4 — Developer Intelligence Layer

## Posture

Deterministic **Intent Resolver** maps user requests → closed developer recipes.  
**Not** an LLM planner, execution graph, dynamic planning, or recursive agents.

```text
Desktop → Intent Resolver → Recipe Registry → Execution Pipeline → Recipe → Tool → ToolPort → SIL → Spark
```

The resolver stops at execution **metadata**. Callers execute via existing `POST /agent/dev/run`.

## Package

`projects/shinrai/BE/src/lib/devIntelligence/` + `routes/devIntelligence.ts`

## Flag

Requires all three:

`SHINRAI_WORKSPACE_RUNTIME=1` · `SHINRAI_DEV_RUNTIME=1` · `SHINRAI_DEV_INTELLIGENCE=1`

## APIs

| Method | Path | Role |
|---|---|---|
| GET | `/agent/dev/intents` | Intent registry |
| GET | `/agent/dev/capabilities` | Capability discovery |
| POST | `/agent/dev/resolve` | Classify → map → validate → request builder |
| POST | `/agent/dev/suggest` | History-based suggestions |
| GET | `/agent/dev/intent-events` | Recent developer intent events (local buffer) |

## Never

Inference · model selection · Spark · SIL · tool execution · task scheduling · DAG generation

## STOP

Programme B (**Meeting Intelligence**) is the next Founder-gated product programme.  
Factory / Brain / Plugin Runtime / Marketplace / Planner — not started from this wave.
