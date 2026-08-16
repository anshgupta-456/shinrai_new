---
title: Phase 7 — Founder Decision Packet
description: >-
  Governance packet for Phase 7 (Extension SDK + ARB). Documentation only.
  No Plugin Runtime. No Marketplace. No third-party execution. No architecture change.
date: 2026-08-07
status: decision-request
authority: >-
  OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · WR SoR · Platform Integration ·
  Pilot Validation · Extension SDK 1.0.0 · Extension ARB 7.0.5 · Production Checklist
---

# Phase 7 — Founder Decision Packet

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Nature:** **DOCUMENTATION ONLY · GOVERNANCE**  
> **Code / architecture changes in this packet:** **NONE**  
> **Plugin Runtime / Marketplace / third-party execution:** **DO NOT EXIST**

!!! danger "Hard STOP"
    After this packet is filed, engineering **STOPS** on Phase 7 implementation.
    Phase 7.1 (Plugin Runtime) opens **only** on explicit Founder signature below.
    Marketplace and Enterprise Collaboration remain **out of scope**.

---

## 1. Executive Summary

Shinrai’s Phase 3–6 platform programmes and Phase 7.0 / 7.0.5 extension **specification** work are **complete as source programmes**. The product OS path law (Desktop → Core → WR → Pipeline → Recipe → Tool → ToolPort → product runtime → SIL → Spark) is documented and flag-gated. The Extension SDK freezes what is public vs internal; the Extension ARB designs how plugins *would* run later — **without implementing them**.

**What is true today**

- First-party platform surface is **architecturally assembled** (Spark · SIL · WR · Dev · Desktop · product intelligence · platform integration · hermetic pilot suites · SDK freeze · ARB design).  
- Feature flags default **OFF** for experimental planes.  
- `executable_by_extension` is **false**; `SHINRAI_PLUGIN_RUNTIME=1` remains **forbidden**.  
- Production **GA / default-on** is **not** claimed. Live Founder-attended pilot and several ops/ACL checklist items remain open.

**What is not true today**

- Plugin loading, sandbox host, Marketplace, or any third-party code execution.  
- Production Validation as a **live appliance proof** (hermetic suites exist; WS/appliance Founder pilot pending).  
- Founder-signed acceptance of the ARB threat model / sandbox / package format as *approved for coding*.

**Ask:** Choose one of Options **A–D** in §7 and sign §11. Eng recommendation: **Option A**, or **Option D** if customer pilots are the near-term priority — **not** Option B until live pilot + security capacity catch up.

---

## 2. Architecture Status

### 2.1 Authority order (binding)

1. OAD-SHINRAI-OS-001  
2. OAD-SIL-WR-002  
3. Workspace Runtime Source of Record  
4. Platform Integration SoR  
5. Production Validation Report (Phase 6.6)  
6. Extension SDK Specification (Phase 7.0, contract `1.0.0`)  
7. Extension Architecture Review / ARB (Phase 7.0.5)  
8. Production Checklist  

### 2.2 Maturity evaluation

| Dimension | Assessment | Notes |
|---|---|---|
| 1. Architecture maturity | **Strong (Beta)** | Path law held; programmes flag-isolated; fences against Plugin/Marketplace/Planner |
| 2. Security readiness (platform) | **Partial–Strong** | Moat, Edu⟂Corp, fail-closed auth, internal inventory; ACL gaps and live soak open |
| 3. Operational readiness | **Partial** | Hermetic validation + docs; ops runbook link, backup drills, live pilot pending |
| 4. Extension readiness | **Spec-complete / Runtime-absent** | SDK + ARB done; no host |
| 5. API stability | **Frozen at 7.0** | Public/internal inventories + event contract |
| 6. SDK completeness | **Complete for freeze** | Auth, errors, pagination, streaming, versioning, discovery |
| 7. Capability model | **Finalized as catalogue** | Definitions only; Founder-gated adds |
| 8. Permission model | **Finalized for Phase 7** | Extension principal denied |
| 9. Threat model | **Documented; not Founder-approved for coding** | ARB threat model filed; signature pending |
| 10. Deployment readiness | **Pilot-capable; not GA** | Profiles exist; default-on NO-GO |

