# SHINRAI Core Compatibility Roots

This directory is the compatibility view for the two products that still share
SHINRAI Core: Corporate and Education. Factory is a standalone application at
`projects/Factory` and is intentionally absent from this tree.

## Legacy Contract

Older product entrypoints expose four compatibility surfaces:

| Surface | Responsibility |
| --- | --- |
| `FE` | User interface, routes, design system, and browser workflows |
| `BE` | Authenticated APIs, data separation, approvals, and orchestration |
| `AI` | Agents, GBrain, ingest, model policy, and product-specific intelligence |
| `Docs-Infra` | Product documentation, deployment, operations, and runbooks |

The five-surface contract is declared by each product manifest and enforced by
`ops/verify-project-layout.sh`.

## Products

| Product | Product key | Additional intelligence |
| --- | --- | --- |
| `corporate` | `corporate` | Email, calendar, meetings, files, approvals, and knowledge |
| `education` | `education` | Grading, exams, files, approvals, and education knowledge |

## Source ownership

The roots are symlinked entrypoints into the existing canonical build paths
under `projects/shinrai/`, `deploy/`, `ops/`, and `docs/`. Corporate and
Education intentionally share FE, BE, agent, GBrain, and ingest code while
remaining isolated by product and tenant at runtime.

Factory uses the pinned Open Design submodule and only SHINRAI-owned deployment
files under `deploy/factory-open-design/`. It does not import Core source or
retain the retired RFQ/CAD implementation.

Do not copy shared source into a product root. A copy would create independent
implementations and weaken product separation fixes, security patches, and
deployment consistency.

## Verification

```bash
bash ops/verify-project-layout.sh
```

The verifier checks both Core product surfaces and symlink boundaries, the
Factory gitlink, the isolated Factory deployment, and absence of legacy Factory
source trees.
