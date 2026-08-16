---
title: Phase 7.0.5 — Extension Architecture Review (ARB)
description: >-
  Design-only Architecture Review Board for a future Plugin Runtime.
  No production code. No Plugin Runtime. No Marketplace. No third-party execution.
date: 2026-08-07
status: arb-design
authority: Phase 7.0 Extension SDK Freeze (contract 1.0.0) · Founder Phase 7.0.5 brief
---

# Phase 7.0.5 — Extension Architecture Review (ARB)

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Programme:** Extension Architecture Review  
> **Nature:** **DESIGN AND DOCUMENTATION ONLY**  
> **Contract authority:** Phase 7.0 SDK Freeze `1.0.0`  
> **Hard STOP:** No Plugin Runtime · No Marketplace · No load/execute/sandbox code

!!! danger "Not implementation"
    This ARB defines **how** a Plugin Runtime *would* work if Founder-approved in Phase 7.1.
    It does **not** authorize writing production code. `executable_by_extension` remains `false`.
    Env `SHINRAI_PLUGIN_RUNTIME=1` remains **forbidden** until Founder GO.

---

## 1. Executive summary

Phase 7.0 froze the **public extension surface** (APIs, capabilities, events, permissions).
Phase 7.0.5 answers the ARB question: *If we ever run third-party extensions, what must be true?*

| Finding | Verdict |
|---|---|
| Capability catalogue sufficient as grant vocabulary | **ACCEPT** (closed; Founder-gated adds) |
| Unrestricted plugins | **REJECT** forever |
| In-process plugin load in Core BE | **REJECT** |
| Out-of-process sandbox + capability IPC | **REQUIRED** (design target) |
| Marketplace before Plugin Runtime | **NO-GO** |
| Plugin Runtime before this ARB + Founder GO | **NO-GO** |
| Critical caps (`terminal.exec`, `git.write`) without human/moat | **NO-GO** |
| Direct Spark / SIL / `/internal/*` from plugins | **FORBIDDEN** |

**Eng recommendation:** Ratify this ARB as SoR for Phase 7.1 design entry; **do not** start coding until Founder decision block is signed.

---

## 2. Authority chain

| Layer | Document |
|---|---|
| Product OS | OAD-SHINRAI-OS-001 (path law: Desktop → Core → … → Spark) |
| WR / SIL | OAD-SIL-WR-002 · WR SoR |
| Phase 6 | Platform Integration · Pilot Validation · Production Checklist |
| Phase 7.0 | [SDK Freeze](../index.md) · inventories · capability · permission · events · versioning |
| Phase 7.0.5 | **This ARB set** |

Sacred invariants that bind any future Plugin Runtime:

1. HMAC moat byte-parity · approve-then-send  
2. Edu⟂Corp separation · product from header/context never body  
3. On-prem only · no cloud on tenant data  
4. Fail-closed auth/approval/separation  
5. Core is the only public ingress · no FE→Spark/SIL  

---

## 3. Document map (ARB outputs)

| # | Deliverable | File |
|---|---|---|
| 1 | Extension Architecture Review (this page) | [index](index.md) |
| 2 | Plugin lifecycle specification | [lifecycle](lifecycle.md) |
| 3 | Plugin package format | [package-format](package-format.md) |
| 4 | Sandbox specification | [sandbox](sandbox.md) |
| 5 | Capability enforcement model | [capability-enforcement](capability-enforcement.md) |
| 6 | Version compatibility model | [compatibility](compatibility.md) |
| 7 | Threat model | [threat-model](threat-model.md) |
| 8 | Operational model | [operations](operations.md) |
| 9 | Marketplace readiness checklist | [marketplace-readiness](marketplace-readiness.md) |
| 10 | Founder decision block | [founder-decision](founder-decision.md) |

---

## 4. Target architecture (design sketch)

```
┌─────────────────────────────────────────────────────────┐
│  Operator / Desktop (first-party UI)                      │
└───────────────────────────┬─────────────────────────────┘
                            │ JWT + X-Shinrai-Product
                            ▼
┌─────────────────────────────────────────────────────────┐
│  Core BE  (sole ingress · grant store · moat · audit)     │
│  · Extension control plane (future 7.1)                   │
│  · NEVER loads plugin JS/Python into Core process         │
└───────┬───────────────────────────────┬─────────────────┘
        │ capability IPC (allowlisted)  │ existing /agent/*
        ▼                               ▼
┌───────────────────┐          ┌──────────────────────────┐
│ Plugin Sandbox    │          │ Product / WR / Dev       │
│ (out-of-process)  │          │ runtimes (first-party)   │
│ · no raw network  │          └────────────┬─────────────┘
│ · no host FS      │                       ▼
│ · no secrets      │               SIL → Spark (internal)
└───────────────────┘
```

**Law:** Plugins never call Spark, SIL, GBrain, Factory kernels, or `/internal/*` directly.
They request **capabilities**; Core mediates and enforces.

---

## 5. Non-goals (explicit)

- Implementing Plugin Runtime, loader, sandbox, or marketplace  
- Planner / Execution Graph / Dynamic DAG  
- Widening the frozen `ApprovalActionKind` union  
- Bypassing Developer Runtime sandboxes for first-party tools  
- Shipping unsigned or unrestricted plugins  

---

## 6. Entry criteria for Phase 7.1 (coding)

All must be true before any Plugin Runtime implementation PR:

1. Founder signs [Founder decision](founder-decision.md) with **GO for 7.1**  
2. Phase 7.0 freeze remains green (no internal API leak)  
3. This ARB accepted as SoR (lifecycle · package · sandbox · enforcement · threat model)  
4. Live pilot / production checklist items Founder deems blocking are closed or waived in writing  
5. Forbidden env flags remain rejected until a Founder-gated flag rename/policy is defined in 7.1 brief  

---

## 7. STOP

**Phase 7.0.5 ARB documentation is COMPLETE.**

Do **not** implement Plugin Runtime.

**Await explicit Founder approval** before Phase 7.1.
