---
title: Workspace Runtime — Production Readiness Checklists
date: 2026-08-07
status: checklist
authority: WR ARB CONDITIONAL GO
---

# Production Readiness Checklists

---

## 1. Beta checklist (current target)

WR-1…WR-8 may be called **Beta** when all are true:

- [x] SoR published (`Workspace-Runtime-Architecture.md`)  
- [x] Architecture fences green  
- [x] Feature flag default OFF in production env templates  
- [x] Boot recovery never auto-resumes inference  
- [x] Workspace test suite green  
- [x] Preferred execution path documented (Pipeline)  
- [ ] ACL gaps acknowledged by Founder (trusted-tenant posture)  
- [ ] Ops runbook linked from deploy docs  
- [ ] Backup/restore drill includes `wr_*` tables once  

**ARB:** Conditional GO to stabilize — Beta documentation programme fulfills the doc half.

---

## 2. Release checklist (flag-on in a controlled environment)

Before enabling `SHINRAI_WORKSPACE_RUNTIME=1` on a non-prod or pilot appliance:

- [ ] SIL warm and reachable from Core  
- [ ] Core + Factory DB backup taken  
- [ ] Recovery log verified on restart  
- [ ] Smoke: create workspace → project → agent → task → **pipeline**  
- [ ] Smoke: coordinator assign → cancel  
- [ ] Flag-off rollback rehearsed  
- [ ] On-call knows 503 degraded meaning  
- [ ] No FE hard-dependency on WR yet (or FE behind same flag)

---

## 3. GA checklist (NOT met — do not claim)

- [ ] ACL model (owner/member/admin) implemented + mutation-proven  
- [ ] Live soak (multi-day) with restart drills  
- [ ] Multi-tenant load / concurrency evidence  
- [ ] WR health/metrics exported  
- [ ] Orphan report in ops tooling  
- [ ] Single execution façade enforced in product UX  
- [ ] Docs ratified OADs filed as signed SoR in repo  
- [ ] Founder **GA APPROVE** signature  

Until then: **NO-GO for production default-on**.

---

## 4. Rollback checklist

- [ ] Set `SHINRAI_WORKSPACE_RUNTIME=0`  
- [ ] Restart Core BE  
- [ ] Confirm `/agent/workspace` → 404  
- [ ] Confirm chat/moat/SIL unaffected  
- [ ] Leave `wr_*` data in place  
- [ ] Record incident + whether DEGRADED was set  

---

## 5. Disaster recovery checklist

- [ ] Identify last good Core (+ Factory) sqlite-consistent snapshot  
- [ ] Restore to staging first if possible  
- [ ] Boot with WR flag on; capture recovery counters  
- [ ] Expect failed sticky pipelines/recipes/tools/assignments  
- [ ] Re-open workspaces; do **not** script blind re-pipeline of all tasks  
- [ ] Validate tenant isolation with foreign-tenant probes  
- [ ] Moat/auth secrets restored from secret store (not from DB dump alone)

---

## 6. Phase 6.5 Platform Integration checklist

- [x] Cross-product navigation API  
- [x] Unified search aggregation  
- [x] Notifications + activity + cross-refs  
- [x] Dashboard · permissions · flags · config · profiles  
- [x] Health / metrics / performance / recovery / security endpoints  
- [x] Architecture fences + forbidden-programme guard  
- [x] `GET /health` exposes `phase` + `flags`  
- [ ] Founder soak with `SHINRAI_PLATFORM_INTEGRATION=1` on pilot  
- [ ] Ops runbook link from deploy docs  

---

## 6b. Phase 6.6 Pilot & Production Validation checklist

- [x] E2E workflow validation suite  
- [x] Cross-product integration suite  
- [x] Multi-user / isolation suite  
- [x] Deployment topology suite (local · laptop+Spark · enterprise · GPU)  
- [x] Architecture fences  
- [x] `POST /agent/pilot/run` report  
- [ ] Founder-attended live pilot on WS / appliance  
- [x] Hermetic enterprise-flag pilot evidence (2026-08-07) — see Live Enterprise Pilot Report  
- [ ] Live appliance sections of Live Enterprise Pilot Report green  
- [x] API Freeze / Extension SDK programme (Phase 7) — specs only  

---

## 6c. Phase 7 API Freeze & Extension SDK checklist

- [x] Public API inventory (REST · SSE · recipes · tools)  
- [x] Internal API inventory (never-public)  
- [x] SDK conventions (auth · errors · pagination · streaming · versioning)  
- [x] Capability model (definitions only; `executable_by_extension: false`)  
- [x] Permission model (no unrestricted plugins; extension principal denied)  
- [x] Event contract freeze  
- [x] Docs under `docs/architecture/sdk/`  
- [x] Read-only `GET /agent/sdk/v1/*` (`SHINRAI_EXTENSION_SDK=1`)  
- [x] Integrity tests (no internal leak · no extension execution)  
- [ ] Founder approval for Phase 7.1 Plugin Runtime  

---

## 6d. Phase 7.0.5 Extension Architecture Review (ARB) checklist

- [x] Extension Architecture Review (executive)  
- [x] Plugin lifecycle specification  
- [x] Package format (manifest · signature · capabilities)  
- [x] Sandbox specification (process · IPC · FS · network · limits)  
- [x] Capability enforcement model (grant · revoke · audit · runtime)  
- [x] Version compatibility model  
- [x] Threat model (supply chain · secrets · escalation)  
- [x] Operational model (logs · metrics · crash · health)  
- [x] Marketplace readiness checklist (docs only)  
- [x] Founder decision block  
- [x] Phase 7 Founder Decision Packet filed (`docs/architecture/sdk/founder-decision-packet.md`)  
- [ ] Founder signature on Decision Packet (Option A–D)  
- [ ] Founder signature on decision block  

---

## 7. Sign-off block

| Gate | Owner | Date | Result |
|---|---|---|---|
| Beta docs complete | Eng | 2026-08-07 | PASS (this programme) |
| Phase 6.5 integration | Eng | 2026-08-07 | PASS (source) |
| Phase 6.6 pilot validation | Eng | 2026-08-07 | PASS (hermetic) |
| Phase 7 API Freeze & SDK | Eng | 2026-08-07 | PASS (specs + read-only manifest) |
| Phase 7.0.5 Extension ARB | Eng | 2026-08-07 | PASS (design docs only) |
| Phase 7 Founder Decision Packet | Eng | 2026-08-07 | FILED — await Founder signature |
| Live Enterprise Pilot (hermetic) | Eng | 2026-08-07 | PASS (32/0; smokes green) |
| Live Enterprise Pilot (WS/public) | Eng | 2026-08-07 | **BLOCKED** — origin/WS unreachable |
| Pilot flag-on | Ops + Founder | — | Pending |
| GA | Founder | — | **NO-GO** until checklist §3 |
| Phase 7.1 Plugin Runtime | Founder | — | **NO-GO** — live pilot + Option B required |
