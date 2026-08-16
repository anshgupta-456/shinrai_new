---
title: Founder Decision Block — Extension ARB (Phase 7.0.5)
date: 2026-08-07
status: decision-request
authority: Phase 7.0.5 Extension Architecture Review
---

# Founder Decision Block

---

## 1. Context

- Phase 7.0 **API Freeze & Extension SDK** is complete (contract `1.0.0`).  
- No Plugin Runtime, Marketplace, or third-party execution exists.  
- Phase 7.0.5 delivered **design-only** ARB documents under `docs/architecture/sdk/arb/`.  

Eng asks the Founder to rule on ratification and whether Phase 7.1 may begin later.

---

## 2. Eng recommendations

| Decision | Recommendation | Rationale |
|---|---|---|
| Accept 7.0.5 ARB as SoR for future plugins | **GO** | Lifecycle, package, sandbox, enforcement, threat model specified |
| Keep Plugin Runtime unimplemented until explicit 7.1 GO | **GO** | Hard stop honored |
| Keep Marketplace NO-GO | **GO** | Depends on 7.1 + checklist |
| Reject in-process plugin load in Core | **GO** | Escape / crash / secret risk |
| Deny third-party `terminal.exec` / `git.write` in 7.1 v1 | **GO** | Critical risk; Dev Runtime remains first-party |
| Start Phase 7.1 coding immediately | **NO-GO** | Needs signed Founder option below |
| Planner / Execution Graph / Dynamic DAG | **NO-GO** | Out of programme |

---

## 3. Ask of the Founder

Please choose **one**:

| Option | Meaning |
|---|---|
| **A — ACCEPT ARB** | Ratify 7.0.5 docs as SoR; freeze design; **do not** start 7.1 yet |
| **B — ACCEPT ARB + authorize 7.1 brief** | Same as A, plus allow an implementation brief / coding for Plugin Runtime under this ARB (still no Marketplace) |
| **C — ACCEPT ARB with amendments** | List required changes; hold 7.1 until amended docs land |
| **D — HOLD** | Docs informative only; no plugin programme |
| **E — REJECT** | Do not pursue third-party extensions; keep capability catalogue as documentation forever |

---

## 4. Signature block

| Field | Value |
|---|---|
| Programme | Phase 7.0.5 Extension Architecture Review (ARB) |
| Eng recommendation | **Option A** now; **Option B** only when pilot + security capacity ready |
| Plugin Runtime / Marketplace / third-party execution | **NO-GO** until Founder selects B (Runtime) or a future Marketplace brief |
| Founder decision | _pending_ |
| Date | _pending_ |
| Amendments (if C) | _pending_ |

---

## 5. STOP

No production code in 7.0.5.  

**Superseding governance ask:** sign the Phase 7 [Founder Decision Packet](../founder-decision-packet.md) (Options A–D).  

**Await explicit Founder approval** before Phase 7.1 (Plugin Runtime).
