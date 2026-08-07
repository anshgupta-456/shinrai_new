---
title: Workspace Runtime — Developer Guide
date: 2026-08-07
status: guide
authority: WR SoR
---

# Developer Guide

Companion to the [Workspace Runtime Architecture](Workspace-Runtime-Architecture.md) SoR.

---

## 1. Architecture overview

WR is a flag-gated module inside Core BE. Read SoR §§1–3 first.  
Code: `projects/shinrai/BE/src/lib/workspace/`.  
Tests: `projects/shinrai/BE/tests/unit/workspace-*.test.mts` + `tests/workspace-*.smoke.mjs`.  
Run: `npm run test:workspace` from `projects/shinrai/BE`.

---

## 2. Lifecycle guide

Typical happy paths:

### Workspace
`create → open → (session attach ⇒ running) → suspend → restore → close → destroy`

### Project
`create (active) → archive → restore → delete(destroy)`

### Agent
`create (idle) → attach(running) → pause → resume → checkpoint → complete|cancel → destroy`

### Task
`create (queued|waiting) → start/dequeue → complete|cancel|fail` · deps flip waiting→queued

### Coordinator
`create (idle) → start (coordinating + session) → assign workers/work → complete|cancel → destroy`

Always handle **409** illegal transitions as expected control flow, not crashes.

---

## 3. Recovery guide

Developers must not add auto-resume of SIL/ToolPort.  
Boot recovery is centralized in `recovery.ts`. New sticky resources need:

1. `listRecoverableOnPlane`  
2. Boot transition to safe terminal/paused  
3. Audit/event with `boot_recovery_no_auto_resume`  
4. Unit test asserting no auto-resume  

See [Operations Guide](operations-guide.md).

---

## 4. API guide

- Auth: `Authorization: Bearer <JWT>`  
- Product: `x-shinrai-product: corporate|education|factory`  
- Base: `/agent/...`  
- Preferred task execution: **`POST /agent/task/:id/pipeline`** ([rationalization](api-rationalization.md))  
- Errors: `{ error, message? }` with WorkspaceError codes  

Route file: `src/routes/workspace.ts` (large; search by milestone comment headers).

---

## 5. Database guide

- Schema builders: `ensureWr2Schema` … `ensureWr8Schema` called from `ensureWorkspaceSchema`  
- Additive only — never rewrite existing columns incompatibly  
- Plane: corporate/education → Core DB; factory → Factory DB  
- Store refs not payloads  

Details: [Database Audit](database-audit.md).

---

## 6. State machine guide

Legal edges live as `LEGAL` maps in each module (`can*Transition`).  
Export `canXTransition` for tests.  
Throw `Illegal*TransitionError` on violation.

---

## 7. Event catalogue

Emit via `getWorkspaceEventBus().emit(tenant, product, workspaceId, type, payload)`.  
Types must exist in `projects/shinrai/events/protocol.ts` (`SHINRAI_EVENT_TYPES`) and `WorkspaceEventType` union.  
Append-only: never rename/remove.

WR-8 additions: `coordinator_*`, `worker_*`, `coordination_*`.

---

## 8. Testing guide

| Layer | Command / files |
|---|---|
| Unit | `workspace-lifecycle|projects|agents|scheduler|recipes|tools|pipeline|coordinators.test.mts` |
| HTTP smoke | `workspace-*.smoke.mjs` |
| Aggregate | `npm run test:workspace` |
| Protocol | `tests/unit/events_protocol.test.mts` |
| Full BE | `npm test` |

Required for any WR change:

1. State/transition test  
2. Fence still green  
3. Flag-off smoke still 404  
4. Recovery test if sticky states touched  

**Do not** write change-detector snapshots of event counts without updating protocol tests intentionally.

---

## 9. Fences (do not break)

```text
workspace/*  ──X──►  silClient | spark | hermes
workspace/*  ────►  workspaceSilSeam  ────►  SIL HTTP
```

---

## 10. Local enablement

```bash
# in BE env
SHINRAI_WORKSPACE_RUNTIME=1
# optional for pipeline/execute
SIL_BASE_URL=...
SIL_INTEL_TOKEN=...
```
