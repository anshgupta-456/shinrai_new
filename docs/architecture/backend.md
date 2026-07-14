---
title: Backend Architecture (Core BE)
tags:
  - backend
  - core-be
  - moat
  - tenancy
---

# Backend Architecture (Core BE)

Core BE (`@shristyverse/shinrai-be`) is the **policy wall** between user clients and the
AI appliance. It owns product policy, auth, **moat verification and approval execution**,
the namespace-gated data plane, sync/connectors, and the shared event protocol. Express +
TypeScript (ESM, run via `tsx` — no build step), port `PORT` (default **3051** in dev;
the product compose pins **3001**).

## Purpose & responsibilities

- **Auth:** HS256 JWT verification (`SUPABASE_JWT_SECRET`, algorithm pinned — blocks
  alg-confusion), email+password login/signup, product-scoped token re-mint.
- **Namespace separation:** Edu ⊥ Corp ⊥ Factory enforced *structurally* in SQL and by
  the `X-Shinrai-Product` header (default-DENY).
- **The moat:** verifies agent-minted HMAC tokens **byte-intact** and lands the side
  effect exactly once (`routes/approvals.ts` + `lib/moat.ts` + `moat/hmac/`).
- **Data plane:** per-namespace SQLite stores (chats, files, approvals, inbox/calendar
  mirror, OAuth/IMAP vaults, durable runs).
- **Connectors:** Gmail + Google Calendar + on-prem IMAP/SMTP polling.
- **Agent orchestration:** streams one chat turn against the per-product Hermes runtime,
  mapping its SSE onto the `ShinraiEvent` bus.
- **Sidecar proxies:** ingest/OCR, ASR, and the FACTORY CAD sidecar.

## Architecture

```mermaid
graph TB
    FE[Frontend :3137] -->|Bearer JWT + x-shinrai-product| APP[app.ts route map<br/>CORS: ONE origin]
    subgraph BE["Core BE (Express, src/)"]
        APP --> AUTHM[middleware/auth.ts<br/>HS256 pinned · tenant from JWT]
        AUTHM --> ROUTES["/agent/* routes<br/>chats · files · approvals · inbox ·<br/>calendar · brain · ingest · meetings ·<br/>factory · quotes · omnisearch"]
        ROUTES --> DB[("SQLite ×2 planes<br/>core: shinrai.db<br/>factory: factory/shinrai.db")]
        ROUTES --> MOAT[lib/moat.ts + actionExecutors.ts<br/>dispatchAction = SOLE side-effect site]
        ROUTES --> EMIT[events/emitter.ts<br/>the ONLY ShinraiEvent serializer]
    end
    ROUTES --> GB[GBrain :8210/:8212<br/>gbrainClient.ts fail-soft]
    ROUTES --> RT[Hermes runtimes :8801-8805<br/>agentRuntime.ts /v1/runs]
    ROUTES --> ING[ingest :8209] & ASR[asr :8211] & FAC[factory :8420]
    ROUTES --> LLM[genius :8003 · fast :8004<br/>lib/llm.ts]
    SYNC[google/sync.ts poller] --> DB
    IREAD[/internal/read — service-key gated/] --> DB
    RT -.->|core_read| IREAD
```

## Boot sequence (`src/server.ts`)

1. **`moatBootSelfTest()`** — mints + verifies a throwaway HMAC token and proves a
   wrong-secret verify is *rejected*; **crashes boot** if the verifier is broken.
   (Unset secret → warn, boot continues, approve paths 403.)
2. `wireGoogleExecutors()` (email always; calendar iff Google OAuth env) and
   `wireRecordExecutors()` (grading/exam/minutes/tasks/vault).
3. `startSyncLoop()` — Gmail/Calendar/IMAP poller.
4. `buildApp().listen(PORT)` — boot marker `shinrai-be-p9` surfaced by `/health`.
5. Boot hygiene: `reapOrphanedRuns()` (crash-leftover runs → `runtime_orphaned`),
   `pruneTerminalRuns(24)`.

## Tenancy & separation (the sacred invariants)

