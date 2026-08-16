---
title: Core backend — operations
tags:
  - backend
  - service
  - ops
  - sqlite
---

# Core backend — operations

Operational guide for running `@shristyverse/shinrai-be` (`projects/shinrai/BE`, Express + TS):
boot sequence, the two SQLite planes, migrations, seeding, CORS, and debugging. For the design —
policy wall, moat, ns invariants, event bus — see [architecture/backend](../architecture/backend.md);
for the route reference see [api/backend](../api/backend.md).

## Purpose & responsibilities

The backend owns Core BE, product policy, auth, moat verification, approval execution,
sync/connectors, audit, and shared protocol contracts. Operationally it is a single Node process:
TypeScript ESM run **directly via tsx** (no build step to run), Express `^4.21.2`,
better-sqlite3 `^11.10.0` (synchronous, single connection per process).

## How to run

```bash
# from projects/shinrai/BE
npm run dev      # tsx watch src/server.ts
npm start        # tsx src/server.ts
npm run build    # tsc (typecheck-only compile; not needed to run)
npm run seed     # node src/seed/seed-dev.mjs
```

Port: `PORT` env, **default 3001**; the compose deployment also runs core-be on **3001**.
(canonical port map). Entry: `src/server.ts` → `buildApp()` from `src/app.ts`. Boot marker
`shinrai-be-p9` is returned by `GET /health`.

## Architecture — boot sequence

```mermaid
sequenceDiagram
  participant S as src/server.ts
  participant M as src/lib/moat.ts
  participant X as actionExecutors
  participant Y as google/sync.ts
  participant A as src/app.ts
  participant DB as shinraiDb.ts
  S->>M: 1. moatBootSelfTest()
  Note over M: mint+verify a throwaway HMAC token AND prove a<br/>wrong-secret verify is REJECTED — THROWS (boot crash)<br/>if the verifier is broken. Unset SHINRAI_MOAT_SECRET →<br/>warn, boot continues (/health lives, approve → 403)
  S->>X: 2. wireGoogleExecutors() — email always, calendar only with Google OAuth env
  S->>X: 3. wireRecordExecutors() — grading/exam/minutes/tasks/vault
  S->>Y: 4. startSyncLoop() — Gmail/Calendar/IMAP poller
  S->>A: 5. buildApp().listen(PORT)
  A->>DB: ensureSchema + boot hygiene
  Note over DB: reapOrphanedRuns() → leftover active runs become<br/>error/runtime_orphaned · pruneTerminalRuns(24) →<br/>terminal runs+events older than 24 h dropped
```

## Public API

Full endpoint tables and curl examples: [api/backend](../api/backend.md). Route map at a glance
(`src/app.ts`): `/health` (unauth), `/auth` (public, rate-limited), `/agent/*` (JWT-gated:
chats, files, approvals, inbox, calendar, oauth, imap, brain, omnisearch, ingest, meetings,
transcribe, clarify, factory, factoryCases, quotes, drawings, pageAgent), and `/internal/read`
(service-key gated, **not** under `/agent`).

## Data structures — the two SQLite planes

Engine: SQLite via better-sqlite3, pragmas `WAL`, `foreign_keys=ON`, `busy_timeout=5000`
(`src/db/shinraiDb.ts`). Plane routing in `src/lib/nsDb.ts` + `src/lib/dbPaths.ts`:

| Plane | Products | Path | Default |
|---|---|---|---|
| Core | corporate + education | `SHINRAI_DB_PATH` | `./.dev-data/shinrai.db` |
| FACTORY | factory only — **separate file** | `SHINRAI_FACTORY_DB_PATH` | `<dir(core)>/factory/shinrai.db` |

`openNs` routes `product=factory` to `getFactoryDb()`; `open()` is default-DENY — the core plane
refuses factory, the factory plane refuses non-factory, and an empty tenant or unknown product
throws. Every handle is opened for exactly one `(tenant_id, product)`; every statement binds
`WHERE tenant_id=? AND product=?` first, and `(tenant_id, product)` is part of every table PK.
Cross-ns id lookups read as missing (404-as-separation).

Tables (ns-gated unless noted): `chats`, `chat_turns` (keeps a `thinking` column, never shown
raw), `chat_summaries`, `files`, `approvals` (stores the moat token **byte-intact**),
`google_accounts` / `imap_accounts` (encrypted secrets), `email_accounts`, `inbox_threads`,
`inbox_messages`, `calendar_cals`, `calendar_events`, `email_ai_cache`, `agent_artifacts`,
`runs` + `run_events` (durable runs; DB-assigned monotonic `seq` for reconnect replay).
Global identity (not in any handle): `users` (bcryptjs cost-10), `user_tenants`.

