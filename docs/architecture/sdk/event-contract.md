---
title: Event Contract
date: 2026-08-07
status: normative
---

# Event Contract

## Public SSE (chat / moat / TRUST)

Frozen allowlist includes (non-exhaustive of protocol enum — these are the **public** subset):

`run_started`, `run_finished`, `run_error`, `text_delta`, `message`, `thinking_delta`, `thinking_summary`,
`tool_call_start`, `tool_progress`, `tool_call_done`, `agent_handover`, `agent_plan`, `agent_plan_step`,
`agent_sources`, `citation_verification`, `approval_draft`, `approval_resolved`, `memories_used`,
`model_fallback`, `compacted`, `budget_exceeded`, `ui_control`, `clarify_request`.

Clients **must ignore unknown event types** (forward compatible).

## Desktop Experience (Wave-3) prefixes

`workspace_` · `pipeline_` · `tool_` · `recipe_` · `coordinator_`

## WR experimental prefixes

Broader WR catalogue (`project_`, `artifact_`, `task_`, …) — experimental when WR flag on; not Desktop-default.

## Internal rules (never on the public wire)

- Approval HMAC token bytes never on `approval_draft` SSE  
- Spark/SIL credentials never as events  
- Embedding vectors never as events  
- `/internal/*` traffic never mirrored to FE SSE  

Source: `extensionSdk/events.ts` + `projects/shinrai/events/protocol.ts`.