| # | Invariant | Where enforced |
|---|---|---|
| 1 | Core **verifies**, never re-signs | `lib/moat.ts` (`signApprovalToken` is self-test/tests only) |
| 2 | The 10-action approval union **never widens** | `moat/hmac/agentApprovals.types.ts` + parity gates |
| 3 | Tenant from principal; Edu ⊥ Corp structural | `lib/tenancy.ts` `perUserTenant`, PKs `(tenant_id, product, id)` |
| 4 | No tenant egress (on-prem inference) | all model URLs are loopback/compose |
| 5 | Fail-closed, never fail-open | default-DENY product header, 404-as-separation, honest 503s |

- **Tenant always comes from the verified JWT** (`tid`/`sub`) — never the body.
- **Product only comes from the `X-Shinrai-Product` header** (`lib/product.ts`),
  lowercased, default-DENY: missing/unknown/duplicate → 400. If the JWT carries `prd`,
  a mismatch with the header → 403 `product_mismatch`.
- Every DB `Handle` binds `WHERE tenant_id=? AND product=?` with the handle's own values
  first; a cross-namespace id behaves exactly like a missing id (**404-as-separation**).
- `perUserTenant(email, product)` → deterministic
  `tenant-<corp|edu|fac>-u-<sha256(prod+email)[:16]>` — the same email in Corporate vs
  Education gets **distinct tenants**.

## Database

- **Engine:** SQLite via `better-sqlite3` (synchronous, WAL, `foreign_keys=ON`,
  `busy_timeout=5000`) — `src/db/shinraiDb.ts`.
- **Two planes** (`lib/nsDb.ts`, `lib/dbPaths.ts`): Core (corporate + education,
  `SHINRAI_DB_PATH`) and a **separate FACTORY file** (`SHINRAI_FACTORY_DB_PATH`,
  default `<dir(core)>/factory/shinrai.db`). `open()` is default-DENY in both directions.
- **Tables** (ns-gated): `chats`, `chat_turns` (has a `thinking` column — never shown
  raw), `chat_summaries` (episodic memory), `files`, `approvals` (stores the moat token
  **byte-intact**), `google_accounts` / `imap_accounts` (AES-256-GCM-encrypted secrets),
  `inbox_threads`/`inbox_messages`, `calendar_cals`/`calendar_events`, `email_ai_cache`,
  `agent_artifacts`, `runs` + `run_events` (durable runs; DB-assigned monotonic `seq`
  for reconnect replay). Global (not ns-gated): `users` (bcrypt cost 10), `user_tenants`.
- **Migrations:** no framework — additive `ALTER TABLE … ADD COLUMN` in try/catch inside
  `ensureSchema`. Search is escaped `LIKE` (no FTS).

## The event bus

`projects/shinrai/events/protocol.ts` is the single shared `ShinraiEvent` discriminated
union (~26 KB) — `run_started`, `text_delta`, `thinking_*`, `tool_call_*`,
`agent_plan(_step)`, `agent_sources`, `citation_verification`, `approval_draft`,
`approval_resolved`, `memories_used`, `clarify_request`, `ui_control`, … with
`assertShinraiEvent` as the guard.

`src/events/emitter.ts::SseEmitter` is **the only serializer to the wire**: it stamps a
monotone `seq` + ISO `ts`, runs `assertShinraiEvent` (a malformed frame **throws
server-side and is never written** — fail-closed wire safety guarding the moat token and
citations), then writes `data: <json>`. Taps keep journaling into `run_events` after the
browser disconnects, enabling durable-run replay on reconnect.

## The approve route (moat enforcement)

```mermaid
sequenceDiagram
    participant U as User
    participant BE as POST /agent/approve
    participant DB as approvals store
    participant M as verifyApprovalToken
    participant X as dispatchAction (executors)
    U->>BE: {draft_id}
    BE->>DB: claimDraft — one-shot CAS pending→approving
    DB-->>BE: 0 rows → 409 not_pending
    BE->>M: verify the STORED token (byte-intact)
    M-->>BE: bad → 403 verification_failed (+rejected)
    BE->>BE: ns cross-check payload.tenant/product/draft_id vs request ns
    BE->>X: dispatchAction — the SOLE side-effect site
    X-->>BE: ok → resolveDraft approved → 200
    Note over BE: ExecutorUnavailable → 501 + release to pending<br/>ExecutorPrecondition → 422 + release<br/>indeterminate throw → 500, draft STAYS "approving" (operator-visible)
```

