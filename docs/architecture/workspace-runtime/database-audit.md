---
title: Workspace Runtime — Database Integrity Audit
date: 2026-08-07
status: audit-only
authority: WR ARB · schema.ts
---

# Database Integrity Audit

!!! warning "Recommendations only"
    No schema migrations in this programme.

---

## 1. Inventory

See [Workspace Runtime Architecture §6](Workspace-Runtime-Architecture.md). All `wr_*` tables live on Core or Factory SQLite planes via `ensureWorkspaceSchema` (+ `ensureWr2…Wr8`).

---

## 2. Checks

### Foreign keys

| Check | Result |
|---|---|
| SQL `FOREIGN KEY` / `REFERENCES` | **ABSENT** across WR tables |
| Application referential checks | **Present** on create paths (project exists, agent in project, etc.) |
| Cascade deletes | **None** — soft destroy / cancel |

**Recommendation:** Prefer remaining application-enforced integrity for SQLite on-prem simplicity. If FKs are added later, do so in a dedicated migration brief with backfill + orphan scrub — **not** casually.

### Soft delete consistency

| Pattern | Tables | Notes |
|---|---|---|
| `destroyed_at` + state `destroyed` | workspaces, projects, agents, coordinators | Good |
| `detached_at` | artifacts | Good |
| `removed_at` | relationships | Good |
| `unassigned_at` | coordination_members | Good |
| Terminal state only | tasks, recipe_runs, tools, pipelines, assignments | No separate soft-delete column |

**Recommendation:** Document “destroyed means tombstone; queries default-exclude” in API guides (already mostly true).

### Indexes

Present for common list paths (workspace, project, agent, task, pipeline, coordinator, audits).  

**Recommendation:** Before GA soak, measure slow queries under concurrent assign/pipeline; add covering indexes only with evidence.

### Uniqueness

| Constraint | Status |
|---|---|
| Composite PKs `(tenant_id, product, id)` | Yes |
| Active artifact uniqueness `(project, kind, external_id) WHERE detached_at IS NULL` | Yes |
| Active coordination member uniqueness `(session, agent) WHERE unassigned_at IS NULL` | Yes |

### Tenant / workspace isolation

| Check | Result |
|---|---|
| `tenant_id` + `product` on rows | **PASS** |
| Plane split Core vs Factory | **PASS** |
| `workspace_id` on child rows | **PASS** (agents/tasks/pipelines/coordinators) |
| Cross-tenant API leak tests | Present in smokes (selected) |

### Orphan detection

| Risk | Likelihood | Notes |
|---|---|---|
| Task without project | Low | Create gated |
| Pipeline without task | Low | Create gated |
| Assignment without session | Low | Create gated |
| Sticky mid-flight after crash | Handled | Recovery → failed/paused |
| Orphan after manual DB edit | Med | No FKs |

**Recommendation:** Optional ops script (future) — `wr_orphan_report` read-only counts for dangling `project_id` / `task_id` / `pipeline_id`. Not WR-9.

---

## 3. Priority recommendations

| ID | Priority | Recommendation |
|---|---|---|
| DB-1 | P1 | Keep “no SQL FK” unless Founder demands; document app integrity law in SoR |
| DB-2 | P1 | Orphan report script (ops) before GA |
| DB-3 | P2 | Evidence-based index pass after soak |
| DB-4 | P2 | Explicit backup inclusion of WR tables in sqlite-consistent backup docs |
| DB-5 | P3 | Consider CHECK constraints for state enums (optional) |

---

## 4. Non-goals

- No Postgres migration  
- No dual-write  
- No redesign of PK strategy  
