---
title: Versioning Strategy
date: 2026-08-07
status: normative
---

# Versioning Strategy

## Semver (contract `1.0.0`)

| Bump | Meaning |
|---|---|
| **MAJOR** | Breaking wire/auth/capability removals or meaning changes |
| **MINOR** | Additive endpoints, capabilities, event types (append-only preferred) |
| **PATCH** | Docs, clarifications, classification bugfixes |

API path: `/agent/sdk/v1`.

## Compatibility

- JWT + `X-Shinrai-Product` required on `/agent/*`  
- Unknown SSE types ignored  
- Flag-off → 404 is not a break  
- Recipe IDs are closed catalogues — unknown → error, never invent  

## Deprecation

- Announce in changelog + docs with ≥1 minor notice  
- Prefer additive aliases before removal  
- Never deprecate moat byte-parity or Edu⟂Corp separation  
- Append-only: event type union, ApprovalActionKind (10), capability catalogue (Founder review to add)
