---
title: Core backend API
tags:
  - api
  - backend
  - sse
  - moat
---

# Core backend API

Route reference for core-be (`projects/shinrai/BE`, `http://localhost:3001`). Design rationale: [architecture/backend](../architecture/backend.md); operations:
[services/backend](../services/backend.md).

!!! info "Namespace rules (apply to every `/agent/*` route)"
    - **Tenant is ALWAYS taken from the verified JWT** (`tid`, falling back to `sub`) — never
      from a header, body, or query.
    - **Product is taken ONLY from the `X-Shinrai-Product` header** (`corporate | education |
      factory`, lowercased). Missing, unknown, or duplicate header → **400 `invalid_product`**
      (default-DENY; the body/query are never read for product).
    - A JWT carrying a `prd` claim is cross-checked against the header → **403
      `product_mismatch`** on mismatch. Any auth failure → **401**.
    - Cross-tenant / cross-product / missing ids read as **404** (404-as-separation).

```mermaid
graph LR
  FE[core-fe :3137] -->|no auth| H["/health"]
  FE -->|"public, 10/min/IP"| AU["/auth/*"]
  FE -->|"Bearer JWT + X-Shinrai-Product"| AG["/agent/* (requireAuth)"]
  RT[hermes agent runtime] -->|"x-service-key ≥32, timing-safe<br/>Cloudflare headers → 404"| IR["/internal/read/*"]
  AG --> SC["sidecar proxies: ingest :8209 · asr :8211 · factory :8420"]
  AG --> DB[("ns-gated SQLite planes")]
```

## /health

| Method + path | Auth | Response |
|---|---|---|
| `GET /health` | none | liveness + version + `boot_marker: shinrai-be-p9` |

## /auth — public, rate-limited

Fixed-window rate limit: **10 requests/min/IP**. JWT minted rich:
`{sub, tid, prd, role: "authenticated", email}`, HS256, `expiresIn` 12 h
(see [architecture/authentication](../architecture/authentication.md)).

| Method + path | Body | Response | Status codes |
|---|---|---|---|
| `POST /auth/login` | `{email, password, product}` | `{ok, token, tenantId, product, displayName}` | 401 `invalid_credentials`, 403 `no_membership`, 400 `invalid_product`, 429 `rate_limited` |
| `POST /auth/signup` | `{email, password (≥6), product, displayName?}` | same + `created: true` | 403 when `SHINRAI_DISABLE_SIGNUP=1`, plus the login codes |
| `POST /auth/switch-product` | Bearer + `{product}` | `{ok, token, tenantId, product}` — auto-provisions per-user factory membership | 401/400/403 as above |

`SHINRAI_DEMO_ONLY_AUTH=1` restricts login to the demo email.

```bash
curl -s http://localhost:3001/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"user@shinrai.shristyverse.com","password":"password123","product":"corporate"}'
# → {"ok":true,"token":"<jwt>","tenantId":"tenant-corp-0001","product":"corporate","displayName":"..."}
```

## /agent/chats — chat store + the agent turn

All routes: `Authorization: Bearer <jwt>` + `X-Shinrai-Product`. Full turn pipeline:
[pipelines/chat](../pipelines/chat.md).

| Method + path | Purpose |
|---|---|
| `GET /agent/chats/` | list chats, newest first |
| `GET /agent/chats/:chat_id` | one chat (404-as-separation) |
| `POST /agent/chats/` | create |
| `PATCH /agent/chats/:chat_id` | rename (`{title}`) |
| `DELETE /agent/chats/:chat_id` | delete — cascades turns + runs + run_events |
| `GET /agent/chats/:chat_id/turns` | turn history |
| `POST /agent/chats/:chat_id/turns` | **THE agent turn** — SSE stream of ShinraiEvents |
| `POST /agent/chats/:chat_id/suggest` | fast-lane follow-up suggestions |
| `GET /agent/chats/:chat_id/active-run` | reconnect discovery |
| `GET /agent/chats/:chat_id/runs/:run_id/events?after_seq=N` | durable-run SSE replay from the `run_events` cursor |
| `POST /agent/chats/:chat_id/runs/:run_id/stop` | stop a running turn |

`POST .../turns` body: `{message: string (required, non-empty), web_enabled?: boolean,
locale?: string}` → 400 `bad_request` when `message` is missing. The turn injects the web gate
(FE defaults web ON; `detectWebIntent`/conductor can only ADD web/grounding), UI-locale readout
precedence, brain pre-grounding (`shouldPreGroundInBrain`), memory blocks
(episodic/handover/workspace/semantic), and the conductor plan. Dock chats (`dock-{page}`)
select a cockpit persona (email→inbox, calendar, grading, exams); everything else gets
`assistant`. Config failures pre-flight as plain **503** before the stream opens.

