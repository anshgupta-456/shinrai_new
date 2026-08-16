---
title: Programme D — Brain Intelligence
date: 2026-08-07
status: complete-programme-d
authority: OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · GBrain · MemoryPort · Phase 6 platform (frozen)
---

# Programme D — Brain Intelligence

Product programme on the completed Developer Platform. Consumes GBrain / MemoryPort; does not redesign the platform.

## Posture

Brain Intelligence owns **presentation · deterministic recipes · knowledge navigation · workspace integration · cross-product orchestration**.  
GBrain remains owner of **retrieval · embeddings · vector search · reranking · citations · MemoryPort**.

```text
Desktop
  → Brain Intelligence
  → (optional Developer Intelligence intent resolution)
  → BI pipeline
  → GBrain (via existing BE clients / local-first)
  → (SIL / Spark only via GBrain — never from BI)
```

Brain Intelligence stores **references only**. No duplicate embeddings. No second vector index.

## Flag

`SHINRAI_BRAIN_INTELLIGENCE=1` (default OFF)

## Recipes (deterministic)

| Recipe | Role |
|---|---|
| `brain.search_v1` | Federated knowledge / citation / meeting / factory / conversation / developer search |
| `brain.related_v1` | Related documents / meetings / factory / code / conversations / workspaces |
| `brain.summary_v1` | Knowledge / project / workspace / citation markdown reports |
| `brain.workspace_context_v1` | Workspace context from references + GBrain memory |
| `brain.references_v1` | Read-only relationship graph + citations |

## Package

`projects/shinrai/BE/src/lib/brainIntelligence/` · `routes/brainIntelligence.ts`

## API (prefix `/agent/brain-intel`)

- `GET /recipes` · `GET /workspace` · `GET /knowledge` · `GET /knowledge/:id`
- `GET /related` · `GET /citations` · `GET /graph` · `GET /search`
- `POST /run` · `POST /knowledge` · `POST /collections` · `POST /reports`

Existing GBrain routes remain: `POST /agent/brain/search` · `GET /agent/brain/memory` · `GET /agent/search`

## Frozen (untouched)

Workspace Runtime · Developer Runtime · Desktop Experience · Developer Intelligence · Meeting Intelligence · Factory Intelligence · GBrain service · MemoryPort · Spark · SIL

## STOP

Programme D is **complete**. Phase 6.5 Platform Integration — see [Phase 6.5](phase6-5-platform-integration.md). Await Founder approval before Phase 7 / Plugin Runtime / Marketplace.
