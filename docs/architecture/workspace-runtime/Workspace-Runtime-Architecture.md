---
title: Workspace Runtime Architecture
description: >-
  Canonical Source of Record (SoR) for WR-1…WR-8. Engineering binding for
  layering, ownership, state, persistence, events, recovery, APIs, and fences.
date: 2026-08-07
status: normative
authority: OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · WR ARB CONDITIONAL GO
---

# Workspace Runtime Architecture

## Source of Record (SoR)

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Document class:** System Architecture — Implementation Binding  
> **Scope:** WR-1 Workspace Lifecycle … WR-8 Multi-Agent Coordination  
> **Code root:** `projects/shinrai/BE/src/lib/workspace/`  
> **HTTP:** `projects/shinrai/BE/src/routes/workspace.ts` (mounted at `/agent` when flag on)  
> **SIL seam:** `projects/shinrai/BE/src/lib/workspaceSilSeam.ts` (outside `workspace/`)

!!! danger "Non-negotiable law"
    WR is **orchestration only**. It never selects models, loads GPUs, runs inference,
    embeds, retrieves, OCRs, verifies/re-signs Moat tokens, or writes GBrain indexes.
    Free-form LLM DAGs remain **forbidden** (OAD-P4-4 / WR-002).

---

## 1. Placement in Product OS

```text
Product FE / Desktop
        │
        ▼
┌───────────────────────────────────────┐
│  Core BE                              │
│  auth · tenancy · moat land · APIs    │
│  ┌─────────────────────────────────┐  │
│  │ Workspace Runtime (flag-gated)  │  │  ← this SoR
│  └──────────────┬──────────────────┘  │
└─────────────────┼─────────────────────┘
                  │ workspaceSilSeam → SIL public HTTP
                  ▼
┌───────────────────────────────────────┐
│  SIL :8700                            │
│  static recipes · ToolPort mint       │
└─────────────────┬─────────────────────┘
                  │ public HTTP only
                  ▼
┌───────────────────────────────────────┐
│  Spark :8900                          │
│  generate · embed · rerank ONLY       │
└───────────────────────────────────────┘
```

| Plane | Owns | Does not own |
|---|---|---|
| **WR** | Workspace/project/agent/task/orch metadata + state | Inference, GPU, Moat land, memory bytes |
| **Core Auth** | JWT, product header, tenant | WR business rules |
| **SIL** | Recipe compile/exec, ToolPort mint | WR object model |
| **Spark** | Inference + residency | WR product state |
| **Moat** | Approve-then-send | WR orchestration |
| **GBrain** | Retrieval / ns memory | WR sessions |
| **Factory / Meetings** | CAD / ASR kernels | Being absorbed into WR |

---

## 2. Layer diagram (downward only)

```text
HTTP Routes (workspace.ts) —— SHINRAI_WORKSPACE_RUNTIME=1
        │
        ▼
┌───────────────────┐
│ Coordinator WR-8  │  membership · assign · dispatch · aggregate · cancel
└─────────┬─────────┘
          │ public APIs only
          ▼
┌───────────────────┐
│ Execution Pipeline WR-7 │  Scheduler → Recipe → Tool → ToolPort → SIL → complete
└─────────┬─────────┘
          ├──────────────────┐
          ▼                  ▼
┌─────────────────┐  ┌─────────────────┐
│ Recipe Runtime  │  │ Tool Runtime    │  WR-5 / WR-6
│ WR-5            │  │ WR-6            │
└────────┬────────┘  └────────┬────────┘
         │                    │
         └──────────┬─────────┘
                    ▼
┌───────────────────┐
│ Workspace Scheduler WR-4 │  tasks · deps · dequeue · pause/resume/cancel
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ Persistent Agents WR-3 │  lifecycle · sessions · checkpoints (orch only)
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ Projects + Graph WR-2 │  projects · artifacts · relationships
└─────────┬─────────┘
          ▼
┌───────────────────┐
│ Lifecycle WR-1    │  workspace · sessions · event bus · registry
└─────────┬─────────┘
          ▼
   planeDb + ShinraiEvent protocol
```

**Dependency rule:** imports and calls point **downward** only. No cycles.  
**Fence:** files under `workspace/` must not import `silClient`, Spark, or Hermes. SIL goes through `workspaceSilSeam` only.

---

## 3. Module map

