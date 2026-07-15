# SHINRAI Core Compatibility Roots

This directory is the ownership view for all three products. Corporate and
Education share SHINRAI Core. Factory is standalone at `projects/Factory`, with
SHINRAI-owned facets mapped under `products/factory`.

## Legacy Contract

Older product entrypoints expose four compatibility surfaces:

| Surface | Responsibility |
| --- | --- |
| `FE` | User interface, routes, design system, and browser workflows |
| `BE` | Authenticated APIs, data separation, approvals, and orchestration |
| `AI` | Agents, GBrain, ingest, model policy, and product-specific intelligence |
| `Docs-Infra` | Product documentation, deployment, operations, and runbooks |

The four-surface contract is declared by each product manifest and enforced by
`ops/verify-project-layout.sh`.

## Products

| Product | Product key | Additional intelligence |
| --- | --- | --- |
| `corporate` | `corporate` | Email, calendar, meetings, files, approvals, and knowledge |
| `education` | `education` | Grading, exams, files, approvals, and education knowledge |
| `factory` | `factory` | Mail intake, engineering evidence, review, and deterministic CAD workflow |

## Source ownership

The roots are symlinked entrypoints into the existing canonical build paths
under `projects/shinrai/`, `deploy/`, `ops/`, and `docs/`. Corporate and
Education intentionally share FE, BE, agent, GBrain, and ingest code while
remaining isolated by product and tenant at runtime.

Factory uses a pinned vendor engine and SHINRAI-owned deployment files under
`deploy/factory-open-design/`. Vendor provenance remains in build and license
records; Factory edition user surfaces use SHINRAI product names.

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