### Migrations — no framework

Schema evolution is **additive `ALTER TABLE ... ADD COLUMN` wrapped in try/catch** inside
`ensureSchema` (plus `ensureFactoryCaseSchema()` for factory cases). There is no migration
framework and no FTS — search uses escaped `LIKE`.

### Demo seed

`ensureDemoUser()` always seeds `demo-user-0001` / `user@shinrai.shristyverse.com` (precomputed
bcrypt of `password123`) with memberships to `tenant-corp-0001`, `tenant-edu-0001`, and the
per-user factory tenant. Richer dev data: `npm run seed` (`src/seed/seed-dev.mjs`).

## Configuration

CORS (`src/app.ts`): strict allow-list of **one** FE origin — `CORS_ORIGIN`, default
`http://localhost:3137`; methods `GET,POST,PATCH,DELETE,OPTIONS`; headers `Content-Type`,
`Authorization`, `x-shinrai-product`. `x-powered-by` + etag disabled, global
`Cache-Control: no-store`, JSON body limit 1 mb, fail-closed 500 handler.

Env vars (grouped; all read from `src/`):

| Group | Var | Notes |
|---|---|---|
| Core | `PORT` | default 3001 (compose: 3001) |
| Core | `CORS_ORIGIN` | default `http://localhost:3137` |
| Core | `SHINRAI_GIT_COMMIT` | surfaced by `/health` |
| Core | `SHINRAI_DB_PATH` / `SHINRAI_FACTORY_DB_PATH` | the two planes (above) |
| Auth/secrets | `SUPABASE_JWT_SECRET` | ≥32 chars; unset → every authed route 401 (boot still succeeds) |
| Auth/secrets | `SHINRAI_MOAT_SECRET` | ≥32; HMAC moat + AES-256-GCM key for OAuth/IMAP secrets |
| Auth/secrets | `SHINRAI_RUNTIME_SERVICE_KEY` | ≥32; gates `/internal/read` |
| Auth/secrets | `SHINRAI_DISABLE_SIGNUP` / `SHINRAI_DEMO_ONLY_AUTH` / `SHINRAI_ALLOW_DEV_LOGIN` | auth posture toggles |
| Agent runtime | `SHINRAI_AGENT_RUNTIME_URL_CORPORATE` / `_EDUCATION` + `SHINRAI_AGENT_RUNTIME_KEY_CORPORATE` / `_EDUCATION` | env-only, fail-closed per product (unset → 503) |
| Agent runtime | `SHINRAI_TURN_TIMEOUT_MS`, `SHINRAI_SSE_KEEPALIVE_MS`, `SHINRAI_PERSONAS_DIR` | turn/stream tuning |
| GBrain | `SHINRAI_BRAIN_URL`, `SHINRAI_FACTORY_BRAIN_URL` | unset → grounding silently OFF |
| GBrain | `SHINRAI_MULTIQUERY` | default OFF (eval showed regression) |
| Utility LLM | `SHINRAI_GENIUS_URL` (default `http://127.0.0.1:8003/v1`), `SHINRAI_GENIUS_MODEL` (`shinrai-genius`), `SHINRAI_FASTLANE_URL`, `SHINRAI_FASTLANE_MODEL` (`shinrai-fast`), `SHINRAI_CONDUCTOR` (default ON) | fast-lane falls back to genius |
| Sidecars | `SHINRAI_INGEST_URL` (default `http://127.0.0.1:8209`), `SHINRAI_ASR_URL`, `SHINRAI_UNLIMITED_OCR_URL`, `SHINRAI_DOC_LANE`, `SHINRAI_DOCUMENT_INGEST_CONCURRENCY`, `SHINRAI_QWEN`, `SHINRAI_PIXELRAG_*` | doc/audio lanes |
| Sidecars | `SHINRAI_FACTORY_URL` (default `http://127.0.0.1:8420`; compose `http://factory:8420`), `SHINRAI_FACTORY_PROXY_TIMEOUT_MS`, `SHINRAI_FACTORY_READ_TIMEOUT_MS`, `SHINRAI_FACTORY_SOURCE_PREVIEW_PAGES` / `_DPI`, `SHINRAI_PAGE_AGENT` | factory proxy + page agent gate |
| Google/sync | `GOOGLE_OAUTH_CLIENT_ID` / `_SECRET` / `_REDIRECT_URI`, `SHINRAI_API_PUBLIC_ORIGIN`, `SHINRAI_GMAIL_API_BASE`, `SHINRAI_GCAL_API_BASE`, `SHINRAI_DEFAULT_TZ`, `SHINRAI_SYNC_ENABLED`, `SHINRAI_SYNC_INTERVAL_S`, `SHINRAI_TRIAGE_ENABLED`, `SHINRAI_EXTRACTION_ENABLED` | scopes: `gmail.modify`, `calendar.events`, `openid`, `email` |

