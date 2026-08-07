---
title: Live Enterprise Pilot Report
description: >-
  Final production validation evidence before Plugin Runtime Founder gate.
  Hermetic enterprise-flag pilot executed; live WS/public origin unreachable from this host.
  No Plugin Runtime. No Marketplace. No architecture changes.
date: 2026-08-07
status: pilot-report
authority: >-
  OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · WR SoR · Platform Integration ·
  Platform Validation · Production Checklist · Extension SDK · Extension ARB ·
  Founder Decision Packet
---

# Live Enterprise Pilot Report

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Programme:** Live Enterprise Pilot (pre–Plugin Runtime gate)  
> **Nature:** Validation only — **no** Plugin Runtime · Marketplace · SDK redesign · third-party execution  
> **Captured:** 2026-08-07  

!!! danger "Plugin Runtime remains CLOSED"
    Success criteria for opening Phase 7.1 require a **successful live deployment pilot**,
    security/recovery/performance approval, **and** Founder Option **B**.
    This report records what was proven and what remains **BLOCKED**.

---

## 1. Deployment summary

### 1.1 Attempted live surfaces

| Target | Result | Evidence |
|---|---|---|
| SSH `shristyverse-win` (WS appliance) | **UNREACHABLE** | `Could not resolve hostname shristyverse-win` |
| `https://shinrai.shristyverse.com/` | **DOWN / origin error** | HTTP **530** (Cloudflare error 1033 class) |
| `https://shinrai-api.shristyverse.com/health` | **DOWN** | Cloudflare error page |
| Local Core `127.0.0.1:3001/health` | **DOWN** | Connection refused |
| Local FE `127.0.0.1:3137` | **DOWN** | Connection refused |

**Verdict — live public / WS appliance pilot from this engineering host:** **NOT EXECUTED** (infrastructure unreachable).

### 1.2 Hermetic enterprise-flag pilot (executed)

Ran frozen Phase 6.6 harness + product HTTP smokes on the engineering workstation with enterprise-relevant flags **ON** (local-first data root, WR, Dev Runtime, Dev Intelligence, Desktop flag, Meeting/Factory/Brain Intelligence, Platform Integration, Platform Validation, Extension SDK). Forbidden programmes **OFF**.

| Topology check (harness) | Result |
|---|---|
| Local workstation (`LOCAL_FIRST` + `DATA_ROOT`) | **PASS** |
| Laptop + Spark server | **SKIP** (no `SHINRAI_SPARK_URL` in hermetic env) |
| Enterprise posture (local-first off + spark map) | Validated in secondary env pass — see evidence JSON |
| GPU appliance | **SKIP/WARN** without live Spark/Brain URLs |
| Upgrade / rollback / restart of live containers | **NOT PROVEN** (no live deploy access) |
| Forbidden Plugin/Marketplace env | **PASS** (must stay off) |

Evidence artifact: [`pilot-evidence/enterprise-pilot-evidence-1786123071253.json`](pilot-evidence/enterprise-pilot-evidence-1786123071253.json)  
Harness: `projects/shinrai/BE/tests/live-enterprise-pilot.evidence.mjs`

**Config note:** WR on without `SIL_BASE_URL` → expected **warn** (degraded / fail-soft) — not a fail.

---

## 2. Pilot participants

| Role | Identity | Mode |
|---|---|---|
| Engineering executor | Cursor agent on Windows checkout `SHINRAI` | Hermetic + smoke |
| Founder / Ops on WS | **Not present on this host** | Live appliance **pending** |
| Tenants (synthetic) | `tenant-live-pilot`, smoke tenants | Isolation suites |
| Products exercised | corporate (+ factory/education fences in multi-user) | Flag-gated |

**Founder-attended live pilot:** still **open** per Production Checklist §6b.

---

## 3. Workflow validation

### 3.1 Aggregated Phase 6.6 pilot (`runPilotValidation`)

| Suite | Result | Notes |
|---|---|---|
| E2E | **PASS** (7/7) | Dev / Meeting / Factory / Brain / WR posture / Dev Runtime / Platform |
| Cross-product | **PASS** (9/9) | Dev↔Brain · Meeting↔Brain · Factory↔Brain · nav · search · activity |
| Multi-user | **PASS** | Tenant isolation · concurrent workspaces · permissions |
| Deployment | **PASS** (with skips/warns for absent Spark URLs) | Forbidden programmes off |
| Fence | **PASS** | No Plugin/Marketplace/child_process redesign in validation package |
| **Summary** | **32 pass · 0 fail · 3 skip · 1 warn** | `ok: true` |

