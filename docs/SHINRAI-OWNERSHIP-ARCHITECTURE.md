# SHINRAI Ownership Architecture

**Status:** canonical high-level product map

## Product matrix

| Product | FE | BE | AI | Infra and Docs |
| --- | --- | --- | --- | --- |
| Corporate | Shared Core shell, corporate workflows | Core API, auth, approvals, connectors | agents, GBrain, ingest, ASR, Shinrai Models | product Compose overlays, operations, product docs |
| Education | Shared Core shell, education workflows | Core API, auth, approvals, grading/exams | agents, GBrain, ingest, Shinrai Models | product Compose overlays, operations, product docs |
| Factory | Factory edition under `/factory` | auth gateway, mail intake, catalog, evidence promotion | engineering agent, OvisOCR2, GBrain adapter, CAD pipeline | standalone Compose, proxy, backup, release contracts |

The machine-readable entrypoints are `products/<product>/product.json`. Every
product exposes exactly four ownership surfaces: `FE`, `BE`, `AI`, and
`Docs-Infra` (the filesystem-safe form of Infra and Docs).

## Owned names and honest boundaries

SHINRAI owns the product contracts, policy, integration code, deployment,
prompts, skills, data schemas, tests, and user experience:

- **ShinraiDB** is the storage contract. Phase 1 is namespace-engraved SQLite
  for Core/GBrain and an isolated Factory SQLite catalog. PostgreSQL plus
  pgvector is the scale backend only after a shadow evaluation passes.
- **Shinrai Models** is the local model gateway, aliases, capacity policy, and
  evaluation contract. It does not claim ownership of third-party weights.
- **ShinraiCode** is the Factory engineering-agent facade, tool policy, skills,
  and audit boundary. Its sole coding/agent runtime is the source-pinned Grok
  Build ACP server; every other agent identifier fails closed in Factory.
- **GBrain** is SHINRAI's evidence retrieval engine. Its graph schema remains
  disabled until extraction and isolation evals pass.

Upstream project and model names remain in lockfiles, package identifiers,
licenses, SBOMs, build arguments, adapter code, and architecture provenance.
Removing or falsifying those names would break reproducibility and attribution.

## Factory capability boundary

The Factory agent does not receive unrestricted workstation access. Human-like
capability is delivered through a typed tool broker:

1. Read tools are tenant, product, client, project, and case scoped.
2. Write tools mint an approval draft; Core or the isolated Factory approval
   service is the only executor.
3. Shell, arbitrary network, credential reads, raw database mutation, and
   approval signing are never model-callable.
4. Every call records actor, tool, input hash, evidence refs, result hash,
   duration, and decision.

This provides the useful actions a human operator needs without turning prompt
content into workstation authority.

## Graph and database decision

Graphify is approved for local codebase architecture analysis. Its graph is a
generated engineering artifact, not customer RAG state and not an online
Factory dependency. Factory evidence GraphRAG belongs behind GBrain's namespace
and metadata guards.

Managed TencentDB is not the default because Factory is on-prem and drawings
must not leave the appliance. TencentDB may be evaluated only as a customer-
approved cloud backend. The first local scale candidate is PostgreSQL with
pgvector and Apache AGE behind ShinraiDB/GBrain contracts, measured in shadow
mode against the current SQLite baseline.

## Change classification

Every cleanup PR classifies paths as:

| Class | Meaning |
| --- | --- |
| `keep` | active SHINRAI source or required vendor boundary |
| `wrap` | required dependency hidden behind a SHINRAI-owned contract |
| `replace` | active dependency with an eval-gated successor |
| `archive` | inactive source retained outside the live checkout after backup |
| `delete` | generated or retired launcher proven unused and recoverable from Git |

`ops/verify-shinrai-ownership.sh` enforces the product facets, retired model
launchers, and visible Factory branding contract.
