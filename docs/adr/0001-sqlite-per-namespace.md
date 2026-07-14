---
title: "ADR-0001: One SQLite file per namespace in GBrain"
tags:
  - adr
  - gbrain
  - storage
---

# ADR-0001: One SQLite file per namespace in GBrain

- **Status:** Accepted (implemented in `brain/shinrai_gbrain/nsstore.py`)
- **Date:** 2026 (GBrain v1, per `docs/GBRAIN-PLAN.md` / `docs/DESIGN-V2-SYNTHESIS.md`)
- **Deciders:** Founder / core team

## Context

SHINRAI's tenancy unit is the namespace `(tenant, product)`, and the product's central
promise is that **Education and Corporate data can never mix** — not by query
discipline, but by construction. The retrieval store must also survive an SME-scale
appliance deployment with no DBA, no server process, and simple file-level backup and
lift-out (e.g. moving one school's brain to another box).

## Decision

GBrain stores **one SQLite file per namespace**: `{data_dir}/ns-<sha256_hex[:32]>.db`,
where the hash input is length-prefixed (`"{len}:{tenant}|{len}:{product}"` — injective,
immune to `|`-ambiguity collisions). Each file **engraves** `tenant_id`, `product`,
`embedding_model`, and `embedding_dim` in a `meta` table; every open re-verifies the
engraving and raises `NsIntegrityError` on mismatch (a file-swap defense). WAL mode,
`busy_timeout=5000`, directory mode `0700`.

The Core BE mirrors the same doctrine at row level: `(tenant_id, product)` is part of
every PK, and the Factory product gets a **separate DB file** entirely.

## Consequences

- **Separation is structural.** A bug in query code cannot leak across namespaces —
  the other namespace's data is not in the file being queried.
- **Ops are trivial:** back up, restore, or migrate one namespace by copying one file.
  Education GBrain data is liftable file-by-file.
- **Ceilings are explicit:** brute-force numpy dense search is fine to ~10⁵ chunks per
  namespace (no ANN index), and SQLite's single-writer model caps write concurrency —
  both acceptable at SME scale, both documented rather than hidden.
- Changing the embedding model forces a per-namespace reindex (the engraving rejects
  mixed profiles) — an intentional cost for citation integrity.

## Alternatives considered

- **One shared DB with tenant columns** — rejected: separation would depend on every
  query remembering a `WHERE` clause; a single missed bind leaks data.
- **A server RDBMS (Postgres + pgvector)** — rejected for the appliance profile: an
  extra stateful service to operate on-prem, harder per-tenant lift-out, and no need
  for its concurrency at this scale.

## Related

- [GBrain architecture](../architecture/gbrain.md) · [RAG pipeline](../pipelines/rag.md)
- [ADR-0005: Edu ⊥ Corp separation](0005-edu-corp-namespace-separation.md)