### 3.2 Product HTTP smokes (frozen programmes)

| Surface | Smoke | Result |
|---|---|---|
| Meeting Intelligence | `meeting-intelligence-programme-b.smoke` | **OK** (recipes, workspace, timeline, actions, search) |
| Factory Intelligence | `factory-intelligence-programme-c.smoke` | **OK** (QA, review, search, drawing) |
| Brain Intelligence | `brain-intelligence-programme-d.smoke` | **OK** (knowledge, search, graph, run) |
| Platform Integration | `platform-integration-phase65.smoke` | **OK** (nav, dashboard, health, security, activity) |
| Developer Intelligence | `dev-intelligence-wave4.smoke` | **OK** (intents, resolve metadata-only, suggest) |
| Developer Runtime Wave 2 | `dev-runtime-wave2.smoke` | **OK** (pipeline git status, patch apply/rollback, reject git push) |
| Extension SDK (read-only) | `extension-sdk-phase7.smoke` | **OK** (manifest; `plugin_runtime: false`) |
| Pilot HTTP | `platform-validation-phase66.smoke` | **OK** |

### 3.3 Coverage vs requested workflows

| Area | Hermetic / smoke | Live appliance |
|---|---|---|
| Developer: search / resolve / patch / git sandbox | **PASS** (smokes + e2e) | **NOT RUN** |
| Developer: diagnostics / build / test recipes | **Partial** (catalogue/intent; deep recipe exec via existing WR suite not re-run end-to-end in this session) | **NOT RUN** |
| Meeting: transcript/timeline/actions | **PASS** (intel recipes; Meetings Runtime deep ASR not live) | **NOT RUN** |
| Meeting: calendar / memory | **Partial** (platform cross-refs; calendar live OAuth not exercised) | **NOT RUN** |
| Factory: QA / review / search | **PASS** | **NOT RUN** |
| Factory: revision compare / reports | **Partial** (recipes in catalogue; smoke hit QA/review) | **NOT RUN** |
| Brain: search / memory / workspace context | **PASS** | **NOT RUN** |
| Cross-product unified search/nav/activity | **PASS** | **NOT RUN** |
| Desktop Experience | Flag on in harness; Wave-3 unit suite not re-executed this session | **NOT RUN** |

---

## 4. Performance benchmarks

Measured on hermetic full pilot (engineering host, Node v22.14.0, win32):

| Metric | Value |
|---|---|
| Harness startup | **~305 ms** |
| Full `runPilotValidation` wall | **~1317 ms** |
| Max instrumented check latency | **381 ms** (`e2e.meeting_intelligence`) |
| Avg instrumented check latency | **~150 ms** |
| RSS after pilot | **~74 MB** (process) |
| Concurrent users (harness) | Synthetic multi-user suite **PASS** (not load-test QPS) |

**Not measured (requires live appliance):** GPU inference latency, real ASR minutes, Factory CAD wall times, multi-day soak, true concurrent human sessions, container restart recovery wall clock.

**Performance approval for Plugin Runtime gate:** **NOT APPROVED** as live production performance — hermetic only.

---

## 5. Security validation

| Control | Result | Notes |
|---|---|---|
| JWT HS256 + product header (smokes) | **PASS** | Existing auth path in HTTP smokes |
| Tenant isolation (notifications/refs) | **PASS** | Multi-user suite |
| Workspace / product fences | **PASS** (hermetic) | Live foreign-tenant probe on WS **NOT RUN** |
| Developer sandbox (reject git push; patch rollback) | **PASS** | Wave-2 smoke |
| Meeting / Factory / Brain isolation | **PASS** (ns + flags hermetic) | Live IDOR battery **NOT RUN** |
| Secret handling | **PASS** (design + SDK internal inventory) | No secrets returned on SDK manifest |
| Extension execution | **FORBIDDEN / PASS** | `plugin_runtime: false`; extension principal denied |
| Plugin/Marketplace env | **PASS** (rejected if `=1`) | Platform config |
| Audit logs (live appliance) | **NOT PROVEN** | Requires WS log inspection |

