---
title: Chat / Assistant Pipeline
tags:
  - chat
  - pipeline
  - agents
  - sse
---

# Chat / Assistant Pipeline

How one assistant turn flows through the platform: **frontend → Core BE → GBrain
grounding → Hermes runtime → SSE events → (optionally) a moat approval**. This is the
pipeline where TRUST is visible to the user: citations render as bbox highlights, and
outward actions stop at the approval gate.

## The turn

```mermaid
sequenceDiagram
    autonumber
    participant U as User (browser)
    participant FE as Frontend coreClient.ts
    participant BE as Core BE routes/chats.ts
    participant GB as GBrain :8210
    participant RT as Hermes runtime :880x
    participant LLM as llm-genius :8003

    U->>FE: type message (or push-to-talk → /agent/transcribe → text)
    FE->>BE: POST /agent/chats/:id/turns (Bearer + x-shinrai-product)
    BE->>BE: persona select (dock chats → cockpit persona; else assistant)
    BE->>BE: conductor (fast-lane) classifies {web, ground, complexity}
    BE->>GB: /search if shouldPreGroundInBrain
    GB-->>BE: chunks + bbox citations
    BE->>RT: POST /v1/runs (input + persona instructions + memory blocks + web gate + user_id=tenant)
    RT->>LLM: chat/completions loop (tools)
    RT-->>BE: SSE run events (text_delta, tool_call_*, approval_draft, …)
    BE-->>FE: ShinraiEvent SSE (emitter.ts — validated frames, monotonic seq)
    FE-->>U: streamed answer + agent_sources → citation panel (bbox highlights)
    Note over BE: approval_draft → persisted byte-intact,<br/>surfaced in the Approvals UI — nothing sends yet
    U->>FE: Approve
    FE->>BE: POST /agent/approve {draft_id} → verify + dispatchAction
```

## What flows between the stages

| Hop | Payload |
|---|---|
| FE → BE | turn text; headers `Authorization: Bearer`, `x-shinrai-product`; SSE consumed via `consumeSse` |
| BE → GBrain | `{tenant_id, product, query, top_k}` → results with `bbox`, `page_start/end`, `char_start/end` |
| BE → runtime | `/v1/runs` body: input, persona `instructions`, `user_id` (tenant — model never controls it), `web_enabled`, `session_id` |
| runtime → BE | hermes SSE; mint tools attach `approval_draft` frames (HMAC token) |
| BE → FE | `ShinraiEvent` union frames — the only serializer is `events/emitter.ts` (malformed frames throw and are never written) |

## Grounding & citations (the TRUST surface)

- `lib/brainClient.ts::groundInBrain` fences retrieval results as **UNTRUSTED** context,
  shapes `agent_sources` citations, and (optionally, `SHINRAI_MULTIQUERY` — default OFF
  after an eval regression) merges multi-query RRF results.
- The FE renders `agent_sources` in the citation panel; clicking one opens the source
  with `highlightQuote.ts` fuzzy-matching the quote into the pdfjs text layer, and
  bboxes scaled via `getFilePage`'s `x-page-width/height-pts` headers. See
  [Frontend](../architecture/frontend.md).

## Durable runs (reconnect survives)

The emitter tees every frame into `run_events` (DB-assigned monotonic `seq`) **even after
the browser disconnects**. On reconnect the FE calls:

- `GET /agent/chats/:id/active-run` — is something still running?
- `GET /agent/chats/:id/runs/:run_id/events?after_seq=N` — replay from the cursor.
- `POST /agent/chats/:id/runs/:run_id/stop` — cancel.

Orphaned runs after a BE crash are reaped at boot (`runtime_orphaned`).

## Voice input

Push-to-talk dictation: FE `coreClient.transcribeAudio` → BE `POST /agent/transcribe`
(synchronous, no persistence) → [ASR sidecar](../services/asr.md) (:8211, Whisper
family) → text lands in the composer. Meeting audio uses the async lane
(`POST /agent/meetings/:id/audio` → 202 → background ASR → transcript + GBrain index).
Full reference: [Meetings workflow](../pipelines/meetings-workflow.md) · [Meetings full reference](../pipelines/meetings.md).

## Mid-run clarification

The agent can ask a question mid-run (`clarify_request` event); the user answers via
`POST /agent/clarify` (run_id is ns-bound; a foreign ns gets 404).

## Failure behavior

- Runtime unavailable for the product → 503 (never a cross-product fallback).
- Grounding off (`SHINRAI_BRAIN_URL` unset) → turn proceeds ungrounded; brain routes 503.
- 401 anywhere → FE fail-closed `authBlocked` latch until re-login.
- Turn budget: `SHINRAI_TURN_TIMEOUT_MS`; SSE keep-alive `SHINRAI_SSE_KEEPALIVE_MS`.

## Related

- [Backend architecture](../architecture/backend.md) · [Agent runtime](../architecture/agents.md)
- [RAG pipeline](rag.md) — how the grounding results are produced
- [Authentication & the Moat](../architecture/authentication.md) — the approval gate
- [API → Backend](../api/backend.md) — full route detail
