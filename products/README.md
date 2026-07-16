# Shinrai Design product editions

This directory is the ownership view for every Shinrai Design edition.
Corporate, Education, and Factory share the same platform contract while
retaining separate product and tenant data, approval authority, skills, and
capabilities.

## Edition contract

Each product exposes four ownership surfaces:

| Surface | Responsibility |
| --- | --- |
| `FE` | User interface, routes, design system, and browser workflows |
| `BE` | Authenticated APIs, data separation, approvals, and orchestration |
| `AI` | Agents, GBrain, ingest, model policy, and product-specific intelligence |
| `Docs-Infra` | Product documentation, deployment, operations, and runbooks |

The four-surface contract is declared by each product manifest and enforced by
`ops/verify-project-layout.sh`.

Each product owns `design-edition.json` plus an AI `agentic-chat.json` profile.
The shared registries validate Shinrai Design branding, local-only Grok Build
ACP selection, product isolation, safe multi-agent topology, discoverable skill
packages, exact `SKILL.md` byte attestation, deterministic task routing, pinned
edition-task projection, and complete skill coverage for every edition
capability.

## Products

| Product | Product key | Additional intelligence |
| --- | --- | --- |
| `corporate` | `corporate` | Email, calendar, meetings, files, approvals, and knowledge |
| `education` | `education` | Grading, exams, files, approvals, and education knowledge |
| `factory` | `factory` | Mail intake, engineering evidence, review, and deterministic CAD workflow |

## Source ownership

The roots map existing canonical code into product ownership views. Corporate
and Education retain their current Core workflow implementations during
migration; Factory retains its engineering sidecars. The shared Shinrai Design
shell and Grok Build ACP runtime are the target platform for all three.

Private upstream provenance remains in build and license records only. It is
not product naming, public documentation, UI copy, or runtime identity.

Do not copy shared source into a product root. A copy would create independent
implementations and weaken product separation fixes, security patches, and
deployment consistency.

## Verification

```bash
bash ops/verify-project-layout.sh
```

The verifier checks product surfaces, edition manifests, local agent profiles,
public branding, the isolated Factory deployment, and legacy source retirement.