**Security approval for Plugin Runtime gate:** **CONDITIONAL** — hermetic fences green; **live** security approval **pending** Founder/Ops on appliance.

---

## 6. Recovery validation

| Check | Result |
|---|---|
| Architecture doctrine: no automatic inference resume on boot | **Documented PASS** (SoR / checklist) |
| Hermetic process restart of live Core/Spark | **NOT RUN** (no live services) |
| Workspace recovery counters on appliance | **NOT RUN** |
| Pipeline sticky-fail after restore | **NOT RUN** |
| Flag-off rollback (`PILOT` / product flags → 404) | **PASS** in smokes |

**Recovery approval for Plugin Runtime gate:** **NOT APPROVED** (live restart/restore unproven from this host).

---

## 7. Known issues

1. **Live deployment unreachable** from current engineering network (WS DNS + public origin 530).  
2. Hermetic pilot **warns** when WR enabled without `SIL_BASE_URL` (expected degraded path).  
3. Spark-backed topologies **skipped** without `SHINRAI_SPARK_URL` in hermetic env.  
4. Production Checklist still open: Founder live pilot, ACL acknowledgement, ops runbook link, `wr_*` backup drill, GA checklist.  
5. Desktop Experience / full `test:workspace` deep suite not re-run in full in this session (targeted smokes used).  
6. Calendar OAuth / live Gmail / live Factory CAD / live ASR minutes not exercised.

---

## 8. Critical blockers

| Blocker | Blocks |
|---|---|
| **B1** Live WS / public origin unavailable from pilot executor | Live Enterprise Pilot **success** claim |
| **B2** Founder-attended appliance sign-off missing | Production Checklist §6b; Decision Packet live validation |
| **B3** Live security + recovery + performance not measured on appliance | Plugin Runtime success criteria |
| **B4** Founder Option **B** not signed | Phase 7.1 coding authorization |

No hermetic **critical functional failures** (0 failed checks in full pilot report).

---

## 9. Plugin Runtime readiness

| Success criterion | Status |
|---|---|
| ✓ Live pilot successful | **FAIL / BLOCKED** (live unreachable; hermetic ≠ live) |
| ✓ No critical blockers | **FAIL** (B1–B4) |
| ✓ Security approved | **PARTIAL** — hermetic only |
| ✓ Recovery approved | **NO** |
| ✓ Performance approved | **NO** (live) |
| ✓ Founder signs Option B | **NO** (pending) |

**Plugin Runtime:** remains **CLOSED**.  
**Marketplace:** remains **CLOSED**.  
**Third-party execution:** remains **FORBIDDEN**.

---

## 10. Founder Go / No-Go

| Decision | Recommendation |
|---|---|
| Claim “Live Enterprise Pilot complete on production” | **NO-GO** |
| Open Phase 7.1 Plugin Runtime | **NO-GO** |
| Keep Plugin Runtime / Marketplace closed | **GO** |
| Accept hermetic enterprise-flag evidence as regression baseline | **GO** |
| Next action | Restore WS/tunnel access → Founder-attended live pilot on appliance → re-file this report with live sections green → then reconsider Option **B** |

### Eng statement

Hermetic and programme smokes demonstrate the **frozen first-party platform** still integrates under enterprise-like flags with **zero pilot failures**. That is necessary but **not sufficient** for Plugin Runtime. Per the programme brief and Founder Decision Packet, Phase 7.1 must not open until **live** pilot success and Founder Option **B**.

---

## 11. How to complete the live half (Founder / Ops)

On the WS appliance (`/home/dev/projects/shinrai-ws`), with product up:

1. Ensure Cloudflare origin healthy (`/health` → phase/flags).  
2. Enable pilot flags in a **controlled** env (not default production GA).  
3. `POST /agent/pilot/run` with corporate JWT; archive JSON.  
4. Exercise Desktop + one real meeting / factory / brain path in browser.  
5. Restart Core; confirm **no** auto inference resume; WR recovery counters.  
6. Foreign-tenant probes for isolation.  
7. Founder signs live pilot + Decision Packet Option A or B.

---

## 12. STOP

**Live Enterprise Pilot report is COMPLETE** (honest: hermetic PASS · live BLOCKED).

- Do **not** begin Plugin Runtime.  
- Do **not** implement Marketplace.  
- Do **not** implement Enterprise Collaboration.  

**Await explicit Founder approval** before Phase 7.1.
