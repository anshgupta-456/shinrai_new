# DURABLE-RUN-PLAN — the agent keeps working even if the page changes
> Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · drafted 2026-06-14
> Source: workflow `wf_4cbcfe75-741` (map → 3 scored designs → synthesis), grounded in real file/line refs.

## 🟢 SHIPPED + LIVE-VERIFIED 2026-06-14
BE steps 1–4 + reaper/retention/cascade + FE reload/return reconnect — DEPLOYED to
shinrai.shristyverse.com (ws-product-smoke ALL GREEN). Adversarially reviewed
(`wf_4e84668c`: moat-safe, ns-clean, seq-monotonic; 3 must-fixes closed). **Live proof:**
a turn fired then the client DISCONNECTED mid-stream → the run continued server-side to
`status=finished`, fully journaled (6 events, run-level seq 1..6, run_started…run_finished),
**TOKEN_LEAK=false**. Login intact (the audit demo-credential gate + the core-be flag wiring).
The FE `/active-run` reconnect path fires on chat-open in production. Hermetic gates:
turn.smoke (resume replays a completed run over SSE, ns-gated) + store.smoke (cascade).
**Deferred:** cross-page dock-follow (lift AssistantDock into the shell layout) — reload/return
survival ships now; the dock-relocation is a separate slice.

## The problem (root-caused)
The hermes runtime **already** keeps a run executing server-side: `api_server` does
`create_task(_run_and_close)`; closing the events GET only pops a queue — it does NOT stop the run.
So the agent doesn't need new "keep working" machinery. **Two bugs in OUR code kill it:**

1. **BE** — `agentRuntime.runChatTurn` uses ONE `AbortController` for both the hermes drive-loop
   (POST `/v1/runs` + GET `/v1/runs/{id}/events`) and the browser stream, and `chats.ts` fires
   `turn.abort()` on `res.on('close')`. Navigating away aborts the controller → stops the BE
   consumer AND POSTs `/stop` to hermes → the run dies.
2. **FE** — `AssistantDock` is mounted per-page (unmounts on navigation), there is no FE-tracked
   `run_id`, and `postTurn` is a one-shot fetch-stream with no reconnect path.

