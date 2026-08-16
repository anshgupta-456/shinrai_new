---
title: Shinrai SDK — Overview
date: 2026-08-07
status: normative
---

# SDK Overview

Language-neutral specification for clients that talk to **Core BE** only.

## Architecture

```
Desktop / FE / future SDK client
        │  JWT + X-Shinrai-Product
        ▼
   Core BE  (/agent/*, /auth/*, /health)
        │
        ├── Workspace Runtime (flag) → SIL (internal)
        ├── Product runtimes (Meetings / Factory / GBrain)
        └── Spark / SIL tokens  —— NEVER returned to clients
```

Path law (unchanged): Desktop → Core → WR → Pipeline → Recipe → Tool → ToolPort → (product) → SIL → Spark.

## Authentication

- Bearer JWT (HS256), secret `SUPABASE_JWT_SECRET` (internal).
- Header `X-Shinrai-Product`: `corporate` | `education` | `factory`.
- Tenant and product **never** taken from request body.

## Error model

JSON: `{ "error": "<code>", "message"?: string, "details"?: object }`.

Common codes: `unauthorized`, `forbidden`, `not_found`, `bad_request`, `conflict`, `brain_unavailable`, `internal_error`.

Flag-off experimental prefixes return **404** `not_found` (not a contract break).

## Pagination

`limit` (server-clamped) + cursor / `after_seq` for SSE resume. No unbounded lists.

## Streaming

- Chat: `GET /agent/chats/:chat_id/runs/:run_id/events`
- Workspace: `GET /agent/workspace/:id/events?after_seq=`
- Content-Type: `text/event-stream`
- Frames validated fail-closed (`assertShinraiEvent`).

## Capability discovery

`GET /agent/sdk/v1/capabilities` (requires `SHINRAI_EXTENSION_SDK=1`).

All capabilities have `executable_by_extension: false` in Phase 7.

## Versioning

Contract `1.0.0` · API path prefix `/agent/sdk/v1`. See [versioning](versioning.md).
