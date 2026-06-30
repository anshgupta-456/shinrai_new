# SHINRAI Project Operating Model
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
> Status: active operating model, created 2026-07-01.

## Purpose

SHINRAI is managed as one product monorepo with explicit domain ownership. The
repo must support fast client-test iteration while preserving the sacred
boundaries: on-prem data, HMAC approval moat, product/tenant separation, and
verified deploys.

## Physical Split

`domains/` is the first-class project-management surface:

- `domains/ai-appliance` - LLM serving, gateway, model profiles, MCP/capacity.
- `domains/backend` - Core BE, auth, moat, approvals, sync, API contracts.
- `domains/frontend` - Next.js UI shell, design system, route UX.
- `domains/rag-ingest` - GBrain, ingest, ASR, citations, evidence.
- `domains/agent-runtime` - Hermes runtime, SHINRAI tools, memory.
- `domains/infra-ops` - Docker, deploy, backup, tunnels, smoke scripts.
- `domains/docs-pm` - architecture, roadmap, PM hygiene, templates.
- `domains/qa-evals` - evals, browser proof, security, acceptance.

The folders point to current source paths. Do not perform a mass source move
until the affected domain has a compatibility plan and passing verification.

## GitHub Label Taxonomy

Use these labels on every issue and PR:

### Area

- `area:ai-appliance`
- `area:backend`
- `area:frontend`
- `area:rag-ingest`
- `area:agent-runtime`
- `area:infra-ops`
- `area:docs-pm`
- `area:qa-evals`

### Product

- `product:corporate`
- `product:education`
- `product:shared`

### Plane

- `plane:edge-client`
- `plane:product-server`
- `plane:ai-appliance`
- `plane:workstation`

### Risk

- `risk:security`
- `risk:data-separation`
- `risk:deployment`
- `risk:client-test`
- `risk:performance`

### Status

- `status:blocked`
- `status:needs-browser-proof`
- `status:needs-ws-deploy`
- `status:needs-eval`
- `status:ready-for-review`

## PR Rules

Every PR must declare:

- primary area, product, and plane,
- changed user/runtime behavior,
- local tests run,
- browser proof for UI changes,
- deploy status or deploy blocker,
- rollback path for infra/runtime changes,
- data-separation and moat impact.

## Work Intake Rules

- A client-test task starts in the relevant domain, not as a generic TODO.
- Cross-domain work gets one primary area plus secondary labels in the body.
- SOTA/model/backend changes require current-source verification and SHINRAI eval
  evidence before promotion.
- UI/UX changes require rendered Browser proof before "ready".
- Backend/agent/RAG changes require targeted tests and, when deployed, live smoke.

## Release Gates

Minimum gates before a client-test deploy:

- BE typecheck and targeted tests pass.
- FE typecheck and build pass when UI code changes.
- Compose render passes when deploy files change.
- Runtime home generation passes when runtime config changes.
- Browser route smoke covers affected pages.
- Live deploy proof is recorded, or the blocker is explicit.

## Current GitHub Views

Recommended project views:

- Client Test Readiness
- On-Prem AI Appliance
- FE/UIUX Quality
- Backend/Moat
- RAG/Memory
- Infra/Deploy
- QA/Evals

Primary GitHub project board:

- `https://github.com/users/jaishy0x/projects/4` - SHINRAI Client Test Readiness
