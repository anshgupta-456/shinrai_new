---
title: Public API Inventory
date: 2026-08-07
status: normative
---

# Public API Inventory

Authoritative machine list: `BE/src/lib/extensionSdk/apiInventory.ts` → `PUBLIC_API_INVENTORY`.

## Always-on (auth as noted)

| Surface | Auth | Notes |
|---|---|---|
| `GET /health` | none | Liveness; phase/flags |
| `/auth/*` | mixed | login / session / switch-product |
| `/agent/chats` | JWT + product | Chat + SSE |
| `/agent/files` | JWT + product | Files |
| `/agent/brain` | JWT + product | GBrain search/memory |
| `GET /agent/search` | JWT + product | Omnisearch |
| `/agent/approvals` | JWT + product | Moat; tokens never on SSE |
| `/agent/inbox` · `/agent/calendar` | JWT + product | Corporate |
| `/agent/meetings` | JWT + product | Meetings Runtime |
| `POST /agent/ingest` | JWT + product | Ingest |
| `/agent/factory` | JWT + product | Factory Runtime |
| `/agent/spark/status` · `/binding` | JWT + product | Status only — no tokens |
| Google OAuth callback | browser | Redirect |

## Experimental (flag-gated)

| Prefix | Flag |
|---|---|
| `/agent/workspace` | `SHINRAI_WORKSPACE_RUNTIME` |
| `/agent/dev` | `SHINRAI_DEV_RUNTIME` (+ intelligence) |
| `/agent/meeting-intel` | `SHINRAI_MEETING_INTELLIGENCE` |
| `/agent/factory-intel` | `SHINRAI_FACTORY_INTELLIGENCE` |
| `/agent/brain-intel` | `SHINRAI_BRAIN_INTELLIGENCE` |
| `/agent/platform` | `SHINRAI_PLATFORM_INTEGRATION` |
| `/agent/pilot` | `SHINRAI_PLATFORM_VALIDATION` |
| `/agent/sdk` | `SHINRAI_EXTENSION_SDK` |

Preferred WR execution path: `POST /agent/task/:id/pipeline` (see WR API rationalization).

## Recipes (closed catalogues)

See `PUBLIC_RECIPE_CATALOGUES` in `extensionSdk/recipes.ts` — WR, developer `code.*`, meeting/factory/brain `*_v1`.

## Tool references (symbolic)

ToolPort → product runtime; hermes `shinrai_*` mint tools; Dev Runtime sandbox tools; `groundInBrain` — **never** FE→Spark/SIL direct.

## SSE

Public chat/moat/TRUST frames + Desktop Wave-3 prefixes — see [Event Contract](event-contract.md).
