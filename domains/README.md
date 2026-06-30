# SHINRAI Domain Split

This folder is the physical project-management split for SHINRAI.

The source tree still keeps established paths such as `projects/shinrai/BE`,
`projects/shinrai/frontend`, `deploy`, and `ops` because Dockerfiles, scripts,
and runtime assumptions already depend on them. The domain folders provide
stable entrypoints for review, planning, and future gradual moves.

## Domains

| Domain | Owns | Must Verify |
| --- | --- | --- |
| `ai-appliance` | AI gateway, model serving, capacity, model profiles | `/health`, `/v1/models`, capacity gate, local-only data |
| `backend` | Core BE, auth, moat, approvals, sync, API contracts | typecheck, BE tests, moat/separation smoke |
| `frontend` | Next.js UI, design system, accessibility, client flows | typecheck, build, Browser route proof |
| `rag-ingest` | GBrain, ingest, ASR, citations, evidence extraction | pytest, RAG/citation smoke, no egress |
| `agent-runtime` | Hermes runtime homes, SHINRAI tools, agent memory | runtime health, tool allow-list, moat mint-only behavior |
| `infra-ops` | Docker, deploy, backup, tunnels, smoke scripts | compose render, deploy smoke, rollback path |
| `docs-pm` | architecture, roadmap, client-test docs, decisions | docs agree with current repo/runtime |
| `qa-evals` | evals, browser sweeps, security checks, acceptance gates | worked/blocked/partial report |

## Rule

Do not move source out of existing build paths until the affected domain has a
compatibility plan, updated Docker/scripts, and passing verification. This split
is intentionally low-risk: it makes ownership visible now and enables gradual
physical moves later.
