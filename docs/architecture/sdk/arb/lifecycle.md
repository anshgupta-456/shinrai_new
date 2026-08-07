---
title: Plugin Lifecycle Specification
date: 2026-08-07
status: arb-design
authority: Phase 7.0.5 Extension ARB
---

# Plugin Lifecycle Specification

> **Design only.** No install/enable/execute path exists in production today.

---

## 1. States

```
                    ┌──────────┐
         install    │ staged   │  (bytes on disk / vault; not runnable)
                    └────┬─────┘
                         │ verify signature + manifest + SDK compat
                         ▼
                    ┌──────────┐
                    │ installed│  (registered; disabled by default)
                    └────┬─────┘
              enable │   │ uninstall
                     ▼   │
                ┌─────────┐
                │ enabled │◄──── disable
                └────┬────┘
                     │ crash / policy revoke
                     ▼
                ┌──────────┐
                │ disabled │──update──► staged' ──verify──► installed
                └────┬─────┘
                     │ uninstall
                     ▼
                ┌──────────┐
                │ purged   │  (artifacts + grants removed; audit retained)
                └──────────┘
```

| State | Runnable | Capabilities active |
|---|---|---|
| staged | no | no |
| installed | no | no |
| enabled | yes (only after 7.1) | granted set only |
| disabled | no | revoked / inactive |
| purged | no | none |

**Default after install:** `installed` + **disabled**. Enable is an explicit operator action.

---

## 2. Install

**Preconditions (design):**

- Operator authenticated; product scope known  
- Package present as signed artifact (see [package format](package-format.md))  
- Signature verifies against trusted publisher keys  
- Manifest parses; `shinrai_sdk` range intersects host contract  
- Declared capabilities ⊆ frozen catalogue  
- No forbidden capability / unrestricted `"*"` grant  
- Tenant disk quota / package size within limits  
- Plugin id + version not already installed (or update path used)

**Steps:**

1. Copy artifact into tenant-scoped plugin store (isolated path; not workspace tree)  
2. Verify signature + hash  
3. Parse + validate manifest  
4. Record registry row: `plugin_id`, version, hash, publisher, state=`installed`, enabled=false  
5. Emit audit `plugin.install`  
6. Do **not** start a process  

**Fail-closed:** any verify failure → leave no partial registry row (or mark `failed` and purge bytes).

---

## 3. Enable

**Preconditions:**

- State `installed` or `disabled`  
- Grants approved for declared capabilities (see [enforcement](capability-enforcement.md))  
- Critical capabilities require explicit human confirmation (and moat-style intent where applicable)  
- Host health OK; sandbox supervisor available (7.1+)  
- Product membership allows plugin for that SKU  

**Steps:**

1. Persist grant set + enable flag  
2. Spawn sandbox process (7.1) — **out of Core**  
3. Handshake: capability ticket, tenant/product fence, resource limits  
4. State → `enabled`  
5. Audit `plugin.enable`  

**Fail-closed:** spawn/handshake failure → remain `disabled`; no half-open IPC.

---

## 4. Disable

**Triggers:** operator action · policy · repeated crash · grant revoke · product switch denial · emergency kill.

**Steps:**

1. Signal sandbox orderly shutdown (timeout → SIGKILL design)  
2. Tear down IPC  
3. Mark grants inactive (retain for audit)  
4. State → `disabled`  
5. Audit `plugin.disable` with reason  

Enabled plugins must not survive Core restart without re-enable policy (design choice: **opt-in persist enable** with re-verify on boot).

---

## 5. Update

**Model:** side-by-side stage → verify → cutover · never overwrite running bytes.

1. Install new version as `staged` (new hash)  
2. Compatibility check vs SDK + prior grants  
3. If running: disable old  
4. Promote new to `installed`; migrate grants only if capability set is ⊆ prior or operator re-approves additions  
5. Optional enable  
6. Retain N prior versions for rollback (default design: last 2)  
7. Audit `plugin.update`  

**Breaking capability adds** require fresh human approval.

---

## 6. Rollback

1. Operator selects prior retained version  
2. Disable current  
3. Re-activate prior artifact (signature still valid)  
4. Restore prior grant snapshot if capabilities match; else re-approve  
5. Audit `plugin.rollback`  

If prior artifact missing or signature revoked → rollback **fails closed**.

---

## 7. Uninstall

1. Disable if enabled  
2. Revoke all grants  
3. Delete artifact bytes from plugin store  
4. Remove registry row (or soft-delete)  
5. **Retain** audit + grant history for compliance  
6. Audit `plugin.uninstall`  

Uninstall never deletes Core tenant data, workspace trees, or moat records.

---

## 8. Lifecycle invariants

1. No state transition skips signature/manifest validation where bytes change.  
2. Enable never implies unrestricted host access.  
3. Disable/uninstall never requires plugin cooperation (supervisor owns kill).  
4. Edu⟂Corp: plugin registry and store are namespaced by tenant × product.  
5. Phase 7.0: **none** of these transitions are implemented — this document is the contract for 7.1.
