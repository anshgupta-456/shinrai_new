---
title: Migration Policy
date: 2026-08-07
status: normative
---

# Migration Policy

## Clients of Phase 6 surfaces

- Continue using existing `/agent/*` routes.  
- Prefer WR **pipeline** over ad-hoc recipe hops (documented preferred path).  
- Adopt SDK manifest for capability discovery when `SHINRAI_EXTENSION_SDK=1`.  
- Ignore unknown SSE event types.

## Breaking changes

Require **MAJOR** contract bump + Founder review. Additive catalogues prefer **MINOR**.

## Phase 7.1 gate (Plugin Runtime)

Blocked until Founder approval. Prerequisites:

1. This freeze remains green (no internal leak).  
2. Capability + permission matrices reviewed.  
3. Phase 7.0.5 ARB accepted ([arb/](arb/index.md)) — sandbox + load policy designed (not implemented).  
4. Explicit Founder GO on [Founder decision](arb/founder-decision.md) (Option B or equivalent).  

## Rollback

Set `SHINRAI_EXTENSION_SDK=0` — SDK routes 404; product APIs unchanged.