Executors run with **Core-held credentials** — the agent process never holds them.
Hermes-native approval semantics (once/session/always) are explicitly denied.

## Key files

| Path | Role |
|---|---|
| `BE/src/server.ts` / `src/app.ts` | boot + self-test + route map |
| `BE/src/middleware/auth.ts` | JWT gate, `tenantOf`/`productOf` |
| `BE/src/lib/product.ts` + `lib/tenancy.ts` | the product discriminant + per-user tenant |
| `BE/src/db/shinraiDb.ts` | the ns-gated data plane (all SQL) |
| `BE/src/lib/moat.ts` + `moat/hmac/agentApprovals.ts` + `routes/approvals.ts` + `lib/actionExecutors.ts` | the whole moat |
| `BE/src/events/emitter.ts` + `events/protocol.ts` | the SSE contract |
| `BE/src/lib/agentRuntime.ts` + `routes/chats.ts` | the agent turn |
| `BE/src/lib/gbrainClient.ts` + `lib/brainClient.ts` | GBrain seam (`groundInBrain`) |
| `BE/src/lib/google/sync.ts` | connector poller |

## Extension points

- **New executor:** `registerActionExecutor(kind, fn)` + wire at boot.
- **New ns-gated store:** table with `(tenant_id, product, id)` PK in `ensureSchema` +
  `Handle` methods + types in `shinraiDb.d.ts`.
- **New route:** an `xRouter()` mounted under `/agent` in `app.ts`.
- **New event type:** extend the union + guard in `events/protocol.ts` (FE decodes by type).
- **New approval action:** requires widening the frozen union in Node + Python + parity
  gates — treat as an ADR-level change, not a routine PR.

## Failure modes & debugging

| Condition | Behavior |
|---|---|
| `SHINRAI_MOAT_SECRET` unset/short | every approve → 403; OAuth/IMAP decrypt throws |
| `SUPABASE_JWT_SECRET` unset/<32 | all authed routes 401 (`/health` still 200) |
| `SHINRAI_BRAIN_URL` unset | grounding silently OFF (search → `[]`); brain routes 503 |
| runtime URL/key unset for a product | 503 `AgentRuntimeUnavailable` — never a shared default |
| executor missing / precondition | 501 (draft → pending) / 422 with reason |
| indeterminate executor throw | 500, draft stuck `approving` — **intentional**, operator decides |

Debug: `/health` (liveness/version/boot marker); log prefixes `[shinrai-be]`, `[sync]`,
`[brain]`, `[memory]`, `[approvals]`, `[shinrai-db]`; smoke tests `BE/tests/*.smoke.mjs`
and unit tests `BE/tests/unit/*.test.mts`.

## Known gaps / TODO

!!! warning "TODO – requires architectural clarification"
    - **Demo vs per-user tenancy:** signup grants a per-user tenant, while
      `ensureDemoUser()` still seeds the shared `tenant-corp-0001`/`tenant-edu-0001`.
      Confirm the intended production posture (comments call this demo-only Phase A auth).
    - **Prod auth-flag combo:** the intended production combination of
      `SHINRAI_DEMO_ONLY_AUTH` / `SHINRAI_DISABLE_SIGNUP` / `SHINRAI_ALLOW_DEV_LOGIN` is
      undocumented in-repo.
    - **Audit:** the README lists audit as a responsibility, but no dedicated audit table
      or route exists in `src/` — persistence location unknown (possibly `run_events` only).
    - **Quote corpus schema (M3.2)** not yet landed — quotes ride generic GBrain retrieval.
    - Conductor **VERIFIER** role is reserved/eval-gated, not implemented.

## Related

- [API → Backend](../api/backend.md) — the full route reference
- [Authentication & the Moat](authentication.md) · [Agent Runtime](agents.md)
- [GBrain](gbrain.md) · [Chat pipeline](../pipelines/chat.md)
- [Services → Backend](../services/backend.md) · [ADR-0004](../adr/0004-hmac-approve-then-send.md) · [ADR-0005](../adr/0005-edu-corp-namespace-separation.md)
