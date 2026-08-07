---
title: Capability Reference
date: 2026-08-07
status: normative
---

# Extension Capability Model

**Definitions only.** No filesystem/git/terminal/brain implementation in the SDK package.
Every capability has `executable_by_extension: false` until Founder-approved Plugin Runtime.

| Capability | Risk | Binds to (existing) |
|---|---|---|
| `filesystem.read` | medium | `code.fs_read_v1` |
| `filesystem.write` | high | `code.patch_*_v1` |
| `git.read` | medium | `code.git_status/log/branch_v1` |
| `git.write` | critical | mutating `code.git_*` |
| `terminal.read` | medium | `code.terminal_readonly_v1` |
| `terminal.exec` | critical | `code.terminal_exec_v1` |
| `brain.search` | low | `/agent/brain` · brain-intel |
| `brain.memory.read` | medium | `GET /agent/brain/memory` |
| `meeting.read` | medium | meeting-intel · Meetings Runtime |
| `meeting.search` | low | meeting-intel search |
| `factory.read` | medium | factory-intel · Factory Runtime |
| `factory.search` | low | factory-intel search |
| `developer.resolve` | low | `POST /agent/dev/resolve` |
| `workspace.read` | medium | `/agent/workspace/*` |
| `workspace.pipeline` | high | `POST /agent/task/:id/pipeline` |
| `platform.search` | low | omnisearch / platform search |
| `approvals.read` | medium | `GET /agent/approvals` |
| `chat.stream` | medium | chat run SSE |

Source: `BE/src/lib/extensionSdk/capabilities.ts`.
