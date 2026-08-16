---
title: Phase 6 Wave 1 — Developer Foundation
date: 2026-08-07
status: complete-wave1
authority: OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · Workspace Runtime SoR (frozen)
---

# Phase 6 Wave 1 — Developer Foundation

## Posture

Workspace Runtime (WR-1…WR-8) remains a **frozen library**. Wave 1 adds a Developer Runtime **façade** (`BE/src/lib/devRuntime/`) that consumes WR APIs only.

## Execution law (Wave 1 local tools)

```text
HTTP /agent/dev/*
  → Scheduler.create (WR-4)
  → Execution Pipeline.run (WR-7)
  → Recipe Runtime (WR-5, pipelineDelegate)
  → Tool Runtime.invoke (WR-6)
  → ToolPort plan kind=local_sandbox
  → Core sandboxed FS / search / diff / patch-preview / RO terminal / index
```

SIL → Spark is **not** on the compute path for `execution: local_sandbox` tools (no inference, no GPU). SIL-delegated tools are unchanged and still require SIL.

## Flags

| Flag | Default | Effect |
|---|---|---|
| `SHINRAI_WORKSPACE_RUNTIME=1` | OFF | Mounts WR routes |
| `SHINRAI_DEV_RUNTIME=1` | OFF | Mounts `/agent/dev/*` + enables local sandbox execution |

## Non-goals (this wave)

- Patch apply, git mutation, write terminal, build/test runners (Wave 2)
- Desktop UI (Wave 3)
- Plugin Runtime / Marketplace / LLM planner / second scheduler
