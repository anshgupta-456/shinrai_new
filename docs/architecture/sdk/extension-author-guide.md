---
title: Extension Author Guide
date: 2026-08-07
status: normative
---

# Extension Author Guide (Phase 7 — design only)

This guide is for **designing** against the freeze. There is **no** load, sandbox, or execute path.

## Do

1. Read [Public API Inventory](public-api-inventory.md) and [Capability Reference](capability-reference.md).  
2. Discover capabilities via `GET /agent/sdk/v1/capabilities` when the flag is on.  
3. Map intended features to capability IDs and risk tiers.  
4. Assume Edu⟂Corp + product header + moat rules.  
5. Treat experimental flag-gated prefixes as optional.

## Do not

1. Call `/internal/*`, SIL, or Spark.  
2. Expect approval tokens on SSE.  
3. Assume Plugin Runtime, Marketplace, or dynamic DAGs exist.  
4. Invent recipe IDs.  
5. Ship third-party code into Core.

## When Plugin Runtime exists (Phase 7.1 — Founder only)

Extensions will request **declared capabilities** only; unrestricted plugins remain forbidden. Until then, all `principal: extension` grants stay denied.
