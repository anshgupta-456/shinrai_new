---
title: "ADR-0005: Edu ⊥ Corp structural namespace separation"
tags:
  - adr
  - tenancy
  - security
---

# ADR-0005: Edu ⊥ Corp structural namespace separation

- **Status:** Accepted (implemented across BE, GBrain, agents, FE; design `docs/ARCHITECTURE-PRODUCT-SPLIT.md`)
- **Date:** 2026-06 (sacred invariant #3 since the rebuild)
- **Deciders:** Founder

## Context

One codebase ships three sellable products — Corporate, Education, Factory — and the
business model requires the release split to be a **SKU flip, not a fork**. At the same
time, mixing a school's grading data with a company's email in any retrieval, memory, or
agent context would be a fatal compliance and trust failure. "Be careful in queries" is
not a guarantee.

## Decision

The namespace `(tenant, product)` is enforced **structurally at every layer**, so
cross-product access is impossible by construction, not by discipline:

| Layer | Mechanism |
|---|---|
| HTTP edge | product comes **only** from the `X-Shinrai-Product` header, default-DENY (`BE/src/lib/product.ts`); JWT `prd` cross-checked → 403 on mismatch; `SHINRAI_ALLOWED_PRODUCTS` gates unlicensed SKUs |
| Identity | `perUserTenant(email, product)` — the same email gets **distinct tenants** per product |
| Core DB | `(tenant_id, product)` in every PK; every `Handle` binds both values structurally; Factory gets a **separate DB file**; cross-ns id ⇒ 404-as-separation |
| GBrain | one SQLite file per namespace with engraved, re-verified identity ([ADR-0001](0001-sqlite-per-namespace.md)) |
| Agent runtime | one process + one `HERMES_HOME` per `(tenant, product)`; product-gated write-toolset allow-lists in `mk-home.sh`; per-product runtime URL/key env — no shared default (unset ⇒ 503) |
| Frontend | the URL segment `(shell)/[product]` *is* the SKU boundary; `NEXT_PUBLIC_SHINRAI_PRODUCT` pins single-SKU builds |

A corporate request carrying `x-shinrai-product: education` dies twice: 403 at
`product.ts`, 503 at `runtimeFor()`. Memory tables inherit the same wall — episodic and
semantic rows are PK-bound to the namespace, so agent memory can never bridge products.

## Consequences

- Selling a single-SKU site is Spark pack `overlay.env` (`SHINRAI_ALLOWED_PRODUCTS`) plus an optional `NEXT_PUBLIC_SHINRAI_PRODUCT` FE build pin — **zero data-plane changes**. Compose overlay YAMLs are not the path.
- A whole product's data is liftable (separate files) for migration or deletion.
- Auditable in one sentence: *show me any query that doesn't bind (tenant, product)* —
  there are none; the handle API doesn't allow it.
- Cost: cross-product features (e.g. a user seeing Corporate + Factory in one view) must
  go through explicit product switching that re-mints the token — intentional friction.

## Alternatives considered

- **Role/claim-based row filtering in a shared store** — rejected: one missed filter is
  a breach; unauditable at scale.
- **Separate deployments per product** — rejected: triples ops burden on a single-box
  appliance and breaks the "one codebase, SKU flip" economics; the namespace wall
  achieves the isolation without the duplication.

## Related

- [Architecture Overview → Product split](../getting-started/architecture-overview.md#product-split)
- [Backend](../architecture/backend.md) · [GBrain](../architecture/gbrain.md) · [Agents](../architecture/agents.md)
- [ADR-0001](0001-sqlite-per-namespace.md) · [ADR-0004](0004-hmac-approve-then-send.md)
