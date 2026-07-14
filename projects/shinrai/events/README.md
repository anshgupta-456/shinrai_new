# Events — the shared `ShinraiEvent` protocol

`protocol.ts` is the single wire contract between Core BE and the frontend: a
discriminated union (`run_started`, `text_delta`, `thinking_*`, `tool_call_*`,
`agent_plan(_step)`, `agent_sources`, `citation_verification`, `approval_draft`,
`approval_resolved`, `memories_used`, `clarify_request`, `ui_control`, …) plus the
`assertShinraiEvent` guard and supporting types (`AnswerCitation` with its bbox,
`PersonaKey`, `PlanStep`).

Rules:

- The BE imports this as `@core-events`; the **only** serializer to the wire is
  `BE/src/events/emitter.ts` (`SseEmitter`) — it stamps a monotonic `seq` + ISO `ts`
  and runs the guard per frame; a malformed frame **throws server-side and is never
  written** (this is what keeps moat tokens and citations wire-safe).
- The FE decodes purely by `type`. Adding an event = extend the union **and** the guard
  here; consumers switch on the new member.
- `AnswerCitation.bbox` defines the canonical citation-rectangle space (PDF points,
  top-left origin) that ingest and the FE viewer both honor.

Docs: [architecture/backend](../../docs/architecture/backend.md) ·
[pipelines/chat](../../docs/pipelines/chat.md)
