---
title: Workspace Runtime — Enterprise ACL Audit
date: 2026-08-07
status: audit-only
authority: OAD-SIL-WR-002 · WR ARB
---

# Enterprise ACL Audit

!!! warning "No implementation"
    This document inventories **as-implemented** permissions and **gaps**. No ACL code changes here.

---

## 1. Identity model (today)

| Primitive | Source | Used by WR? |
|---|---|---|
| Principal (`sub`) | Core JWT | Yes — `principalOf` |
| Tenant (`tid`) | Core JWT | Yes — `tenantOf` · plane queries |
| Product | `x-shinrai-product` header | Yes — `productOf` · Edu⟂Corp |
| Workspace owner | `owner_principal_id` on workspace | Yes — destroy gated |
| Project owner | `owner_principal_id` on project | Yes — destroy gated |
| Agent owner | `owner_principal_id` on agent | Yes — destroy + some mutates |
| Task owner | `owner_principal_id` on task | Recorded; **weakly enforced** on mutates |
| Coordinator owner | `owner_principal_id` | Recorded; **weakly enforced** on mutates |

**Roles named in WR-002 intent but not first-class in WR code today:**

`member` · `admin` · `operator` · `service` — **not implemented** as WR RBAC enums.

Effective roles today ≈:

| Effective role | How obtained |
|---|---|
| **Authenticated tenant member** | Valid JWT + product membership |
| **Resource owner** | `principal_id === owner_principal_id` (selected destroy paths) |
| **Same-tenant peer** | Any principal in same tenant×product can often mutate non-destroy paths |

---

## 2. Permission matrix (as-implemented)

Legend: **Y** = allowed when auth+ns match · **O** = owner-only · **T** = tenant×product isolation only · **—** = N/A · **G** = gap vs enterprise intent

| API family | Create | Read | Update/Patch | Lifecycle mutate | Destroy/Delete | Cancel |
|---|---|---|---|---|---|---|
| Workspace | T | T | — | T | **O** | — |
| Project | T | T | T | T | **O** | — |
| Artifact / relationship | T | T | — | T | T | — |
| Agent | T | T | T | **O**/T mix | **O** | **O**/T |
| Task / scheduler | T | T | T (principal often void) | T | — | T |
| Recipe execute | T | T | — | T | — | T |
| Tool invoke | T | T | — | T | — | T |
| Pipeline | T | T | — | T | — | T |
| Coordinator | T | T | T | T | T* | T |

\* Coordinator destroy blocked while coordinating/paused (state gate), not a full RBAC admin role.

---

## 3. Role intent vs reality

| Role (target) | Intended (WR-002) | Reality (WR-8) | Gap |
|---|---|---|---|
| **owner** | Full control of owned resources | Enforced mainly on **destroy** (workspace/project/agent) | G — not uniform on patch/cancel/start |
| **member** | Work inside workspace; no destroy | Any same-tenant principal ≈ member with broad mutate | G — no membership table for WR |
| **admin** | Tenant WR admin | Absent | G |
| **operator** | Ops bootstrap / support | Uses Core operator auth only; no WR-scoped ops role | G |
| **service** | Machine principals for automation | Absent (no service ACL) | G |

---

## 4. Findings (priority)

| ID | Severity | Finding |
|---|---|---|
| ACL-1 | **High** | Same-tenant non-owner can typically start/cancel tasks, pipelines, coordinators |
| ACL-2 | **High** | No workspace membership / ACL table — workspace is not a permission boundary beyond tenant×product |
| ACL-3 | **Medium** | Scheduler mutators often `void principalId` (audit attribution only) |
| ACL-4 | **Medium** | Coordinator cancel may attempt agent cancel subject to agent owner asserts — inconsistent outcomes |
| ACL-5 | **Low** | No `admin` / `service` principals for break-glass or automation |
| ACL-6 | **Info** | Edu⟂Corp product wall remains intact (header-bound) — keep |

---

## 5. Recommendations (no code)

1. Define a WR ACL model in a future **hardening brief** (not WR-9): workspace members + roles.  
2. Enforce owner-or-member on **all** mutates; owner-or-admin on destroy.  
3. Add explicit service tokens only via Core auth — do not invent WR auth.  
4. Keep Edu⟂Corp product separation sacred.  
5. Until then: treat WR as **single-operator / trusted-tenant** Beta surface; do not market as multi-user enterprise ACL.

---

## 6. Founder decision needed

Approve ACL hardening as a **pre-GA gate**, or accept trusted-tenant Beta posture with documented residual risk.
