---
title: Workspace Runtime — Execution API Rationalization
date: 2026-08-07
status: recommendation-only
authority: WR ARB · OAD-SIL-WR-002
---

# Execution API Rationalization

!!! warning "Documentation only"
    **No code changes** in this programme. This report classifies existing paths.

---

## 1. Paths under review

| Path | Milestone | What it does |
|---|---|---|
| `POST /agent/task/:id/execute` | WR-5 | Recipe Runtime validates + runs SIL recipe for a task; may complete/fail the task |
| `POST /agent/task/:id/pipeline` | WR-7 | Execution Pipeline chains Scheduler → Recipe → Tool → ToolPort → SIL → Scheduler complete |
| `POST /agent/tool/invoke` | WR-6 | Tool Runtime authorize + ToolPort-delegated SIL invocation (optionally linked to task/recipe) |
| `POST /agent/coordinator/:id/assign` (kind `task`/`recipe`) | WR-8 | Creates task via Scheduler then calls **Pipeline** (not Recipe execute directly) |

---

## 2. Recommendation — ONE preferred path

### Preferred (canonical)

**`POST /agent/task/:id/pipeline`**

Reasons:

1. Matches ARB / WR-7 law: single orchestration chain with unified cancel and audit  
2. Coordinator (WR-8) already dispatches through Pipeline  
3. Covers recipe-only and recipe+tool without a second façade  
4. Emits `pipeline_*` progress suitable for product UX  

### Legacy (supported)

| Path | Status | Guidance |
|---|---|---|
| `POST /agent/task/:id/execute` | **Legacy** | Keep for WR-5-era clients and recipe-only smoke paths. Prefer Pipeline for new product work. |
| `POST /agent/tool/invoke` | **Specialized** | Valid for tool-only diagnostics / catalogue invoke **without** claiming full task completion. Not the default task runner. |

### Deprecated (documentation status — not removed)

| Path | Deprecated for | Removal |
|---|---|---|
| Using `/execute` as the **primary** product task runner when a tool_ref is also required | New Corporate product UX | Future Founder-gated removal after FE/clients migrate; **not** in this programme |
| Parallel “fire both execute and pipeline” on one task | All | Forbidden by ops policy (see checklist) |

### Future removal (criteria)

Remove or hard-alias `/task/:id/execute` → pipeline **only when**:

1. All internal smokes use Pipeline  
2. No external client depends on recipe-run-only response shape without `pipeline_id`  
3. Founder signs a WR-S hardening OAD / brief  

---

## 3. Decision table for operators

| Intent | Call |
|---|---|
| Run a workspace task end-to-end | **`/task/:id/pipeline`** |
| Coordinate multi-agent work | `/coordinator/:id/assign` (uses Pipeline) |
| Probe a single tool capability | `/tool/invoke` |
| Legacy recipe-only script | `/task/:id/execute` (legacy) |

---

## 4. Cancel / recovery implications

| Path | Cancel | Boot sticky |
|---|---|---|
| Pipeline | Unified cancel (tool → recipe → task) | pipeline → failed |
| Recipe execute | Recipe cancel (+ scheduler callback) | recipe → failed |
| Tool invoke | Tool cancel | tool → failed |

**Ops rule:** Prefer Pipeline so cancel and recovery share one audit spine (`wr_pipeline_*`).

---

## 5. Non-goals

- Do not delete routes in this programme  
- Do not add a fourth façade  
- Do not introduce Execution Graph / LLM planner  

---

## 6. Founder decision needed

Approve this classification (**Pipeline preferred**) for product guidance, or override with written alternative before FE binds WR deeply.