| Module | Milestone | Responsibility |
|---|---|---|
| `flag.ts` | WR-1 | `SHINRAI_WORKSPACE_RUNTIME` exact `=1` |
| `schema.ts` | WR-1…8 | Additive `ensureWrNSchema` |
| `registry.ts` / `lifecycle.ts` / `session.ts` | WR-1 | Workspace SoR + lifecycle |
| `events.ts` | WR-1 | Per-workspace seq + SSE |
| `db.ts` | WR-1 | Plane DB helper |
| `graph.ts` / `projects.ts` | WR-2 | Projects + graph |
| `agents.ts` | WR-3 | Agents / sessions / checkpoints |
| `scheduler.ts` | WR-4 | Tasks + deps + scheduler |
| `recipes.ts` / `recipeRuntime.ts` / `toolPort.ts` | WR-5 | Catalogue + recipe runs |
| `tools.ts` / `toolRuntime.ts` | WR-6 | Tool catalogue + invocations |
| `executionPipeline.ts` | WR-7 | Unified chain |
| `coordinators.ts` | WR-8 | Multi-agent coordination |
| `recovery.ts` | WR-1+ | Boot recovery orchestrator |
| `index.ts` | — | Public barrel |

---

## 4. Ownership matrix

| Concern | Owner module | Persistence | Events | Recovery |
|---|---|---|---|---|
| Workspace state | lifecycle + registry | `wr_workspaces` | `workspace_*` | running→suspended |
| Sessions | session | `wr_sessions` | (invalidate) | invalidate all |
| Event seq | events | `wr_event_seq` | all WR emits | n/a |
| Projects | projects | `wr_projects` | `project_*` | restoring→active |
| Artifacts / rels | graph | `wr_artifacts`, `wr_relationships` | artifact/relationship_* | soft detach/remove |
| Agents | agents | `wr_agents`, sessions, checkpoints | `agent_*` | running→paused |
| Tasks | scheduler | `wr_tasks`, deps, scheduler_state | `task_*` | running→paused |
| Recipe runs | recipeRuntime | `wr_recipe_runs` | `recipe_*` | sticky→failed |
| Tool invocations | toolRuntime | `wr_tool_invocations`, audit | `tool_invocation_*` | sticky→failed |
| Pipelines | executionPipeline | `wr_pipeline_runs`, audit | `pipeline_*` | sticky→failed |
| Coordinators | coordinators | coordinators, sessions, members, assignments, audit | coordinator/worker/coordination_* | coordinating→paused |

---

## 5. State machines (summary)

### Workspace (WR-1)
`creating → open ⇄ running → suspended → open` · `closing → closed` · terminals via `failed` / `destroyed`

### Project (WR-2)
`creating → active ⇄ archived` · `restoring` · `destroyed`

### Agent (WR-3)
`creating → idle ⇄ running ⇄ paused` · checkpointing/restoring · `cancelled` / `completed` / `failed` / `destroyed`

### Task (WR-4)
`queued → waiting|running` · `retry_wait` · `paused` · `completed` / `cancelled` / `failed`

### Recipe run (WR-5)
`pending → validating → running → completed|failed|cancelled`

### Tool invocation (WR-6)
`pending → authorized → running → completed|failed|cancelled`

### Pipeline (WR-7)
`pending → scheduling → recipe → tools → completing → completed` (+ `failed` / `cancelled`)

### Coordinator (WR-8)
`creating → idle → coordinating ⇄ paused → completed|cancelled|failed → destroyed`

### Assignment (WR-8)
`pending → dispatched → running → completed|failed|cancelled`

Illegal transitions throw typed `Illegal*TransitionError` (HTTP 409).

---

## 6. Database tables

All tables are **additive**, keyed by `(tenant_id, product, …)`, plane-separated (Core vs Factory DB).

| Table | Milestone |
|---|---|
| `wr_workspaces` | WR-1 |
| `wr_projects` | WR-1/2 |
| `wr_sessions` | WR-1 |
| `wr_event_seq` | WR-1 |
| `wr_artifacts` | WR-2 |
| `wr_relationships` | WR-2 |
| `wr_agents` | WR-3 |
| `wr_agent_sessions` | WR-3 |
| `wr_agent_checkpoints` | WR-3 |
| `wr_tasks` | WR-4 |
| `wr_task_dependencies` | WR-4 |
| `wr_scheduler_state` | WR-4 |
| `wr_recipe_runs` | WR-5 |
| `wr_tool_invocations` | WR-6 |
| `wr_tool_audit` | WR-6 |
| `wr_pipeline_runs` | WR-7 |
| `wr_pipeline_audit` | WR-7 |
| `wr_coordinators` | WR-8 |
| `wr_coordination_sessions` | WR-8 |
| `wr_coordination_members` | WR-8 |
| `wr_assignments` | WR-8 |
| `wr_coordination_audit` | WR-8 |