```bash
curl -N http://localhost:3001/agent/chats/$CHAT_ID/turns \
  -H "Authorization: Bearer $TOKEN" \
  -H 'X-Shinrai-Product: corporate' \
  -H 'Content-Type: application/json' \
  -d '{"message":"Summarize the unread RFQ thread","web_enabled":false}'
# ← text/event-stream frames: data: {"type":"run_started",...} ... {"type":"run_finished",...}
```

## /agent/files

| Method + path | Purpose |
|---|---|
| `GET /agent/files/` | list |
| `GET /agent/files/:file_id` | metadata |
| `GET /agent/files/:file_id/audio` \| `/content` \| `/text` \| `/preview` | original file bytes / extracted text / preview — `text`/`preview` proxy the ingest sidecar (`SHINRAI_INGEST_URL`) |
| `GET /agent/files/:file_id/pages/:n` | rendered page + `x-page-width-pts`/`x-page-height-pts`/`x-page-count` headers (bbox scaling) |
| `POST /agent/files/` | create metadata row |
| `DELETE /agent/files/:file_id` | delete + GBrain un-index |

## /agent/approvals — the moat gate

`draft_id` must match `^draft_[0-9a-f]{32}$` → else 400 `invalid_draft_id`. The stored HMAC
token is **never returned** by the list route; only the agent stream ever carried it.

| Method + path | Purpose | Status codes |
|---|---|---|
| `GET /agent/approvals[?status=]` | list drafts — metadata only | 200 |
| `POST /agent/approve` `{draft_id}` | verify + land the side effect exactly once | 200 `{draft_id, outcome:"approved"}`; 400; 409 `not_pending`; 403 `verification_failed` \| `namespace_mismatch`; 501; 422; 500 |
| `POST /agent/reject` `{draft_id}` | CAS + reject, **no side effect, no verify needed** | 200 `{draft_id, outcome:"rejected"}`; 400; 409 |

Approve sequence (fail-closed): `claimDraft` one-shot CAS `pending→approving` (0 rows → **409
not_pending**) → `verifyApprovalToken` on the **stored** token (bad → **403
verification_failed**, draft rejected) → cross-check `payload.tenant_id/product/draft_id` vs the
verified request ns (mismatch → **403 namespace_mismatch**, rejected) → `dispatchAction` (the
sole side-effect site) → `resolveDraft approved`. Executor outcomes: `ExecutorUnavailable` →
**501** + claim released to pending; `ExecutorPrecondition` → **422** + release (carries
reason); indeterminate throw → **500** and the draft **stays `approving`** (operator-visible,
fail-closed).

```bash
curl -s http://localhost:3001/agent/approve \
  -H "Authorization: Bearer $TOKEN" \
  -H 'X-Shinrai-Product: corporate' \
  -H 'Content-Type: application/json' \
  -d '{"draft_id":"draft_0123456789abcdef0123456789abcdef"}'
# → {"draft_id":"draft_0123...","outcome":"approved"}
```

## Inbox & calendar read plane

| Method + path | Purpose |
|---|---|
| `GET /agent/inbox/threads` · `GET /agent/inbox/threads/:id` | mirrored threads (502 upstream → FE shows empty list). `?label=<gmail_label_id>` filters by a user label (**400 `invalid_label`** on a malformed id; Gmail AND-s it with the folder label). Rows carry `label_ids[]`. |
| `POST /agent/inbox/threads/:id/archive` \| `/trash` \| `/read` \| `/unread` | mailbox actions |
| `POST /agent/inbox/threads/:id/summarize` | AI thread summary |
| `GET /agent/inbox/labels` | **E2** — the mailbox's own labels → `{labels:[{id,name,type:"user",color?}]}`. User labels only (Gmail `system` labels are folder/state plumbing). Deterministic, no AI. `no-store`. |
| `GET /agent/inbox/triage` | **E1** — `{counts:{needs_reply,waiting_on,fyi}, threads:{<thread_id>: bucket}, folder}`. Deterministic (see below) — **no model call**. `no-store`. |
| `GET /agent/calendar/events` | read-only from the calendar mirror |

### Connectors & Today's Briefing (A1/A2)

One connector framework (`lib/connectors/*`) behind a normalized fact layer — Assistant/Home/Brain
consume this, never Gmail/Calendar/GitHub directly. All ns-gated, `no-store`.

