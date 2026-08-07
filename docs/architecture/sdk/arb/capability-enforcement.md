---
title: Capability Enforcement Model
date: 2026-08-07
status: arb-design
authority: Phase 7.0.5 Extension ARB
---

# Capability Enforcement Model

> Builds on Phase 7.0 [capability reference](../capability-reference.md) and [permission model](../permission-model.md).  
> **Design only** — `executable_by_extension` remains `false` until 7.1 + Founder GO.

---

## 1. Principles

1. **Deny by default** — missing grant ⇒ RPC rejected.  
2. **Closed catalogue** — unknown capability id ⇒ install/enable reject.  
3. **No wildcards** — never `capabilities: ["*"]`.  
4. **Least privilege** — optional caps not granted until requested + approved.  
5. **Mediation** — plugins never hold raw product credentials.  
6. **Risk tiers** drive approval UX (low/medium/high/critical).

---

## 2. Grant

**Grant object (design):**

```text
grant_id, tenant_id, product, plugin_id, capability_id,
scope (optional resource selectors),
granted_by (principal), granted_at, expires_at?,
grant_epoch, human_confirmed (bool), moat_bound (bool)
```

**Flow:**

1. Manifest declares required + optional capabilities.  
2. On enable, UI shows risk-tiered list (EN/JA).  
3. Operator approves subset (≥ all required).  
4. Critical (`terminal.exec`, `git.write`) require explicit typed confirm; design may bind to moat-style intent for irreversible effects.  
5. Core persists grants; bumps `grant_epoch`.  
6. Audit `capability.grant`.

**Scope examples (future):** meeting ids, workspace ids, path prefixes — never broader than first-party ACL would allow the same user.

---

## 3. Revoke

| Trigger | Effect |
|---|---|
| Operator revoke one cap | Cap inactive; in-flight RPC fails; epoch bump |
| Operator disable plugin | All caps inactive |
| Policy / threat response | Immediate kill + revoke |
| Product switch / membership loss | Revoke product-scoped grants |
| Expiry | Soft revoke |

Revoke is **synchronous** from the plugin’s perspective: next IPC check fails.  
Audit `capability.revoke`.

---

## 4. Audit

Every grant, revoke, enable, disable, denied RPC, and critical capability use emits an append-only audit record:

| Field | Notes |
|---|---|
| timestamp | UTC |
| tenant × product | fence |
| actor | user / system / policy |
| plugin_id + version | |
| capability_id | |
| decision | allow / deny |
| reason | |
| request_id | correlate with logs |

Audit is **not** deletable by the plugin. Retention follows tenant backup policy.

---

## 5. Runtime checks

On each IPC capability call:

1. Plugin state == `enabled`  
2. `grant_epoch` matches  
3. Capability granted and not expired  
4. Tenant/product match token/context  
5. Resource scope allows target  
6. Rate / quota limits  
7. Broker maps to **public/experimental** Core path only — never internal inventory  

Deny ⇒ structured error `capability_denied` + audit. No stack traces to plugin.

---

## 6. Risk policy matrix (design)

| Risk | Enable UX | Runtime |
|---|---|---|
| low | checkbox | allow if granted |
| medium | checkbox + summary | allow if granted |
| high | confirm dialog | allow if granted; elevated audit |
| critical | typed confirm / moat-class | allow only if `human_confirmed`; consider per-invocation prompt for exec |

**Recommendation:** Third-party tier **cannot** receive `terminal.exec` or `git.write` in 7.1 v1 (hard deny even if declared). Revisit as “trusted publisher” tier under Founder approval.

---

## 7. Relationship to Phase 7.0 freeze

Phase 7.0 documents capabilities as definitions with `executable_by_extension: false`.  
Phase 7.1 may flip execution **only** behind Plugin Runtime + this enforcement model — not by silently widening public REST.
