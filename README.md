# SHINRAI Workspace

SHINRAI is an on-prem, bilingual agentic workspace for Japanese enterprises.
This repository is organized as one deployable monorepo with explicit domain
entrypoints under `domains/` and product ownership entrypoints under `products/`.

The product folders under `products/` are the canonical four-surface ownership
layout. `projects/` retains stable build/source paths and the pinned Factory
engine so existing deploy contracts do not break.

## Product Entry Points

Use `products/` when working on one sellable SHINRAI product:

- `products/corporate/` - Corporate `FE`, `BE`, `AI`, and `Docs-Infra`.
- `products/education/` - Education `FE`, `BE`, `AI`, and `Docs-Infra`.
- `products/factory/` - Factory `FE`, `BE`, `AI`, and `Docs-Infra`.

All products expose four ownership surfaces: `FE`, `BE`, `AI`, and
`Docs-Infra`. Factory's engine remains the exact upstream git submodule while
the SHINRAI edition stays under `deploy/factory-open-design/`, `ops/`, and
`docs/`. Run `ops/verify-project-layout.sh` after changing this structure.

The clean Factory baseline exposes Drawing review, Design workspace, and
Engineering review only. All outputs remain editable and non-manufacturing.
Downstream concept activation and human-decision persistence are disabled until
issue #22 provides an isolated human-approval signer with complete evidence
binding.

## Domain Entry Points

Use `domains/` for day-to-day project management and code review:

- `domains/ai-appliance/` - model gateway, serving stack, appliance profiles.
- `domains/backend/` - Core BE, moat, approval execution, shared protocol.
- `domains/frontend/` - Next.js product shell and UI/UX system.
- `domains/rag-ingest/` - GBrain, document ingest, ASR, citation evidence.
- `domains/agent-runtime/` - Hermes runtime homes, SHINRAI tools, agent memory.
- `domains/infra-ops/` - deploy, tunnels, backups, smoke scripts.
- `domains/docs-pm/` - architecture, roadmap, client-readiness docs.
- `domains/qa-evals/` - eval data, smoke tests, browser verification.

The domain folders are compatibility entrypoints. They point to the current
source locations so builds and deploy scripts keep working while the project is
managed by clean areas.

See `docs/SHINRAI-OWNERSHIP-ARCHITECTURE.md` for the product matrix and
`docs/PROJECT-OPERATING-MODEL.md` for labels, PR rules, and verification gates.
