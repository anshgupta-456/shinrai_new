# Core BE (`@shristyverse/shinrai-be`)

The **policy wall** between clients and the AI appliance: auth (HS256 JWT), product
gating, the namespace-gated SQLite data plane, the **HMAC approve-then-send moat**
(verify + execute, never re-sign), the SSE event bus, connectors (Gmail/Calendar/IMAP),
and proxies to every sidecar (GBrain, ingest, ASR, Factory, hermes runtimes).

- **Stack:** Express + TypeScript ESM, run via `tsx` (no build step). Port `PORT`
  (default **3001**; compose also pins 3001).
- **Run:** `npm install && npm run dev` with `SHINRAI_DB_PATH` + `SUPABASE_JWT_SECRET`
  set (see `projects/shinrai/docs/LOCAL-DEV.md`).
- **Boot:** `src/server.ts` → moat self-test (crashes if the verifier is broken) →
  executor wiring → sync loop → `buildApp().listen`.
- **Tenancy:** tenant always from the JWT; product only from `X-Shinrai-Product`
  (default-DENY); `(tenant_id, product)` in every PK; Factory gets a separate DB file.

Key files: `src/app.ts` (route map) · `src/middleware/auth.ts` · `src/lib/product.ts` ·
`src/db/shinraiDb.ts` (all SQL) · `routes/approvals.ts` + `src/lib/moat.ts` +
`src/lib/actionExecutors.ts` (the moat) · `src/lib/agentRuntime.ts` + `routes/chats.ts`
(the agent turn) · `src/events/emitter.ts` (the only SSE serializer).

Tests: `npm run typecheck && npm run test:unit`; smoke: `tests/*.smoke.mjs`.

Docs: [architecture/backend](../../../docs/architecture/backend.md) ·
[api/backend](../../../docs/api/backend.md) ·
[services/backend](../../../docs/services/backend.md)
