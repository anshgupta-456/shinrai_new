---
title: Phase 6 Wave 3 — Desktop Experience
date: 2026-08-07
status: complete-wave3
authority: OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · Workspace Runtime SoR (frozen) · Desktop Runtime · Wave 1–2
---

# Phase 6 Wave 3 — Desktop Experience

## Posture

Desktop is a **presentation layer only**. It consumes Core REST / SSE. Workspace Runtime (WR-1…WR-8) remains frozen. Developer Runtime (Wave 1–2) remains the stable backend for local sandbox tools. Desktop does **not** become a second runtime.

```text
Desktop → Core REST / SSE → Workspace Runtime → Execution Pipeline → Recipe Runtime → Tool Runtime → ToolPort → SIL → Spark
```

## Package

`projects/shinrai/desktop/experience/`

| Surface | Ownership |
|---|---|
| Workspace Explorer | Core projects + `POST /agent/dev/invoke` (`dev.fs_list` / `dev.search`) |
| Editor Session | Desktop tabs metadata only (no editor engine) |
| Developer Activity | Core pipelines/tasks/recipe-runs + WR SSE |
| Notification Center | Desktop chrome |
| Workspace History | Desktop chrome |
| Settings | Desktop chrome (no secrets) |
| Workspace Switcher | Core workspace list + desktop recent/favorites |

## Flag

`SHINRAI_DESKTOP_EXPERIENCE=1`

## Events consumed

`workspace_*` · `pipeline_*` · `tool_*` · `recipe_*` · `coordinator_*` only. No new event bus.

## Verify

```bash
cd projects/shinrai/desktop/experience && npm test && npm run gate
```

## STOP

Wave 4 was redefined by Founder as **Developer Intelligence** (not Meeting Intelligence).  
Meeting / Factory / Brain programmes remain future Founder-gated work.