| Method + path | Purpose |
|---|---|
| `GET /agent/connectors` | `{connectors:[ConnectorStatus]}` — connection · sync · account label · scope names · capabilities, for all connectors. **Fail-safe:** a broken connector reports `sync.state:"error"`; the request still 200s. No credential is ever in the response. |
| `GET /agent/briefing` | **A1** — `{items:[BriefingItem], connectors:[…], generated_at}`. **Deterministic** (counted signals → fixed bilingual templates, **no model call**), so it cannot fabricate. Each item carries `sources[]` + `evidence[]` — the grounding audit trail. BE-cached per-ns (`SHINRAI_BRIEFING_TTL_MS`, default 60s). |
| `POST /agent/connectors/github` | Link a GitHub PAT `{token, scopes?}`. Verified against the API **before** storage, then encrypted at rest (AES-256-GCM, `google/tokenStore.ts`). `400 invalid_token` on failure; the token is never echoed back. |
| `DELETE /agent/connectors/github` | Unlink — removes the encrypted credential from this ns. |

**Grounding path (one pipeline, no new AI).** The briefing's items also render as a fenced UNTRUSTED
context block (`briefingBlock`, same house style as `memory.ts`) and are appended to the Assistant
turn's `extraInstructions` in `routes/chats.ts` — the identical path semantic/episodic/workspace
context already travels, inheriting the same `scanForThreats` pass. The Assistant grounds on connector
data through the existing reasoning pipeline; there is no second model.

**Connector framework guarantees** (`lib/connectors/`):

- **Normalized layer** — every connector emits `NormalizedSignal`s; nothing above the connector layer
  knows a provider. Adding a connector = a module + one registry line, no Assistant change.
- **Security** — a `ConnectorStatus` is credential-free (account label + scope names only); tokens
  live encrypted, are decrypted only inside the connector, and never reach the LLM.
- **Fail-safe** — `registry.ts` wraps every call in `safeStatus`/`safeSignals`; a connector cannot
  throw into a caller, so one failure never breaks another connector or a page.
- **Deterministic** — the Briefing has no generator, so "today looks busy" is structurally
  impossible. Gmail buckets reuse E1's `triageBucket` (one source of truth with the Email page).
- Pure core is unit-tested: `tests/unit/connectors.test.mts` (15 tests).

### Inbox triage (E1) — deterministic by design

`GET /agent/inbox/triage` classifies from **message direction + read state**, not the model:

| Condition (in order) | Bucket |
|---|---|
| last message's sender == the connected mailbox address | `waiting_on` (they owe you a reply) |
| thread is unread | `needs_reply` |
| otherwise | `fyi` |

- **Why not AI:** classifying every thread on every render would be slow and burn Gmail *and* GPU
  quota for something the direction already answers exactly. Listing stays free.
- **Degrade:** if the account row (own address) is missing, it falls back to
  `unread ? needs_reply : fyi` rather than mislabelling everything `waiting_on`.
- **Omitted on purpose:** the design mock also shows an *Auto-archived* chip. Nothing in this lane
  archives mail, so there is no honest number for it — it is **not** returned, and the FE shows it in
  sample/preview only. See [BACKEND-SERVICES-PLAN](../BACKEND-SERVICES-PLAN.md).
- Pure core (`bareAddress` / `sameAddress` / `triageBucket` in `lib/google/triage.ts`) is unit-tested:
  `tests/unit/google_triage.test.mts`.

## OAuth & IMAP connectors

| Method + path | Purpose |
|---|---|
| `GET /agent/oauth/google/setup-hint` · `/status` · `/start` | Google OAuth lifecycle |
| `GET /agent/oauth/google/callback` | **unauthenticated** OAuth callback |
| `DELETE /agent/oauth/google` | disconnect |
| `GET /agent/imap/status` | connector state |
| `POST /agent/imap/connect` | test-connects **before** storing; password encrypted AES-256-GCM; refuses (400 `invalid_config`, `host_invalid`) a mail host whose IP literal **or resolved name** is loopback, link-local (incl. the 169.254.169.254 metadata address) or unspecified, IPv4 and IPv6. RFC1918 is allowed for on-prem servers. `SHINRAI_MAIL_ALLOW_LOOPBACK=1` allows loopback for a local test server only (`lib/imap/mailHostGuard.ts`; checked at connect, not on each sync) |
| `POST /agent/imap/sync` | trigger poll |
| `DELETE /agent/imap` | disconnect |

## Brain, memory & omnisearch

| Method + path | Purpose | Status codes |
|---|---|---|
| `POST /agent/brain/search` | GBrain search proxy | honest **503** when grounding is off (`SHINRAI_BRAIN_URL` unset) |
| `GET /agent/brain/memory` | memory-v2 facts | 200 / 503 |
| `GET /agent/search` | federated Spotlight over chats + files + brain, ns-gated | 200 |

## Ingest, meetings & transcribe (sidecar proxies)