## Key files

| Path | Role |
|---|---|
| `projects/shinrai/BE/src/server.ts` | boot: moat self-test, executor wiring, sync loop |
| `projects/shinrai/BE/src/app.ts` | route map, CORS, error handler, `/health` |
| `projects/shinrai/BE/src/db/shinraiDb.ts` | ns-gated data plane, all SQL, `ensureSchema`, boot hygiene |
| `projects/shinrai/BE/src/lib/nsDb.ts` + `src/lib/dbPaths.ts` | Core vs FACTORY plane routing |
| `projects/shinrai/BE/src/middleware/auth.ts` | JWT gate, `tenantOf`/`productOf`, `mintAuthToken` |
| `projects/shinrai/BE/src/lib/moat.ts` + `routes/approvals.ts` + `src/lib/actionExecutors.ts` | the moat (verify + land) |
| `projects/shinrai/BE/src/events/emitter.ts` | the only ShinraiEvent wire serializer |
| `projects/shinrai/BE/src/lib/agentRuntime.ts` + `routes/chats.ts` | the agent turn |
| `projects/shinrai/BE/src/lib/google/sync.ts` | connector poller |

## Extension points

New executors (`registerActionExecutor`), ns-gated stores, routes, and event types — covered in
[architecture/backend](../architecture/backend.md). Operationally note: a new `/agent` route must
keep its verb in the CORS allow-list in `src/app.ts`.

## Failure modes & debugging

- `GET /health` — liveness, version, `boot_marker: shinrai-be-p9`.
- Log prefixes: `[shinrai-be]`, `[sync]`, `[brain]`, `[memory]`, `[approvals]`, `[shinrai-db]`,
  `[conductor]`.
- `SHINRAI_MOAT_SECRET` unset/short → every `/agent/approve` 403 and OAuth/IMAP secret decrypt
  throws; boot warns, self-test no-ops.
- `SUPABASE_JWT_SECRET` unset/<32 → every authed route 401; `/health` still 200.
- `SHINRAI_BRAIN_URL` unset → grounding silently OFF (search returns `[]`), brain routes 503.
- Missing/duplicate/unknown product header → 400 `invalid_product` (default-DENY).
- Executor missing → 501 (draft back to pending); precondition → 422; indeterminate executor
  throw → 500 with the draft **stuck in `approving`** — intentional, needs an operator.
- Agent runtime URL/key unset for a product → 503 `AgentRuntimeUnavailable`, never a shared
  default. Google 429 → sync fail-soft per namespace.
- Crash recovery: orphaned active runs are reaped at boot (`runtime_orphaned`).

!!! tip "Reproduce before you debug"
    Smoke tests `tests/*.smoke.mjs` (store, separation, moat-loop, brain-grounding, sync, triage,
    turn, …) and unit tests `tests/unit/*.test.mts` (`moat_hmac`, `nsDb`, `auth`,
    `recordExecutors`, …) reproduce most production behaviors locally — `npm run test:*`.

## Future improvements / known gaps

!!! warning "TODO – requires architectural clarification"
    - Signup grants a per-user tenant (`perUserTenant`) while `ensureDemoUser` still seeds the
      shared `tenant-corp-0001`/`tenant-edu-0001`; the intended production posture (comments call
      this demo-only Phase A auth) is unconfirmed.
    - The intended production combination of `SHINRAI_DEMO_ONLY_AUTH` /
      `SHINRAI_DISABLE_SIGNUP` / `SHINRAI_ALLOW_DEV_LOGIN` is not documented in-repo.
    - README lists **audit** as a responsibility, but no dedicated audit-log table/route exists
      in `src/` — persistence location unknown (possibly only console logs / `run_events`).

- Quote corpus: `quotes.ts`/`quoteDraft.ts` use GBrain retrieval "until dedicated quote corpus
  schema (M3.2) lands".
- Conductor VERIFIER role is reserved/eval-gated, not implemented.

## Related

- [architecture/backend](../architecture/backend.md) — design: policy wall, moat, ns invariants
- [api/backend](../api/backend.md) — full route reference
- [architecture/authentication](../architecture/authentication.md) — JWT + product/tenant derivation
- [pipelines/chat](../pipelines/chat.md) — the agent turn end-to-end
- [services/asr](asr.md) · [services/ingest](ingest.md) · [services/gbrain](gbrain.md) — the sidecars it proxies
