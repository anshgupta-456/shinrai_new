---
title: Phase 6 Stage 8 — agent orchestrator + Hermes mint parity brief
description: Executable brief for flag-gated desktop orchestrator and transcript equivalence.
date: 2026-08-03
last_updated: 2026-08-03
---

# Stage 8 — agent orchestrator + Hermes mint parity

| Field | Value |
|---|---|
| Authority | [desktop-runtime](../architecture/desktop-runtime.md) §16 · §29; Phase 5 ARB-B / P5-C7 |
| Code | `projects/shinrai/desktop/stage8/` |
| Venue | **Laptop/desktop** |
| Gate | Orchestrator behind a flag, both paths live; transcript equivalence vs Hermes on a fixed corpus |
| Evidence | `stage8/results/stage8-gate-win32-2026-08-03.json` (**36/36**) |

## Delivered

- Flag `DESKTOP_AGENT_ORCHESTRATOR=1` — default OFF keeps Hermes oracle owner for `agent.tool_loop_v1`
- Dual-arm fence (desktop ↔ hermes) fail-closed — mirrors P5-C7
- Fixed corpus (7 fixtures): chat, email/calendar/JA mint, read tool, budget halt, Edu⟂Corp wall
- Structural transcript equivalence (frame types · tool names · mint kinds · no token on UI)
- Mint via Stage 7 `MoatRuntime`; approve once / replay 409
- Workflow durability: `awaiting_approval` re-present; idempotent running-step resume
- **BE cutover deferred:** `SIL_CUTOVER_MATRIX["agent.tool_loop_v1"]` remains `"hermes"` until a separate Core flip

## Run

```bash
cd projects/shinrai/desktop/stage8
npm install
npm run gate
```
