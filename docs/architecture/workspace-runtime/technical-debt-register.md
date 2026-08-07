---
title: Workspace Runtime — Technical Debt Register
date: 2026-08-07
status: register
authority: WR ARB
---

# Technical Debt Register

!!! note "No implementation in this programme"
    Catalogue only. Owners are roles, not assignments of work.

---

## Register

| ID | Item | Class | Priority | Risk | Owner | Blocking GA? |
|---|---|---|---|---|---|---|
| TD-1 | Triple execution façade (`execute` / `pipeline` / `tool/invoke`) | Design | P1 | Operator confusion; cancel asymmetry | Core BE | Partial |
| TD-2 | Route naming `/agent/agent/:id` under `/agent` mount | API | P2 | DX confusion | Core BE | No |
| TD-3 | No SQL FOREIGN KEYs | Persistence | P2 | Orphans after manual/ partial failure | Core BE | Partial |
| TD-4 | Shallow ACL (no member/admin/service) | Security | P0 | Multi-user enterprise gap | Core BE + Auth | **Yes** |
| TD-5 | Scheduler mutators void principal (attribution only) | Security | P1 | Weak audit/authz | Core BE | Yes |
| TD-6 | Missing coordinator_paused / destroyed / assignment_* events | Events | P3 | UX/telemetry gaps | Core BE | No |
| TD-7 | No WR-specific metrics / health keys | Ops | P1 | Blind ops | Ops + BE | Yes |
| TD-8 | OS-001 / WR-002 stronger in chat than signed repo SoR | Docs | P1 | Authority drift | Founder + Docs | Partial |
| TD-9 | Coordinator progress SQL bypasses Scheduler list API | Coupling | P3 | Encapsulation leak | Core BE | No |
| TD-10 | projects ↔ lifecycle lock helper coupling | Code | P3 | Refactor pressure | Core BE | No |
| TD-11 | No Idempotency-Key on creates | API | P2 | Duplicate resources on retry | Core BE | Partial |
| TD-12 | No chaos/soak suite | Test | P1 | Unknown restart behaviour at load | QA + Ops | **Yes** |
| TD-13 | Capability gaps vs Cursor-class (fs/git/terminal/LSP) | Product | — | Not debt — deferred programmes | Founder | N/A (by design) |

---

## Deferred work (explicitly not WR-9)

| Item | Why deferred |
|---|---|
| Plugin Runtime | ARB NO-GO until stabilization + Founder go |
| Marketplace | Depends on plugins + signing |
| Developer Runtime | Separate programme; ToolPort/MCP posture |
| Execution Graph UI/engine | Forbidden free-form DAG; static chains only if OAD later |
| SQL FK migration | Optional hardening, not feature |

---

## Future improvements (non-blocking)

- Prefer Pipeline in all smokes; mark execute legacy in OpenAPI/comments when added  
- Orphan report script  
- Evidence-based indexes  
- Stronger event payloads for FE  

---

## Non-blocking debt policy

Items marked **No** under Blocking GA may ship in Beta.  
Items marked **Yes** require Founder-visible mitigation before GA claim.
