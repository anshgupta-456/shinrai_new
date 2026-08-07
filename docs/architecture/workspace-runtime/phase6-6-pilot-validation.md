---
title: Phase 6.6 — Pilot & Production Validation
date: 2026-08-07
status: complete-phase-6-6
authority: OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · Phase 6.5 · Programmes B/C/D · Production checklist
---

# Phase 6.6 — Pilot & Production Validation

Validates the completed Shinrai platform as an integrated enterprise system.

**No new runtime. No new product. No new architecture. No Plugin Runtime. No Marketplace.**

## Flag

`SHINRAI_PLATFORM_VALIDATION=1` (default OFF)

Optional: `SHINRAI_PLATFORM_VALIDATION_RESET=1` clears in-process PI stores before multi-user/cross checks (tests).

## Suites

| Suite | Covers |
|---|---|
| E2E | Developer / Meeting / Factory / Brain / Platform / WR·Dev·Desktop posture |
| Cross-product | Dev↔Brain · Meeting↔Brain · Factory↔Brain · Dev↔Meeting · Dev↔Factory · nav · search · refs · shared context |
| Multi-user | Tenant · product · concurrent users/workspaces/pipelines · permissions · no leakage |
| Deployment | local workstation · laptop+Spark · enterprise · GPU appliance · forbidden programmes |
| Fence | No child_process · no WR redesign · no Plugin/Marketplace |

## API (`/agent/pilot`)

- `GET /status`
- `POST /run` — full pilot report
- `GET /e2e` · `/cross-product` · `/multi-user` · `/deployment` · `/fences`

## Package

`projects/shinrai/BE/src/lib/platformValidation/` · `routes/platformValidation.ts`

## Frozen (untouched except flag inventory + app mount)

Spark · SIL · WR · Dev Runtime · Desktop · Dev/Meeting/Factory/Brain Intelligence · Platform Integration (flag list additive only)

## STOP

Phase 6.6 is **complete**. Await Founder approval before Phase 7 / Plugin Runtime / Marketplace / Enterprise Extensions.
