---
title: Phase 6 exit ARB — Desktop Stages 0–12
description: >-
  Exit disposition for Phase 6 desktop programme: gate board green, B9/DT/Gate2
  close-or-defer, and agent.tool_loop_v1 mint cutover authority.
date: 2026-08-03
last_updated: 2026-08-03
---

# Phase 6 exit ARB — Desktop Stages 0–12

| Field | Value |
|---|---|
| Date | 2026-08-03 |
| Venue | win32 laptop (programme venue) |
| Authority | [desktop-runtime §29](desktop-runtime.md) · [spark-phase6-progress](../implementation/spark-phase6-progress.md) |
| Decision | **Exit accepted** — Stages 0–12 gates green; carry items disposed below |

---

## 1. Stage board (exit evidence)

All §29 gates recorded under `projects/shinrai/desktop/stage*/results/` on win32:

| Stage | Gate result |
|---|---|
| 0–6 | ✅ prior evidence |
| 7 MOAT + OAuth | ✅ 23/23 |
| 8 Orchestrator + Hermes parity | ✅ 36/36 |
| 9 MCP broker | ✅ 33/33 |
| 10 Plugins | ✅ 21/21 |
| 11 Offline CI table | ✅ 47/47 |
| 12 Soak 200 open/close → baseline RSS | ✅ 16/16 |

**Minimum spec published:** [spark-desktop-minimum-spec](../implementation/spark-desktop-minimum-spec.md) — 4 cores / 8 GB / 10 GB free.

---

## 2. Feasibility B9 — hibernation / KV on disk

| Field | Disposition |
|---|---|
| Finding | Spark KV in RAM can land on disk via hibernate/swap/coredump ([feasibility B9](implementation-feasibility-review-2026-07-26.md)) |
| Phase 6 scope | Desktop Core does **not** host Spark KV; Stage 11/12 do not close Spark-host OS config |
| **Decision** | **Defer with trigger** — implementation trigger **satisfied in code** (2026-08-03) |
| Trigger | Before any Spark appliance / DGX GA that claims “forgets everything”: startup fail-closed asserts — hibernate masked, swap off, `RLIMIT_CORE=0`, tmpfs for scratch |
| Implementation | Spark `ZeroPersistenceAuditor` fail-closes at boot + readiness; ops preflight [`ops/spark-b9-host-preflight.sh`](../../ops/spark-b9-host-preflight.sh) |
| Residual | **Live prove on appliance** before GA — do not claim host privacy until preflight + Spark boot both green on that box |
| Owner | Platform / GPU OS lane (parallel track) |

---

## 3. Desktop Criticals DT-* (Jul-26 board)

| ID | Topic | Disposition |
|---|---|---|
| **DT-1** | RSS vs heap budgets | **Closed for Phase 6 scope** — Stage 12 RSS soak + published min spec. **Fleet RSS governor shipped** (`rssGovernor.js` + Electron `getAppMetrics` probe). Residual: attach to product Main/Renderer shell UI and retune idle 260 MB on full compositor |
| **DT-2** | Vector mmap vs compaction SIGBUS | **Closed** — CoW + scheduler + `IndexCompactJob` + `IndexWorker.runCompact` + Electron `utilityProcess` harness (`npm run gate:electron-compact`). Residual: product shell UI only |
| **DT-3** | One writer per store | **Closed in law** — Stage 1–5 ownership (catalog Core / index worker / derived rebuild). Enforce in production process model Stage 3 |
| **DT-4** | (board) | See desktop-review-board; no Stage 12 reopen — track in foundation checklist |
| **DT-5** | Plaintext `index.db` | **Waive / justified** — intentional derived store (desktop-runtime B5); precious data stays SQLCipher catalog + blobs |
| **DT-6–DT-8** | Fencing / disk I/O class | **Defer** — production Electron + HDD floor analysis; min spec already requires adequate disk |

---

## 4. Gate 2 paper (GM-1 / single-engine)

| Field | Disposition |
|---|---|
| Requirement | Gate 2 “closed on paper” for GM-1 single-process engine family |
| Evidence | Spark single-engine / single-genius doctrine already binding in product architecture; desktop does not reintroduce multi-engine GRM |
| **Decision** | **Closed on paper for Phase 6 exit** — no new engine multiplicity introduced by Stages 0–12 |
| Residual | GPU OS GM-* runtime metrics remain Spark-lane (not desktop Stage gates) |

---

## 5. P5-C7 carry — `agent.tool_loop_v1` mint cutover

| Field | Disposition |
|---|---|
| Prior | Matrix kept `"hermes"` until Stage 8 transcript parity |
| Stage 8 | ✅ corpus equivalence + mint via Stage 7 MoatRuntime |
| **Decision** | **Cut over** — when `SIL_ORCHESTRATOR=1`, `SIL_CUTOVER_MATRIX["agent.tool_loop_v1"] = "sil"` |
| Moat | Approve path unchanged; mint bytes still shipped `agentApprovals` / Stage 7 doctrine |
| Rollback | Set matrix row back to `"hermes"` or `SIL_ORCHESTRATOR=0` |

---

## 6. Explicit non-claims

- Core product SQLite / blobs / GBrain **not** claimed fully migrated off server Core for live tenants — Phase 6 built the desktop plane and gates; live strangler of production Core DBs remains a deploy programme.
- Platform live Spark cutover (`SHINRAI_SPARK_URL` E2E) remains a **parallel track**.
- Factory remains its own product plane.

---

## 7. Sign-off

| Role | Status |
|---|---|
| Coding agent (implementation exit) | Stages green + this disposition recorded 2026-08-03 |
| Founder | Optional countersign; programme may proceed on agent exit + deferred triggers above |
