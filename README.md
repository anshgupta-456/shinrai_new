# SHINRAI Workspace

SHINRAI is an on-prem, bilingual agentic workspace for Japanese enterprises.
This repository is organized as one deployable monorepo with explicit domain
entrypoints under `domains/` and product ownership entrypoints under `projects/`.

The product folders under `projects/` are the canonical human-facing layout.
The lowercase `products/`
tree remains as a compatibility view for existing scripts and older branches.

## Product Entry Points

Use `projects/` when working on one sellable SHINRAI product:

- `projects/Corporate/` - Corporate workspace ownership entrypoints.
- `projects/Education/` - Education workspace ownership entrypoints.
- `projects/Factory/` - pinned Open Design engine for the standalone Factory application.

Corporate and Education expose five ownership surfaces: `FE`, `BE`, `AI`,
`Infra`, and `Docs`. Factory is intentionally different: its engine is the
exact upstream git submodule and the SHINRAI edition stays under
`deploy/factory-open-design/`, `ops/`, and `docs/`. Run
`ops/verify-project-layout.sh` after changing this structure.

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

See `docs/PROJECT-OPERATING-MODEL.md` for labels, ownership, PR rules, and
verification gates.