**Integrity posture:** application-enforced references; **no SQL FOREIGN KEY** constraints (see [Database Audit](database-audit.md)).

**Result storage law:** store **references** (`sil_run_id`, `pipeline_id`, …) — never duplicate inference token streams.

---

## 7. Events

Append-only ShinraiEvent members (protocol length **84** as of WR-8). WR bands:

| Band | Types |
|---|---|
| Workspace | `workspace_created/opened/closed/paused/resumed/destroyed/failed` |
| Project/graph | `project_*`, `artifact_*`, `relationship_*` |
| Agent | `agent_created/started/paused/resumed/checkpointed/restored/cancelled/completed/failed/destroyed` |
| Task | `task_created/started/waiting/retry/paused/resumed/completed/cancelled/failed` |
| Recipe | `recipe_validated/started/progress/completed/failed/cancelled` |
| Tool | `tool_invocation_authorized/started/progress/completed/failed/cancelled` |
| Pipeline | `pipeline_started/progress/stage/completed/failed/cancelled` |
| Coordination | `coordinator_created/started`, `worker_assigned/unassigned`, `coordination_started/completed/failed/cancelled` |

Wire transport: workspace SSE (`GET /agent/workspace/:id/events`) with per-workspace `seq`.

Known gaps (documented debt): no `coordinator_paused` / `coordinator_destroyed` / `assignment_*` wire events.

---

## 8. Recovery

Entry: `recoverWorkspacesOnBoot()` on Core boot when flag is on (`server.ts`).

| Layer | Sticky → | Auto-resume inference? |
|---|---|---|
| Workspace | running/restoring → suspended | **No** |
| Project | restoring → active; stuck creating → failed | **No** |
| Agent | running → paused; creating → failed | **No** |
| Task | running → paused | **No** |
| Recipe / Tool / Pipeline | sticky → failed | **No** |
| Coordinator | coordinating → paused; sticky assignment → failed | **No** |

If recovery throws: set `SHINRAI_WORKSPACE_RUNTIME_DEGRADED=1` → WR routes **503**; rest of Core still boots.

---

## 9. Public APIs (summary)

Mount: `app.use("/agent", workspaceRouter())` when flag on. All require Core auth + `x-shinrai-product`.

| Area | Examples |
|---|---|
| Workspace | `POST/GET /workspace`, open/close/suspend/restore, DELETE, events SSE |
| Project/graph | `/workspace/:id/project`, `/project/:id`, artifacts, relationships, graph |
| Agent | `/project/:id/agent`, `/agent/:id` (+ attach/pause/checkpoint/…) |
| Task/scheduler | `/task`, `/task/:id/*`, `/workspace/:id/scheduler` |
| Recipe | `/recipe`, `/task/:id/execute`, `/recipe/run/:id` |
| Tool | `/tool`, `/tool/invoke`, `/tool/invocation/:id` |
| Pipeline | `/task/:id/pipeline`, `/pipeline/:id` |
| Coordinator | `/coordinator`, assign/unassign/workers/progress/cancel |

Preferred execution path: **documented** in [API Rationalization](api-rationalization.md) — **code unchanged** in this programme.

---

## 10. Who may call / who may not

| Caller | May |
|---|---|
| Authenticated Core principal (tenant×product) | All WR HTTP APIs in-ns |
| Upper WR modules | Lower public APIs only |
| `workspaceSilSeam` | SIL `/intel/v1/runs` with recipe/tool mode_flags |
| Spark / Hermes / Factory / Meetings internals | **Must not** call WR stores |
| WR modules | **Must not** import `silClient` / Spark / Hermes |

---

## 11. Architecture fences (tests)

Smoke suites assert `workspace/*.ts` import lines do not match `silClient` / spark / hermes.  
Feature-flag OFF → WR routes return **404**.  
Degraded → **503**.

---

## 12. Non-goals (frozen)

- LLM planner / free-form DAG  
- Dynamic agent spawn  
- Plugin runtime / marketplace  
- Absorbing Factory or Meetings  
- Second Moat  
- Second memory/vector DB  
- Spark scheduler changes  

---

## 13. Related guides

- [API Rationalization](api-rationalization.md)  
- [ACL Audit](acl-audit.md)  
- [Database Audit](database-audit.md)  
- [Operations Guide](operations-guide.md)  
- [Developer Guide](developer-guide.md)  
- [Technical Debt Register](technical-debt-register.md)  
- [Future Roadmap](future-roadmap.md)  
