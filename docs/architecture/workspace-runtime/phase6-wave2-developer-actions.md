---
title: Phase 6 Wave 2 — Developer Actions
date: 2026-08-07
status: complete-wave2
authority: OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · Workspace Runtime SoR (frozen) · Wave 1
---

# Phase 6 Wave 2 — Developer Actions

## Posture

Wave 1 Developer Foundation is **unchanged in contract**. Wave 2 extends `BE/src/lib/devRuntime/` with mutation/process tools. Workspace Runtime remains frozen; tools still execute only via Pipeline → Recipe → Tool Runtime → ToolPort(`local_sandbox`).

## New capabilities

| Area | Tools | Notes |
|---|---|---|
| Git | `dev.git_status/log/branch/checkout/stage/commit/revert` | No push/pull/fetch/clone/reset |
| Patch | `dev.patch_apply`, `dev.patch_rollback` | Journal under `.shinrai/dev-rollback/` |
| Diagnostics | `dev.diagnostics` | lint/typecheck/compile + problem collect |
| Build | `dev.build` | Watch forbidden |
| Test | `dev.test` | unit/integration/filtered; watch forbidden |
| Terminal | `dev.terminal_exec` | Allowlist + timeout + stdout/stderr caps |

## Sole spawn seam

`processSandbox.ts` is the **only** module that imports `node:child_process`. All Wave 2 process tools route through it.

## Flags (unchanged)

`SHINRAI_WORKSPACE_RUNTIME=1` + `SHINRAI_DEV_RUNTIME=1`