### 2.3 Path law (unchanged)

Desktop / FE → **Core BE** → Workspace Runtime → Pipeline → Recipe → Tool → ToolPort → (Meetings / Factory / GBrain / Dev) → SIL → Spark.  
Clients never receive Spark/SIL tokens. Plugins (future) never call Spark/SIL/`/internal/*` directly.

---

## 3. Completed Programmes

| Programme | Status | Evidence class |
|---|---|---|
| Spark Runtime | ✓ Complete (frozen except critical fixes) | SoR / prior phase exit |
| SIL | ✓ Complete (frozen except critical fixes) | SoR / prior phase exit |
| Workspace Runtime (WR-1…WR-8) | ✓ Complete (Beta; flag default OFF) | WR SoR · stabilization docs |
| Developer Runtime | ✓ Complete | Phase 6 Wave 1–2 |
| Desktop Experience | ✓ Complete | Phase 6 Wave 3 |
| Developer Intelligence | ✓ Complete | Phase 6 Wave 4 |
| Meeting Intelligence | ✓ Complete | Programme B |
| Factory Intelligence | ✓ Complete | Programme C |
| Brain Intelligence | ✓ Complete | Programme D |
| Platform Integration | ✓ Complete | Phase 6.5 |
| Pilot Validation | ✓ Complete (hermetic) | Phase 6.6; live Founder pilot **open** |
| Extension SDK | ✓ Complete | Phase 7.0 contract `1.0.0` |
| Extension ARB | ✓ Complete (design docs) | Phase 7.0.5 |
| Plugin Runtime | ✗ **Does not exist** | Forbidden until Founder GO |
| Marketplace | ✗ **Does not exist** | NO-GO |
| Third-party execution | ✗ **Does not exist** | — |

---

## 4. Remaining Risks

### 4.1 Production blockers

| Blocker | Severity | Mitigation / gate |
|---|---|---|
| Founder-attended live pilot on WS / appliance not signed | High | Complete checklist §6b live item |
| GA checklist unmet (ACL, soak, metrics, Founder GA) | High | Keep flags OFF; no default-on claim |
| WR release checklist items (SIL warm, backup, smoke, rollback) often environment-local | Medium | Controlled flag-on only |
| ACL gaps / trusted-tenant posture not Founder-acknowledged | Medium | Explicit Founder note or implement ACL programme |
| Ops runbook not linked from deploy docs | Medium | Doc link + on-call brief |
| Backup/restore drill including `wr_*` | Medium | Include in next restore drill |

### 4.2 Security risks

| Risk | Severity | Notes |
|---|---|---|
| Opening Plugin Runtime before sandbox + signing exist | Critical | Keep closed (this packet) |
| Critical caps to third parties (`terminal.exec`, `git.write`) | Critical | ARB: deny in 7.1 v1 third-party tier |
| In-process plugin load in Core | Critical | ARB: rejected |
| Secret leakage if env passthrough to workers | Critical | ARB: explicit deny list |
| Edu⟂Corp regression under new surfaces | High | Mutation tests + pilot isolation suite (hermetic done; live pending) |
| Unsigned / supply-chain packages (future) | High | Signing + revocation required before Marketplace |

### 4.3 Operational risks

| Risk | Severity | Notes |
|---|---|---|
| Flag sprawl / dependency mistakes | Medium | Platform Integration flag validation |
| WR/SIL degraded paths misunderstood on-call | Medium | Runbook + 503 meaning |
| Crash-sticky pipelines after restore | Medium | DR checklist: no blind re-pipeline |
| Metrics gaps for WR / plugins | Medium | GA / 7.1 ops model |

### 4.4 Compatibility risks

