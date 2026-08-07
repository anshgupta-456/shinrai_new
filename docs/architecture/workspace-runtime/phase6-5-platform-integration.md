---
title: Phase 6.5 — Platform Integration & Production Readiness
date: 2026-08-07
status: complete-phase-6-5
authority: OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · WR SoR · Programmes B/C/D
---

# Phase 6.5 — Platform Integration & Production Readiness

Integrates completed products into one cohesive Shinrai platform.

**No new user features. No new runtime. No new architecture.**

## Posture

```text
Desktop Experience (frozen)
  → Platform Integration (aggregation / readiness)
  → Developer | Meetings | Factory | Brain (frozen products)
  → existing Core / WR / GBrain / Factory Runtime / Meetings Runtime
  → SIL → Spark   (unchanged)
```

## Flag

`SHINRAI_PLATFORM_INTEGRATION=1` (default OFF)

## Surfaces

| Surface | Role |
|---|---|
| Navigation | Developer → Meeting → Factory → Brain chain |
| Unified search | Federates intel modules + points at Core `/agent/search` |
| Notifications | Tenant-scoped in-process notification store |
| Activity | Unified timeline |
| References | Cross-product ID links |
| Dashboard | Status cards |
| Permissions | Flag + product derived grants (no ACL redesign) |
| Flags / config | Inventory + dependency + forbidden-programme checks |
| Profiles | `development` · `single_user` · `enterprise` |
| Health | Core · Spark · SIL · WR · Dev · Meetings · Factory · Brain · GBrain |
| Observability | Counters + latency snapshots + structured logs |
| Performance | Cold-path / throughput / RSS probes |
| Recovery | Restart / flag / config / rollback checks |
| Security | Isolation + fence audit |

## API prefix

`/agent/platform/*`

Also: `GET /health` includes `phase: "6.5"` + `flags` summary (always).

## Forbidden (must stay OFF)

Plugin Runtime · Marketplace · Planner · Execution Graph · Dynamic DAG

## STOP

Phase 6.5 is **complete**. Phase 6.6 Pilot Validation — see [Phase 6.6](phase6-6-pilot-validation.md). Await Founder approval before Phase 7.
