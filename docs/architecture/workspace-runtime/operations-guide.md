---
title: Workspace Runtime — Operations Guide
date: 2026-08-07
status: operational
authority: WR SoR · server.ts · flag.ts
---

# Operations Guide

---

## 1. Feature flag

| Variable | Values | Effect |
|---|---|---|
| `SHINRAI_WORKSPACE_RUNTIME` | unset / other | WR routes **absent** (404) · no boot recovery |
| `SHINRAI_WORKSPACE_RUNTIME` | exact `1` | WR mounted · boot recovery runs |
| `SHINRAI_WORKSPACE_RUNTIME_DEGRADED` | `1` (set by boot failure) | WR routes **503** `workspace_unavailable` |

**Production default recommendation:** leave flag **OFF** until soak + Founder GA gate.

---

## 2. Startup

1. Core BE boot (`server.ts`)  
2. Moat self-test (unchanged)  
3. If WR flag on: open Core + Factory DBs → `recoverWorkspacesOnBoot()`  
4. On recovery throw: log error → set `DEGRADED=1` → continue Core listen  
5. `buildApp()` mounts `workspaceRouter` only when flag on  
6. Log: `Workspace Runtime (WR-1) ENABLED` when on  

**SIL:** WR does not start SIL. Ensure `SIL_BASE_URL` + `SIL_INTEL_TOKEN` for execute/pipeline/tool paths; else fail-closed **503** `sil_unavailable`.

---

## 3. Shutdown

No WR-specific drain protocol yet.

**Recommended operator procedure (policy):**

1. Stop accepting new WR work (flag off or reverse proxy)  
2. Cancel sticky coordinators / pipelines via API if needed  
3. Stop Core BE process  
4. SQLite WAL checkpoint via existing backup tooling  

Do **not** kill mid-pipeline and expect auto-resume — recovery will fail sticky runs by design.

---

## 4. Backup

WR tables live in Core / Factory product SQLite planes.

| Action | Tooling |
|---|---|
| Online consistent copy | `ops/ws-sqlite-consistent-backup.sh` (campus backup) |
| Scope | Include Core + Factory DBs when WR flag may be on |
| Secrets | Never back up into git |

**Verify:** restore drill must open plane and `SELECT COUNT(*)` on `wr_workspaces` / `wr_tasks` / `wr_pipeline_runs`.

---

## 5. Restore

1. Restore Core (+ Factory) DB snapshots  
2. Boot with WR flag on  
3. Confirm recovery log lines (`coordinators_recovered`, `pipelines_recovered`, …)  
4. Expect sticky in-flight → paused/failed — **manual re-dispatch** only  

---

## 6. Recovery behaviour (ops cheat-sheet)

| Symptom after restart | Expected |
|---|---|
| Workspace was `running` | `suspended` |
| Agent was `running` | `paused` |
| Task was `running` | `paused` |
| Recipe/tool/pipeline sticky | `failed` (`boot_recovery_no_auto_resume`) |
| Coordinator `coordinating` | `paused` |
| Inference automatically continues | **Never** |

---

## 7. Observability

| Signal | Where |
|---|---|
| Boot recovery summary | Core stdout `[workspace] boot recovery: …` |
| WR enabled | Core stdout on listen |
| Degraded | Env `SHINRAI_WORKSPACE_RUNTIME_DEGRADED` + HTTP 503 |
| Domain events | Workspace SSE + ShinraiEvent types |
| Audits | `wr_*_audit` / `wr_coordination_audit` tables |
| Metrics endpoints | **No WR-specific Prometheus metrics yet** (debt) |
| Health | Core `/health` — WR not a separate health key yet (debt) |

**Logging:** prefer structured reason codes already in events (`boot_recovery`, fail_reason). Avoid logging tenant payloads.

---

## 8. Support procedures

| Incident | Steps |
|---|---|
| WR 404 | Check flag exact `1` · rebuild/restart Core |
| WR 503 degraded | Inspect boot recovery error · clear DEGRADED after fix · restart |
| Pipeline 503 sil_unavailable | Check SIL URL/token · do not bypass seam |
| Stuck coordinating | `POST /coordinator/:id/cancel` or restart→paused then cancel |
| Suspected orphan rows | Run read-only orphan counts (see DB audit) |
| Wrong product data | Verify `x-shinrai-product` · Edu⟂Corp wall |

---

## 9. Preferred execution path (ops)

Use **`POST /agent/task/:id/pipeline`** for end-to-end task runs. See [API Rationalization](api-rationalization.md).

---

## 10. Rollback

1. Set `SHINRAI_WORKSPACE_RUNTIME=0` (or unset)  
2. Restart Core  
3. WR routes disappear; product chat/moat/SIL paths unaffected  
4. WR data remains in DB (dormant) — safe  

Do not delete `wr_*` tables as a rollback step.
