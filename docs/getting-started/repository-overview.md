---
title: Repository Overview
tags:
  - getting-started
  - repo-map
date: 2026-07-25
last_updated: 2026-07-25
---

# Repository Overview

SHINRAI is **one deployable monorepo**. The same shared source under
`projects/shinrai/` is surfaced through two kinds of entrypoints so different
audiences can navigate it without duplicating code.

## Top-level layout

```text
shinrai_new/
├── projects/          ← THE product source (canonical). Start here.
│   └── shinrai/
├── domains/           ← ownership entrypoints for day-to-day PM & review
├── products/          ← legacy lowercase compatibility views (older scripts)
├── deploy/            ← docker-compose stacks (product, llm-stack, appliance, searxng)
├── ops/               ← workstation bootstrap, deploy, verify & backup scripts
├── docs/              ← design & planning records + THIS documentation site
├── evaluation/        ← Corporate RAG eval harness (HTTP client; outputs gitignored)
├── research/          ← OSS pattern refs (gitignored, never shipped)
├── AGENTS.md          ← the project brain (invariants, resume state, gotchas)
├── STATUS.md          ← one-glance current state + next step
├── ROADMAP.md         ← end-to-end plan P0→P8 with status
└── mkdocs.yml         ← this documentation site
```

!!! tip "Three entrypoints, one source tree"
    `projects/` (per-product ownership: FE/BE/AI/Infra/Docs), `domains/` (per-discipline:
    backend, frontend, rag-ingest, agent-runtime, …) and `products/` (legacy) all point
    **into** `projects/shinrai/`. They are symlink/entrypoint views, **not copies**. Edit
    the canonical files under `projects/shinrai/`.

## The product source — `projects/shinrai/`

This is the tree you will actually work in.

```text
projects/shinrai/
├── BE/          Core backend — Node/TypeScript API, moat, auth, DB, sync   (:3001)
├── frontend/    Next.js 15 / React 19 product shell + citation viewer      (:3137)
├── brain/       GBrain — ns-gated hybrid RAG + bbox citations (FastAPI)     (:8210)
├── ingest/      Doc ingest sidecar + OCR servers (FastAPI)                  (:8209)
│   ├── ocr-server/       PaddleOCR CPU server                              (:8829)
│   └── unlimited-ocr/    baidu Unlimited-OCR VLM (GPU)                     (:9010)
├── asr/         Voice → text (Whisper family, FastAPI)                      (:8211)
├── agents/      Hermes agent runtime + SHINRAI tools/personas             (:8801-8805)
│   ├── hermes/          the runtime ("soul"): gateway, agent loop, tools
│   ├── shinrai/         SHINRAI persona, skills, soul, tools
│   ├── forge/ kaizen/ scout/   internal dev-assist agents
│   └── runtime/         per-agent home template + memory
├── factory/     Factory pipeline: drawing → SketchIR → CAD                  (:8420)
│   ├── api/            FastAPI job API                                      (:8420)
│   ├── kernel/         factory_kernel — SketchIR types + CAD builders
│   ├── vision/         extraction pipeline (OCR merge, VLM, Pipeline A, EUD)
│   ├── render/         OpenSCAD → STL/PNG sidecar                           (:8421)
│   ├── compile/        CadQuery → STEP sidecar                              (:8422)
│   ├── mesh/           optional TRELLIS.2 neural mesh preview
│   └── eval/           factory benchmark harness + corpora
├── moat/        HMAC approve-then-send primitives
├── events/      event log / audit primitives
└── datasets/    shared eval fixtures
```

Each service has its own README and its own dependency manifest
(`package.json` for Node, `pyproject.toml` + `uv.lock` for Python). Python deps are
**exact-pinned** (supply-chain rule — no version ranges).

## Domain entrypoints — `domains/`

Used for PM, labels, and code review. Each maps to source locations:

| Domain | Owns |
|---|---|
| `ai-appliance/` | model gateway, serving stack, appliance profiles |
| `backend/` | Core BE, moat, approval execution, shared protocol |
| `frontend/` | Next.js product shell and UI/UX system |
| `rag-ingest/` | GBrain, document ingest, ASR, citation evidence |
| `agent-runtime/` | Hermes runtime homes, SHINRAI tools, agent memory |
| `infra-ops/` | deploy, tunnels, backups, smoke scripts |
| `docs-pm/` | architecture, roadmap, client-readiness docs |
| `qa-evals/` | eval data, smoke tests, browser verification |

See [PROJECT-OPERATING-MODEL](../PROJECT-OPERATING-MODEL.md) for labels, ownership, and verification gates.

## Design records {#design-records}

The binding design documents now live in the **Design records** sidebar section.
This site **supplements** them; where they disagree, the code wins and the doc is a TODO.

| Document | What it decides |
|---|---|
| [ARCHITECTURE.md](../ARCHITECTURE.md) | Machine/drive doctrine + runtime topology (two-plane) |
| [ARCHITECTURE-PRODUCT-SPLIT.md](../ARCHITECTURE-PRODUCT-SPLIT.md) | Corporate ⊥ Education ⊥ Factory as separate shippables |
| [DESIGN-V2-SYNTHESIS.md](../DESIGN-V2-SYNTHESIS.md) | The binding v2 synthesis (GBrain degraded-mode, etc.) |
| [CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md](../CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md) | Laptop vs GPU-box two-plane appliance |
| [RAG-SYSTEM-AS-BUILT.md](../RAG-SYSTEM-AS-BUILT.md) | Document RAG as implemented |
| [GBRAIN-PLAN.md](../GBRAIN-PLAN.md) | GBrain retrieval design |
| [INGEST-PLAN.md](../INGEST-PLAN.md) | Ingest contract + bbox spine |
| [MOAT-IN-LOOP-PLAN.md](../MOAT-IN-LOOP-PLAN.md) | HMAC approve-then-send moat |
| [MEMORY-ARCHITECTURE.md](../MEMORY-ARCHITECTURE.md) | Agent episodic/semantic memory |
| `projects/shinrai/docs/MANUFACTURING-PLAN.md` | Factory vision + deck use cases |

## Where to go next

- [Architecture Overview](architecture-overview.md) — runtime topology & product split.
- [Overall System](../architecture/overall-system.md) — C4 diagrams and data flow.
- [Development Setup](development-setup.md) — run it locally.