| Method + path | Purpose | Notes |
|---|---|---|
| `POST /agent/ingest?filename=` | RAW bytes in → BE builds multipart to the ingest sidecar → chunks indexed into GBrain → file row registered | resp `{file, chunks_indexed}`; max 25 MB; extension allow-list; audio routes to ASR |
| `POST /agent/meetings/:meeting_id/audio?filename=&lang=` | meeting recording upload | **202** + background ASR → transcript record + GBrain index |
| `POST /agent/meetings/:meeting_id/minutes/generate?title=&locale=&template=&notes=` | genius minutes synthesis | **200** `{minutes_md, meeting_id}`; moat commit via agent mint |
| `POST /agent/transcribe?filename=` | synchronous dictation | **no persistence**; resp `{text, language}`; proxied to [services/asr](../services/asr.md) `:8211` |

```bash
curl -s "http://localhost:3001/agent/ingest?filename=contract.pdf&async=1" \
  -H "Authorization: Bearer $TOKEN" \
  -H 'X-Shinrai-Product: corporate' \
  -H 'Content-Type: application/octet-stream' \
  --data-binary @contract.pdf
# → {"file":{...},"chunks_indexed":42}
```

## FACTORY plane — `X-Shinrai-Product: factory` only

Proxies to the FACTORY sidecar (`SHINRAI_FACTORY_URL`, default `http://factory:8420`). Job and
sample ids are regex-validated (`^[0-9a-f]{32}$`, `^[a-z0-9_]+$`) as SSRF/path-traversal guards.

| Method + path | Purpose |
|---|---|
| `POST /agent/factory/source-pages` | drawing source-page extraction |
| `GET /agent/factory/samples` · `GET /agent/factory/samples/:id/image` · `POST /agent/factory/samples/:id/job` | sample corpus (69-PDF `ai-test-data`) |
| `POST /agent/factory/jobs` | raw sketch/drawing upload → **202** + job id |
| `POST /agent/factory/jobs/from-ir` · `PATCH /agent/factory/jobs/:id/ir` · `POST /agent/factory/jobs/:id/instruct` | IR-driven job creation / clarify edits (FE sends `X-Idempotency-Key`) |
| `GET /agent/factory/jobs/:id` | poll — terminal `ready \| failed \| needs_clarify` |
| `GET /agent/factory/jobs/:id/source` \| `/parts` \| `/scad` \| `/ir` \| `/preview` \| `/mesh` \| `/stl` \| `/step` \| `/dxf` \| `/cadquery` | artifact reads |
| `POST /agent/factory/jobs/:id/select-part` · `/split` | multi-part handling |
| `GET /agent/factory/cases/stats` · `GET /agent/factory/cases` · `GET /agent/factory/cases/:caseId` | RFQ case workflow reads |
| `POST /agent/factory/cases` · `/from-thread` · `/:caseId/files` · `/:caseId/quote/draft` · `PATCH /agent/factory/cases/:caseId` | RFQ case writes |
| `POST /agent/quotes/match` · `POST /agent/quotes/draft` | past-quote matching via GBrain (factory-only) |
| `GET /agent/drawings/threads` | drawings cockpit (factory-only) |

## Clarify & page agent

| Method + path | Purpose | Status codes |
|---|---|---|
| `POST /agent/clarify` | answer a pending mid-run clarify question; `run_id` → ns binding | foreign ns → 404 |
| `POST /agent/ui/plan` | in-page DOM agent planner | gated by `SHINRAI_PAGE_AGENT`; FE maps 503 → `page_agent_disabled` |

## /internal/read — runtime→BE read channel

**Not** under `/agent`. Gated by `SHINRAI_RUNTIME_SERVICE_KEY` (≥32 chars, timing-safe compare).
Any request carrying Cloudflare headers (`cf-ray` / `cf-connecting-ip`) is rejected as **404**
(loopback-only posture). Namespace comes from `x-shinrai-tenant` + `x-shinrai-product` headers
(the caller is the trusted runtime, not a user). Bodies truncated to 4000 chars.

| Method + path | Purpose | Status codes |
|---|---|---|
| `GET /internal/read/inbox/threads` | thread list | 200; key unset → **503**; wrong key → **401** |
| `GET /internal/read/inbox/threads/:id/messages` | messages | same |
| `GET /internal/read/inbox/search` | inbox search | same |
| `GET /internal/read/calendar/events` | calendar reads | same |

## Related

- [architecture/backend](../architecture/backend.md) — moat, ns invariants, event bus design
- [services/backend](../services/backend.md) — boot, planes, env vars, debugging
- [architecture/authentication](../architecture/authentication.md) — JWT claims + product switching
- [pipelines/chat](../pipelines/chat.md) — the SSE turn end-to-end
- [pipelines/meetings-workflow](../pipelines/meetings-workflow.md) — operator workflow
- [pipelines/meetings](../pipelines/meetings.md) — full reference (API, audit)
- [services/asr](../services/asr.md) · [api/ingest](ingest.md) · [api/gbrain](gbrain.md) — the proxied sidecars