| Risk | Severity | Notes |
|---|---|---|
| Clients depending on experimental prefixes | Medium | Document flag-off → 404 |
| Recipe ID drift vs closed catalogues | Medium | SDK catalogues pinned to SoR |
| Premature SDK MAJOR without migration window | Medium | Versioning policy |

### 4.5 Support risks

| Risk | Severity | Notes |
|---|---|---|
| Customer expects Marketplace / plugins now | Medium | Communicate: freeze only; no runtime |
| Support burden of many experimental flags | Medium | Deploy profiles (`development` / `single_user` / `enterprise`) |
| JA+EN disclosure for future plugin grants | Low–Medium | Required in ARB UX design |

### 4.6 Governance risks

| Risk | Severity | Notes |
|---|---|---|
| Informal start of 7.1 without signature | Critical | This packet + hard STOP |
| Scope creep to Planner / Execution Graph / Dynamic DAG | High | Explicitly NO-GO |
| Treating hermetic pilot as live production proof | High | Checklist separates them |
| Docs without Founder ratification treated as GA | High | Sign-off block |

---

## 5. Plugin Runtime Readiness Matrix

| Prerequisite | Status | Rationale |
|---|---|---|
| Public API freeze | **COMPLETE** | Phase 7.0 inventories + integrity tests |
| Capability model finalized | **COMPLETE** | Closed catalogue; `executable_by_extension: false` |
| Permission model finalized | **COMPLETE** | Extension principal denied in Phase 7 |
| Event contract frozen | **COMPLETE** | Public SSE + Desktop prefixes + internal rules |
| SDK versioning defined | **COMPLETE** | Semver contract `1.0.0` / API `v1` |
| Threat model approved | **PARTIAL** | ARB threat model **documented**; Founder **signature pending** → not approved for coding |
| Sandbox architecture approved | **PARTIAL** | ARB sandbox **specified**; Founder **signature pending** |
| Package format approved | **PARTIAL** | ARB package format **specified**; Founder **signature pending** |
| Operational model approved | **PARTIAL** | ARB ops model **specified**; Founder **signature pending** |
| Production validation complete | **PARTIAL** | Hermetic Phase 6.6 **COMPLETE**; live Founder-attended pilot **BLOCKED/open** |

**Aggregate Plugin Runtime coding readiness:** **BLOCKED** until Founder selects Option B (or equivalent) **and** PARTIAL items above are signed or explicitly waived in writing.

---

## 6. Production Readiness Matrix

| Gate | Status | Notes |
|---|---|---|
| Beta (WR docs + fences + flag OFF) | **PARTIAL → near COMPLETE** | ACL acknowledgement / ops link / wr backup drill open |
| Controlled flag-on release | **PARTIAL** | Environment-specific checklist §2 |
| Platform Integration soak | **PARTIAL** | Source complete; Founder soak open |
| Hermetic pilot validation | **COMPLETE** | Phase 6.6 suites |
| Live Founder pilot | **BLOCKED / pending** | Checklist §6b |
| Production GA / default-on | **BLOCKED** | Checklist §3 NO-GO |
| Extension SDK (spec) | **COMPLETE** | Not a runtime |
| Extension ARB (design) | **COMPLETE** | Not a runtime |
| Plugin Runtime | **BLOCKED** | Does not exist |
| Marketplace | **BLOCKED** | Does not exist |

---

## 7. Founder Decision Options

Choose **exactly one**:

### Option A — Accept Phase 7.0; keep Plugin Runtime closed; begin enterprise pilots

- Ratify Extension SDK freeze (`1.0.0`) and Extension ARB docs as SoR.  
- **Do not** authorize Phase 7.1 coding.  
- Proceed with **enterprise / customer pilots** on first-party platform (flags as Founder directs).  
- Marketplace / Enterprise Collaboration remain closed.  

### Option B — Accept Phase 7.0; authorize Phase 7.1 Plugin Runtime implementation brief

- Same ratification as A.  
- Authorize an **implementation brief** (and subsequent coding) for Plugin Runtime **under** the ARB (out-of-process sandbox, capability mediation, no Marketplace).  
- Eng still recommends denying third-party `terminal.exec` / `git.write` in v1.  