Fix is **100% Core BE + FE + DB — zero vendored-tree edits** (invariant #6 honored).

## Chosen design (scored 8/10; beat polling 7.5 and pure-subscriber 7.5)
Run = a **first-class ns-gated DB resource** (`runs` + `run_events`) + a **global route-independent
AssistantDock** + **replay-from-cursor-then-tail** reconnect.

Two correctness traps the design caught:
- The `SseEmitter` per-instance `seq` resets to 0 on every fresh emitter → it **cannot** be the durable
  cursor. Use a **DB-assigned run-level seq** (`COALESCE(MAX(seq),0)+1` within `(ns,run_id)` — the
  `appendTurn` pattern). Replay writes stored frames **verbatim** (never through a re-stamping emitter).
- The FE turn reducer is **additive** (`turn.content + ev.delta`) → reconnect must replay **`seq > after`**
  only (not the full stream), or content doubles.

## Steps
1. **DB** (`BE/src/db/shinraiDb.ts`, `.d.ts`): two ns-gated tables.
   - `runs` PK `(tenant_id, product, run_id)`; cols `chat_id, persona, status CHECK in
     ('active','finished','error','cancelled'), hermes_run_id, started_at, finished_at,
     terminal_code, terminal_message`.
   - `run_events` PK `(tenant_id, product, run_id, seq)`; cols `event_type, payload_json, created_at`
     + index `(tenant_id, product, chat_id)`.
   - Handle methods (each binds `...this.ns` first; foreign id → null/[] = 404-as-separation):
     `insertRun, updateRunTerminal, getRun, getActiveRunForChat, appendRunEvent` (DB-assigns seq),
     `getRunEventsSince(run_id, afterSeq)`.
2. **Split the AbortController** (`agentRuntime.ts`): run/timeout controller ≠ connection. `turn.abort()`
   no longer fires it on socket close. `insertRun` on the validated 202; `updateRunTerminal` on terminate.
   Keep the exactly-once `terminalSent` guard, the stream-ended fallback, and the byte-intact
   `insertDraft` path UNCHANGED.
3. **Coalescing journal tee** (in `runChatTurn`, NOT in `emitter.ts`): buffer text/thinking deltas,
   flush one coalesced `run_event` row per ~250ms or immediately on any structural frame
   (`tool_call_*, approval_draft, agent_sources, citation_verification, agent_handover,
   clarify_request, memories_used, run_started, run_finished, run_error`). Journal the **token-OMITTED**
   `approval_draft` frame (never the raw tool.result). Reuse the 256KB thinking cap; add a per-run
   row-count cap that fail-closed terminates on breach.
4. **Routes** (`chats.ts`): `res.on('close')` only detaches (no abort). Add `GET
   /agent/chats/:chat_id/active-run`; `GET /agent/chats/:chat_id/runs/:run_id/events?after_seq=N`
   (ns-gate → replay `getRunEventsSince` verbatim → if terminal emit synthetic terminal + close, else
   attach to live tail); `POST /agent/chats/:chat_id/runs/:run_id/stop` (ns-verified → hermes /stop +
   `updateRunTerminal('cancelled')`).
5. **Per-run subscriber registry** (`agentRuntime.ts`): keyed by `run_id` (Set of attached emitters);
   the journal tee fans out to all subscribers AND persists once; idempotent terminate across N emitters;
   drop a subscriber on its `res 'close'`.
6. **Rehydrate `clarifyRuns`** from `getRun` (re-derive baseUrl/key from `runtimeFor(product)` — not
   secrets); optionally rebuild from `runs WHERE status='active'` at boot.
7. **FE global dock** (`(shell)/layout.tsx`, `AssistantDock.tsx`, `coreClient.ts`, `app-context.tsx`):
   lift the dock into the shell layout; persist `{run_id, chat_id, status, lastSeq}`; on mount/route
   change, if no live stream, `getActiveRun` → `resumeRun(runId, lastSeq, onEvent)` → feed frames into
   the EXISTING `reduceTurnEvent`; track `lastSeq` from each frame's envelope.
8. **FE assistant page** (`assistant/page.tsx`): on `?chat=`, `getActiveRun` → `resumeRun(after_seq=0)`
   to rebuild the in-flight turn; wire Stop to `POST .../runs/:id/stop` (not just local abort).
9. **Retention sweep** + VENDOR note: prune terminal runs + `run_events` >~24h (archive-never-delete,
   invariant #10); document that the BE must remain the SOLE hermes events consumer (don't patch the
   vendored 300s queue TTL).

## Invariants preserved
- **#1 moat**: token stays only in `approvals`; journal the token-omitted frame; approve = CAS, never re-sign.
- **#3 Edu⟂Corp**: ns-PK + bind `...this.ns` first; product from the handle/session, never the body/run_id;
  foreign/unknown run_id → 404; the global dock rejects a corp run under an edu session.
- **#4 on-prem**: same local per-(tenant×product) SQLite; zero new egress.
- **#5 fail-closed**: 404 unknown/foreign; replay-then-close terminal runs; a journal-write failure still
  flips `runs.status` terminal (no infinite tail); exactly-once terminate preserved.
- **#6 vendored read-only**: zero edits to `agents/hermes`.

## Test plan (gates)
- **Navigate-away-and-back LIVE** (headline, chrome on the public URL vs the real 26B): long JA turn →
  navigate email→calendar mid-stream → return → same `run_id`, missed frames backfill via `after_seq`,
  tail resumes to `run_finished`, BE `/stop` NOT called.
- **Reload mid-run**: `getActiveRun` finds it, `resumeRun(after_seq=0)` rebuilds the full turn.
- **Content-no-doubling**: replayed final content == uninterrupted content.
- **Moat survives + token-safe**: mint after navigating away → card re-renders from replayed
  token-omitted frame; approve once; replay = 409; grep `run_events` payload = NO token; byte-parity 20/20.
- **Separation (mutation-proven both ways)**: corp run_id under edu session (and vice versa) → 404 on
  active-run, events, stop; cross-product `run_events` list = [].
- **Clarify recovery** (incl. BE restart) · **Explicit stop** (tab-close does NOT cancel) · **Fail-closed**
  (journal-write failure still terminates) · **Write-volume** (coalescing bounds row count) ·
  **Regression**: moat-loop 13/13, brain-grounding, turn/store/separation, tsc, chrome console clean.

## Open questions (founder/PM decisions)
1. BE-restart-mid-run: accept replay-to-last-persisted + honest status (no live tail past hermes' 300s
   TTL), or invest in BE re-attach within the 5-min window?
2. Orphaned-run auto-cancel: auto-stop a run with zero subscribers for N min (protect a genius
   slot), or run to completion/timeout? (relates to NO-TIERS single-genius concurrency)
   — **the scarcity this question assumes has changed: `-np 2` was the legacy Product-WS engine; the
   H200 runs `-c 131072 -np 4`, so an orphaned run costs one of four slots, not one of two. Corrected
   2026-08-23; the question stands but is half as urgent as written.**
3. `run_events` retention window (24h proposed) + audit-view scope (reconnect-only vs post-run inspection).
