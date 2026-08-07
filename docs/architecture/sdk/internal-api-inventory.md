---
title: Internal API Inventory
date: 2026-08-07
status: normative
---

# Internal API Inventory

These surfaces must **never** become public extension APIs.

Authoritative list: `INTERNAL_API_INVENTORY` in `extensionSdk/apiInventory.ts`.

| Surface | Why internal |
|---|---|
| `/internal/read/*` | Runtime→BE; `SHINRAI_RUNTIME_SERVICE_KEY`; CF-blocked |
| SIL `/intel/v1/*` via `silClient` | `SIL_INTEL_TOKEN`; BE→SIL only |
| Spark gateway via `sparkClient` | `SHINRAI_SPARK_TOKEN(_MAP)`; tokens never FE |
| Moat mint / `SHINRAI_MOAT_SECRET` | HMAC signing; approval tokens DB-only |
| `SUPABASE_JWT_SECRET` | JWT signing |
| `SHINRAI_CRED_ENC_KEY` | Vault / OAuth encryption |
| `workspaceSilSeam` | WR→SIL — not REST |
| GBrain embedding vectors | Never returned to FE/SDK |

## Forbidden programmes / surfaces

- Plugin Runtime · Marketplace · plugin load/sandbox/third-party execution  
- Planner · Execution Graph · Dynamic DAG  
- Enterprise Extensions (pre-Founder)  
- Raw SIL/Spark credentials to clients  
- Approval HMAC tokens on SSE  
- Raw embedding vectors  

Env `=1` for `SHINRAI_PLUGIN_RUNTIME`, `SHINRAI_MARKETPLACE`, `SHINRAI_PLANNER`, `SHINRAI_EXECUTION_GRAPH`, `SHINRAI_ENTERPRISE_EXTENSIONS` is rejected by Platform Integration config validation.