### Option C — Request revisions to the ARB before any implementation

- Phase 7.0 freeze may stand.  
- Founder lists required ARB amendments.  
- **No** 7.1 coding until amended ARB is re-filed and signed.  

### Option D — Pause Phase 7; focus on customer pilots and production hardening

- Treat 7.0 / 7.0.5 as informative SoR but **de-prioritize** extension programme.  
- Capacity goes to live pilot, ACL/ops/backup/GA checklist items, customer hardening.  
- Plugin Runtime stays closed.  

---

## 8. Engineering Recommendation

**Primary recommendation: Option A.**

**Acceptable alternative if pilot pressure dominates: Option D.**

**Do not automatically recommend Option B.**

### Justification

| Lens | Why A (or D), not B now |
|---|---|
| **Architecture** | Platform composition is mature enough to **pilot first-party** value; extension host is net-new attack surface and process model. |
| **Security** | Threat model / sandbox / signing are designed but **not Founder-approved** and **not implemented**; opening 7.1 before live isolation proof increases blast radius. |
| **Operations** | Live Founder pilot, ops runbook linkage, WR backup drill, and GA metrics remain open — supportability of plugins would outrun ops maturity. |
| **Maintainability** | Frozen SDK + closed catalogues are a clean pause point; coding 7.1 now forks attention from hardening. |
| **Supportability** | Customers can be given a clear story: “extension contract frozen; no third-party execution yet.” Option B invites premature Marketplace expectations. |

**If Founder later chooses B:** require written waiver or completion of live pilot + signature on threat/sandbox/package/ops ARB sections, and keep Marketplace / Planner / Execution Graph **NO-GO**.

---

## 9. Required Approvals

| Approval | Owner | Required for |
|---|---|---|
| This Decision Packet (Option A–D) | Founder | Any next programme |
| Extension ARB SoR ratification | Founder | Treating ARB as binding design |
| Live pilot sign-off | Founder + Ops | Claiming production validation beyond hermetic |
| ACL trusted-tenant acknowledgement **or** ACL programme | Founder | Honest Beta→enterprise multi-user claims |
| Phase 7.1 implementation brief | Founder (Option B only) | Plugin Runtime coding |
| GA APPROVE | Founder | Default-on production |
| Marketplace programme | Founder (future brief) | Catalogue / billing / publish |

---

## 10. Next Approved Programme (if any)

| If Founder chooses… | Next approved programme |
|---|---|
| **A** | Enterprise / customer **pilots** on first-party platform + close open Production Checklist live/ops items. Phase 7.1 **not** opened. |
| **B** | **Phase 7.1 Plugin Runtime implementation brief** (then coding under ARB). Marketplace still closed. |
| **C** | **ARB revision** programme only (docs). |
| **D** | **Production hardening + customer pilots** (ACL/ops/backup/soak). Phase 7 implementation paused. |

**Default Eng path pending signature:** treat as **no new coding programme** for plugins; continue only Founder-directed pilot/hardening work outside Plugin Runtime.

---

## 11. Signature block

| Field | Value |
|---|---|
| Document | Phase 7 Founder Decision Packet |
| Date filed | 2026-08-07 |
| Eng recommendation | **Option A** (alt **D** if pilot/hardening priority) |
| Plugin Runtime | **NO-GO** unless Option B signed |
| Marketplace | **NO-GO** |
| Enterprise Collaboration | **NO-GO** |
| Founder option selected | _A / B / C / D_ |
| Founder signature | _pending_ |
| Date signed | _pending_ |
| Amendments / waivers (if any) | _pending_ |

---

## 12. STOP

**Founder Decision Packet is COMPLETE.**

- Do **not** implement Plugin Runtime.  
- Do **not** implement Marketplace.  
- Do **not** implement Enterprise Collaboration.  
- Do **not** modify architecture under this packet.  

**Await explicit Founder approval** before opening Phase 7.1.
