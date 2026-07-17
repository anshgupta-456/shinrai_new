# SHINRAI Product Roots

This directory is the legacy compatibility view of the product-oriented
SHINRAI monorepo. The canonical ownership view is now under
`projects/{Corporate,Factory,Education}/` with separate `FE`, `BE`, `AI`,
`Infra`, and `Docs` surfaces. This tree remains for older scripts and branches
until they are migrated.

## Legacy Contract

Older product entrypoints expose four compatibility surfaces:

| Surface | Responsibility |
| --- | --- |
| `FE` | User interface, routes, design system, and browser workflows |
| `BE` | Authenticated APIs, data separation, approvals, and orchestration |
| `AI` | Agents, GBrain, ingest, model policy, and product-specific intelligence |
| `Docs-Infra` | Product documentation, deployment, operations, and runbooks |

The canonical five-surface contract is documented in `projects/README.md`.

## Products

| Product | Product key | Additional intelligence |
| --- | --- | --- |
| `corporate` | `corporate` | Email, calendar, meetings, files, approvals, and knowledge |
| `education` | `education` | Grading, exams, files, approvals, and education knowledge |
| `factory` | `factory` | RFQ intake, drawing understanding, deterministic CAD, and manufacturing artifacts |

## Source ownership

The roots are symlinked entrypoints into the existing canonical build paths
under `projects/shinrai/`, `deploy/`, `ops/`, and `docs/`. Corporate and
Education intentionally share FE, BE, agent, GBrain, and ingest code while
remaining isolated by product and tenant at runtime. Factory uses those shared
surfaces and adds its own CAD, vision, compile, render, and evaluation modules.

Do not copy shared source into a product root. A copy would create independent
implementations and weaken product separation fixes, security patches, and
deployment consistency.

## Verification

```bash
bash ops/verify-project-layout.sh
```

The verifier checks every required surface, manifest, shared source target,
Factory-specific AI target, and symlink boundary.
