---
title: Architecture Decision Records
tags:
  - adr
  - decisions
---

# Architecture Decision Records (ADR)

This directory records the **why** behind SHINRAI's structural decisions. Each ADR is a
short, immutable record: once accepted, it is superseded rather than edited.

!!! info "Provenance"
    These ADRs were reconstructed from the binding design documents
    (`docs/DECISIONS-2026-06-10.md`, `docs/DESIGN-V2-SYNTHESIS.md`,
    `docs/ARCHITECTURE-PRODUCT-SPLIT.md`, `docs/MOAT-IN-LOOP-PLAN.md`,
    `docs/GBRAIN-PLAN.md`) and the implementation itself. Where the original rationale
    was not written down, the ADR says so rather than inventing one.

## Index

| # | Decision | Date | Status |
|---|---|---|---|
| [0001](0001-sqlite-per-namespace.md) | One SQLite file per namespace in GBrain | 2026 | Accepted |
| [0002](0002-sketchir-intermediate-representation.md) | SketchIR as the canonical Factory IR | 2026-07 | Accepted |
| [0003](0003-openscad-cad-emit.md) | OpenSCAD for render + deterministic multi-emitter CAD | 2026-07 | Accepted |
| [0004](0004-hmac-approve-then-send.md) | HMAC approve-then-send (the moat) | 2026-06 | Accepted |
| [0005](0005-edu-corp-namespace-separation.md) | Edu ⊥ Corp structural separation | 2026-06 | Accepted |
| [0006](0006-engineering-feature-ir.md) | Engineering-feature IR — open unions + semantic collections | 2026-07-24 | Accepted |
| [0007](0007-engineering-trace-observability.md) | Engineering Trace — stage-attributable pipeline observability | 2026-07-27 | Accepted |
| [0008](0008-dual-reasoning-comparator.md) | Dual-path engineering reasoning — independent reasoner, deterministic comparator, coverage | 2026-07-28 | Proposed |
| [0009](0009-engineering-review-orchestrator.md) | Engineering Review Orchestrator — post-execution engineering audit | 2026-07-29 | Proposed |
| [0010](0010-meetings-post-commit-verbatim-immutability.md) | Meetings post-commit verbatim immutability | 2026-08-02 | Accepted |
| [0011](0011-meetings-mint-byte-identity.md) | Meetings mint byte-identity and executor gates | 2026-08-02 | Accepted |
| [0012](0012-meetings-dual-persistence-authority.md) | Meetings dual-persistence write order and authority | 2026-08-02 | Accepted |
| [0013](0013-meetings-gbrain-document-fencing.md) | Meetings GBrain document fencing | 2026-08-02 | Accepted |
| [0014](0014-meetings-atomic-stage-commit.md) | Meetings atomic stage commit | 2026-08-02 | Accepted |
| [0015](0015-meetings-speaker-override-invalidation.md) | Meetings speaker override invalidation | 2026-08-02 | Accepted |
| [0016](0016-meetings-degraded-provenance.md) | Meetings degraded provenance in moat body | 2026-08-02 | Accepted |
| [0017](0017-meetings-asr-job-fencing.md) | Meetings ASR job fencing and cancel | 2026-08-02 | Accepted |
| [0018](0018-meetings-orchestrator-cardinality.md) | Meetings orchestrator single-writer cardinality | 2026-08-02 | Accepted |
| [0019](0019-meetings-active-run-policy.md) | Meetings active-run and upload binding | 2026-08-02 | Accepted |
| [0020](0020-meetings-tenant-disk-quotas.md) | Meetings tenant disk quotas | 2026-08-02 | Accepted |

## Template

Create `NNNN-short-slug.md`:

```markdown
---
title: "ADR-NNNN: <decision>"
tags: [adr]
---

# ADR-NNNN: <decision>

- **Status:** Proposed | Accepted | Superseded by ADR-XXXX
- **Date:** YYYY-MM-DD
- **Deciders:** <who>

## Context
What forces were at play — technical, product, compliance.

## Decision
What we chose, stated as a fact.

## Consequences
What becomes easier, what becomes harder, what is now forbidden.

## Alternatives considered
What was rejected and why.
```

## Candidate future ADRs (placeholders — do not invent content)

- Why the deterministic **Pipeline A** goes before the VLM (`FACTORY_PIPELINE_MODE`).
- Why the hermes runtime is a **vendored fork** with additive overlays (see `hermes/VENDOR.md`).
- Why GBrain's **graph layer is gated OFF** pending a golden extraction eval.
- Why the **conductor** classifies turns on the fast lane (and the unimplemented VERIFIER role).
- Why **self-rewrite of weights/scaffolding was rejected** (2026-06-10 decisions).
