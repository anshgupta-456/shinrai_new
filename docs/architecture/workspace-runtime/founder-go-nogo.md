---
title: Workspace Runtime — Founder Go / No-Go Recommendation
date: 2026-08-07
status: decision-request
authority: WR ARB 2026-08-07 · Platform Stabilization Programme
---

# Founder Go / No-Go Recommendation

---

## 1. Context

WR-1…WR-8 are **complete**. ARB issued **CONDITIONAL GO** to stabilize a Beta foundation (score **78/100**). This programme delivered **documentation and audits only** — no code, no WR-9.

---

## 2. Recommendations

| Decision | Recommendation | Rationale |
|---|---|---|
| Accept Stabilization docs as SoR | **GO** | Canonical engineering map now in-repo |
| Keep `SHINRAI_WORKSPACE_RUNTIME` default **OFF** | **GO** | Beta; ACL/soak incomplete |
| Prefer Pipeline as execution path (docs) | **GO** | ARB + WR-7/8 alignment |
| Claim Production GA / default-on | **NO-GO** | ACL, metrics, soak unmet |
| Start WR-9 Plugin Runtime | **NO-GO** | ARB stop; needs Founder programme pick |
| Start Marketplace | **NO-GO** | Depends on plugins |
| Start Developer Runtime | **NO-GO** | Needs sandbox/ACL entry criteria |
| Start Execution Graph (free-form) | **NO-GO** | OAD-P4-4; only static chains if later OAD |
| Authorize WR-S hardening brief (ACL/metrics/orphans) | **CONDITIONAL GO** | Next *coding* programme only if Founder wants pre-GA harden |

---

## 3. Ask of the Founder

Please rule **one** of:

| Option | Meaning |
|---|---|
| **A — ACCEPT stabilization** | Ratify docs SoR; freeze WR architecture; flag stays OFF |
| **B — ACCEPT + authorize WR-S** | Same as A, plus allow a hardening implementation brief (ACL/metrics) — still not WR-9 plugins |
| **C — HOLD** | Docs informative only; no further WR work |
| **D — SELECT next programme** | Name exactly one from [Future Roadmap](future-roadmap.md) with entry criteria |

---

## 4. Signature block

| Field | Value |
|---|---|
| Programme | Platform Stabilization (WR post-ARB) |
| Eng recommendation | **Option A** minimum; **Option B** if enterprise multi-user is near-term |
| WR-9 / Plugin / Marketplace / Dev Runtime / free-form Graph | **NO-GO** |
| Founder decision | _pending_ |
| Date | _pending_ |

---

## 5. STOP

No code. No architecture change. **Await Founder approval** before the next programme begins.
