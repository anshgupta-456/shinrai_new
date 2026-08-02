---
title: Meetings — API Specification
tags: [meetings, api]
status: normative
date: 2026-08-02
---

# Part VII — API Specification

Parent: [Meetings System Architecture](index.md).

**Auth (all):** `Authorization: Bearer <jwt>` + `X-Shinrai-Product: corporate` (Education/Factory → 403/redirect at FE; BE fail-closed).  
**Cache:** `Cache-Control: no-store` on all meeting reads/writes.

---

## 1. Existing — keep (compat)

### `POST /agent/meetings/:meeting_id/audio`

| | |
|---|---|
| **Query** | `filename`, `lang?=ja\|en`, optional `supersede=1` |
| **Headers** | optional `Idempotency-Key` (M2+) |
| **Body** | raw audio bytes ≤ 250 MiB |
| **202** | `{ "recording": FileRow, "run_id": string }` — `run_id` required when orchestrator ON |
| **400** | `bad_request` |
| **409** | `active_run_exists` — another non-terminal run for this meeting ([ADR-0019](../../adr/0019-meetings-active-run-policy.md)); body includes `run_id` |
| **415** | `unsupported_format` |
| **507** | `quota_exceeded` / `disk_reserve` ([ADR-0020](../../adr/0020-meetings-tenant-disk-quotas.md)) |
| **Idempotency** | Same key + same hash → return existing recording/run |
| **Concurrency** | At most one **active** run per meeting; enqueues job; does not wait for ASR |
| **Rate limit** | Platform default; recommend 10 uploads/min/tenant |
| **FE** | Must bind UI to returned `run_id`. Heuristic `recordings[0]` is **forbidden** when orchestrator ON |

**Example**

```http
POST /agent/meetings/evt_123/audio?filename=rec.webm&lang=ja
Authorization: Bearer …
X-Shinrai-Product: corporate
Content-Type: audio/webm

<bytes>
```

```json
{
  "recording": {
    "file_id": "recording_abc",
    "kind": "recording",
    "meta": "{\"meeting_id\":\"evt_123\",\"status\":\"transcribing\",\"run_id\":\"run_01H\"}"
  },
  "run_id": "run_01H"
}
```

### `POST /agent/meetings/:meeting_id/minutes/generate`

| | |
|---|---|
| **Query** | `locale`, `title`, `template`, `notes` (≤4000) |
| **200** | `{ "minutes_md", "meeting_id", "run_id", "minutes_content_hash", "transcript_content_hash", "degraded", "degraded_codes"? }` |
| **404** | transcript not ready |
| **503** | genius_unavailable (if no fallback policy) |
| **Validation** | meeting_id ≤120; title ≤200 |

---

## 2. Normative additions (M3)

### `GET /agent/meetings/:meeting_id/runs`

**200** `{ "runs": MeetingRunSummary[] }` newest first.

### `GET /agent/meetings/runs/:run_id`

**200**

```json
{
  "run_id": "run_01H",
  "meeting_id": "evt_123",
  "status": "awaiting_approval",
  "stages": [
    { "stage": "asr_transcribe", "status": "succeeded", "finished_at": "…" }
  ],
  "artifacts": {
    "transcript_ir": { "artifact_id": "…", "content_hash": "sha256:…" }
  },
  "progress": { "percent": 72, "current_stage": "minutes_validate" }
}
```

**404** unknown run / wrong ns.

### `POST /agent/meetings/runs/:run_id/rerun`

**Body** `{ "from_stage": "asr_transcribe", "confirm": true }`  

**200/202** `{ "plan": RerunPlan, "run_id": "…" }`  

**Errors:** `409` run busy; `409` `run_sealed` if verbatim `from_stage` and `minutes_committed` exists ([ADR-0010](../../adr/0010-meetings-post-commit-verbatim-immutability.md)); `400` unknown stage; `422` confirm false with plan preview only (`confirm=false` returns plan without execute).

### `GET /agent/meetings/runs/:run_id/transcript`

**200** TranscriptIR JSON (or redirect to signed blob — on-prem: auth stream).

### `PATCH /agent/meetings/runs/:run_id/speakers`

**Body** `{ "overrides": { "S1": "Tanaka" } }` → writes `speaker_overrides` artifact; enqueues `transcript_reconstruct`; does not rewrite ASR labels. Overrides **do not survive** diarize/ASR verbatim rerun ([ADR-0015](../../adr/0015-meetings-speaker-override-invalidation.md)).

### `POST /agent/meetings/runs/:run_id/mint`

Explicit mint (preferred when auto-mint off). Server reads `minutes_draft` bytes and builds moat body with `run_id`, `transcript_content_hash`, `minutes_content_hash`, `degraded`, `degraded_codes` ([ADR-0011](../../adr/0011-meetings-mint-byte-identity.md), [ADR-0016](../../adr/0016-meetings-degraded-provenance.md)). Optional client `minutes_md` must match draft hash.

**200** `{ "draft_id", "minutes_content_hash", "degraded" }`  

**Errors:** `422` `content_hash_mismatch`; `409` already committed; `404` missing draft/transcript.

### `POST /agent/meetings/runs/:run_id/cancel`

Cancel in-flight or awaiting run ([ADR-0017](../../adr/0017-meetings-asr-job-fencing.md)).

| | |
|---|---|
| **Effect** | Run → `cancelling` → `cancelled`; bump stage `generation`; best-effort ASR cancel by `job_id` |
| **200** | `{ "run_id", "status": "cancelled" }` |
| **409** | already terminal (`succeeded` / `superseded` / `cancelled`) |

---

## 3. Supporting APIs (unchanged ownership)

| Method | Path | Role |
|--------|------|------|
| GET | `/agent/calendar/events` | Schedule |
| GET | `/agent/files` | Legacy list |
| GET | `/agent/files/:id/audio` | Playback |
| GET | `/agent/approvals` | Pending |
| POST | `/agent/approve` | Moat commit |
| POST | `/agent/chats/:id/turns` | Legacy auto-mint |

---

## 4. ASR sidecar (internal)

`POST {SHINRAI_ASR_URL}/transcribe` — see [services/asr](../../services/asr.md). Additive: `num_speakers_hint`, `request_id`, `job_id`, `generation`. Response **must** echo `job_id`/`generation`. Optional `POST {SHINRAI_ASR_URL}/v1/cancel` `{ "job_id" }` ([ADR-0017](../../adr/0017-meetings-asr-job-fencing.md)). Orchestrator discards late responses with mismatched generation.

---

## 5. Error envelope (normative)

```json
{ "error": "code", "message": "human", "details"?: {} }
```

| Code | HTTP |
|------|------|
| bad_request | 400 |
| unauthorized | 401 |
| forbidden | 403 |
| not_found | 404 |
| conflict | 409 |
| active_run_exists | 409 |
| run_sealed | 409 |
| unsupported_format | 415 |
| unprocessable | 422 |
| content_hash_mismatch | 422 |
| genius_unavailable | 503 |
| asr_unavailable | 503 |
| quota_exceeded | 507 |
| disk_reserve | 507 |

Next: [Part VIII — Operations](operations.md).
