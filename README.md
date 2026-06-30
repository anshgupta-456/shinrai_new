# SHINRAI Workspace

SHINRAI is an on-prem, bilingual agentic workspace for Japanese enterprises.
This repository is organized as one deployable monorepo with explicit domain
entrypoints under `domains/`.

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
