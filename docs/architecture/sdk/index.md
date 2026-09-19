---
title: Phase 7 — API Freeze & Extension SDK
description: >-
  Official Shinrai SDK and Extension Contract. Specifications and inventories only.
  NOT Plugin Runtime. NOT Marketplace. No plugin load/execute/sandbox.
date: 2026-08-07
status: normative-freeze
authority: Phase 6 FROZEN · Founder Phase 7 programme brief
---

# Phase 7 — API Freeze & Extension SDK

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Programme:** API Freeze & Extension SDK  
> **Contract version:** `1.0.0`  
> **Flag:** `SHINRAI_EXTENSION_SDK=1` (default OFF)  
> **Hard STOP:** No Plugin Runtime · No Marketplace · No plugin load/execute/sandbox

!!! danger "Not Plugin Runtime"
    Phase 7 freezes and documents the **public extension surface** before any third-party
    extensibility. Capability IDs are **definitions only**. `executable_by_extension` is
    always `false`. Await Founder approval before Phase 7.1 (Plugin Runtime).

---

## 1. Objective

Classify everything implemented through Phase 6 as:

| Class | Meaning |
|---|---|
| **public** | Documented for first-party clients and a future SDK |
| **internal** | Must never become public extension surface |
| **experimental** | Flag-gated product programmes (WR, intel, platform, pilot) |
| **forbidden** | Plugin Runtime, Marketplace, Planner, Dynamic DAG, raw secrets |

---

## 2. Machine-readable contract

| Module | Path |
|---|---|
| Package | `projects/shinrai/BE/src/lib/extensionSdk/` |
| HTTP façade | `projects/shinrai/BE/src/routes/extensionSdk.ts` |
| Manifest | `GET /agent/sdk/v1/manifest` (auth + flag) |

Read-only endpoints (flag on):

- `GET /agent/sdk/v1/status`
- `GET /agent/sdk/v1/manifest`
- `GET /agent/sdk/v1/capabilities`
- `GET /agent/sdk/v1/capabilities/:id`
- `GET /agent/sdk/v1/apis/public`
- `GET /agent/sdk/v1/apis/internal` (classification only — not a call license)
- `GET /agent/sdk/v1/versioning`

---

## 3. Document map

| Doc | Purpose |
|---|---|
| [SDK Overview](overview.md) | Architecture + auth/error/stream conventions |
| [Public API Inventory](public-api-inventory.md) | REST · SSE · recipes · tools |
| [Internal API Inventory](internal-api-inventory.md) | Never-public surfaces |
| [Capability Reference](capability-reference.md) | Capability IDs only |
| [Permission Model](permission-model.md) | Capability-based; no unrestricted plugins |
| [Event Contract](event-contract.md) | Public SSE freeze |
| [Versioning](versioning.md) | Semver · compatibility · deprecation |
| [Security Model](security-model.md) | Fences + moat + Edu⟂Corp |
| [Extension Author Guide](extension-author-guide.md) | How to design against the contract (no execution) |
| [Examples](examples.md) | Manifest / capability discovery samples |
| [Migration Policy](migration.md) | Client migration + Phase 7.1 gate |
| [Phase 7.0.5 Extension ARB](arb/index.md) | Design-only Plugin Runtime review · Founder decision |
| [Founder Decision Packet](founder-decision-packet.md) | Phase 7 governance · Options A–D · readiness matrices |
| [Live Enterprise Pilot Report](live-enterprise-pilot-report.md) | Hermetic PASS · live appliance BLOCKED · Plugin Runtime NO-GO |
| [Laptop + H200 Infra Validation](laptop-h200-infra-validation.md) | Era B first pass · Product WS unused · CONDITIONAL GO (superseded) |
| [Laptop + H200 Infra Completion](laptop-h200-infra-completion.md) | FE · Desktop · Hermes · GBrain · OCR · SIL token · tunnels · **GO** |
| [Local H200 Final Acceptance](local-h200-final-acceptance.md) | End-to-end H200 acceptance evidence |
| [Multidomain 128GB stress acceptance](multidomain-128gb-stress-acceptance.md) | Stress harness GO/NO-GO |
| [Enterprise Pilot Package](../../deployment/enterprise-pilot/index.md) | Production deploy · RP · security · ops · readiness (**CONDITIONAL GO**) |
| [Production Readiness Report](../../deployment/enterprise-pilot/production-readiness-report.md) | Final pilot GO/NO-GO · STOP before Phase 7.1 |

---

## 4. Frozen predecessors (do not reopen)

Spark · SIL · WR-1…WR-8 · Developer Runtime · Desktop Experience · Developer Intelligence ·
Meeting / Factory / Brain Intelligence · Platform Integration · Platform Validation ·
**Phase 7.0 Extension Contract** —

**except critical production bug fixes.**

---

## 5. Verification

- Unit: `tests/unit/extension-sdk-phase7.test.mts`
- Smoke: `tests/extension-sdk-phase7.smoke.mjs`
- Integrity: `assertNoInternalLeak` · `assertNoExtensionExecution` on every manifest build
- Forbidden env `SHINRAI_PLUGIN_RUNTIME=1` (etc.) still rejected by Platform Integration config

---

## 6. Phase 7.0.5

**Extension Architecture Review (ARB)** is complete — documentation only under [`arb/`](arb/index.md).

---

## 7. STOP

**API Freeze & SDK Definition is COMPLETE.**  
**ARB design docs are COMPLETE.**  
**Founder Decision Packet is FILED** — [founder-decision-packet.md](founder-decision-packet.md).

Do **not** implement Plugin Runtime, Marketplace, sandbox, or third-party code execution.

**Await explicit Founder approval before Phase 7.1.**
