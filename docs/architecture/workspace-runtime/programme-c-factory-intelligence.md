---
title: Programme C — Factory Intelligence
date: 2026-08-07
status: complete-programme-c
authority: OAD-SHINRAI-OS-001 · OAD-SIL-WR-002 · Factory Runtime · Phase 6 platform (frozen)
---

# Programme C — Factory Intelligence

Product programme on the completed Developer Platform. Consumes Factory Runtime; does not modify the platform.

## Posture

Factory Intelligence owns **presentation · deterministic recipes · workspace integration · orchestration · reports**.  
Factory Runtime owns **CAD · geometry · OCR · vision · manufacturing pipeline · drawing parser**.

```text
Desktop
  → Factory Intelligence
  → (optional Developer Intelligence recipe selection)
  → FI pipeline
  → Factory Runtime (cases / job snapshots)
  → (ToolPort / SIL / Spark only via existing Factory Runtime — never from FI)
```

Factory Intelligence MUST NEVER call Spark, SIL, Factory kernels, CAD parsing, OCR, geometry extraction, or inference directly.

## Flag

`SHINRAI_FACTORY_INTELLIGENCE=1` (default OFF)

## Recipes (deterministic)

| Recipe | Role |
|---|---|
| `factory.qa_v1` | QA findings from verify_report + clarify + readiness |
| `factory.review_v1` | Drawing review status, annotations, workflow |
| `factory.search_v1` | Lexical drawing / revision / QA / component / project search |
| `factory.report_v1` | QA / engineering / inspection / review summary markdown |
| `factory.compare_revision_v1` | Deterministic revision delta from job history |

## Package

`projects/shinrai/BE/src/lib/factoryIntelligence/` · `routes/factoryIntelligence.ts`

## API (prefix `/agent/factory-intel`)

- `GET /recipes` · `GET /workspace` · `GET /cases/:id` · `GET /cases/:id/memory`
- `GET /jobs/:jobId/drawing|workflow|qa|revisions`
- `POST /jobs/:jobId/annotations|bookmarks|highlights|revisions|reports`
- `POST /jobs/hydrate` · `GET /reports` · `GET /search` · `POST /run`

## Frozen (untouched)

Workspace Runtime · Developer Runtime · Desktop Experience · Developer Intelligence · Meeting Intelligence · Factory sidecar kernels (`projects/shinrai/factory/`) · Spark · SIL

## STOP

Programme D is **complete**. Do **not** begin Plugin Runtime, Marketplace, or Planner. Await Founder approval.
