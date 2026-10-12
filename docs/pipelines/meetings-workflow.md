---
title: Meetings Workflow
tags:
  - meetings
  - workflow
  - asr
  - moat
  - corporate
status: live
date: 2026-08-02
last_updated: 2026-08-02
---

!!! info "Corporate only"
    **`/corporate/meetings`** — record → CPU ASR → genius minutes → moat commit.

!!! abstract "Start here"
    **Product truth (GMeet companion / in-person, as built):** [SHINRAI Meet](../meetings/SHINRAI-MEET.md).
    This page is the **operator workflow** (record → ASR → minutes → moat).
    For the **normative engineering specification**, see
    **[Meetings System Architecture](../architecture/meetings/index.md)**.
    For API tables, audit notes, and troubleshooting, see
    **[Meetings — full reference](meetings.md)**.

# SHINRAI Meetings — Workflow Guide

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Product:** Corporate only — `/corporate/meetings`  
> **Last verified:** 2026-08-02

## What it does

The Meetings cockpit turns **meeting audio** into **diarized transcripts**, **AI-generated minutes**, and **committed records** — with nothing landing in the permanent store until a human approves via the HMAC moat (hanko seal).

**One sentence:** Calendar event (or ad-hoc workspace) → record/upload → CPU transcription → Gemma 4 genius minutes preview → agent mints draft → operator approves → minutes file saved.

## Architecture (3 layers)

| Layer | What | Where it runs |
|-------|------|----------------|
| **Layer 1 — Verbatim** | Speech-to-text + speaker diarization | CPU ASR sidecar `:8211` (kotoba-whisper / faster-whisper + sherpa-onnx) |
| **Layer 2 — Minutes** | Structured Markdown minutes (Summary, Decisions, Action Items, …) | GPU Gemma 4 26B genius `:8003` |
| **Layer 3 — Moat** | Human approve-then-commit | HMAC `meeting_minutes_writeback` → `POST /agent/approve` |

Layer 3 genius **audio-in** (optional future augment) is **not shipped** — CPU ASR is the sole verbatim backbone.

## End-to-end flow (operator view)

```
┌─────────────────────────────────────────────────────────────────────────┐
│ 1. OPEN MEETINGS                                                        │
│    /corporate/meetings                                                  │
│    Loads calendar events ±14 days (Google Calendar OAuth optional)      │
│    No events? → "adhoc-workspace" synthetic meeting still works         │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 2. SELECT MEETING                                                       │
│    meeting_id = Google Calendar event_id OR "adhoc-workspace"           │
│    MeetingsView shows workflow pipeline, pending approvals (no KPI grid)│
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 3. CAPTURE AUDIO                                                        │
│    A) Browser MediaRecorder (mic) → webm/m4a/ogg blob                  │
│    B) File upload → m4a, mp3, wav, webm, qta, mov, … (see allowlist)    │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 4. UPLOAD → ASR (background)                                            │
│    POST /agent/meetings/:meeting_id/audio                               │
│    → blob store (original audio)                                        │
│    → SQLite file row: kind=recording, status=transcribing              │
│    → HTTP 202 immediately; FE polls every 2.5s / 8s                       │
│    → ASR POST /transcribe (diarize=1)                                   │
│    → SQLite file row: kind=transcript (segments + speakers)             │
│    → GBrain index (fail-soft)                                           │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 5. REVIEW TRANSCRIPT                                                    │
│    SyncedTranscriptPanel: diarized lines, click-to-seek playback       │
│    Name S1/S2 — PATCH /speakers (saved; used in minutes)               │
│    Product truth: docs/meetings/SHINRAI-MEET.md                         │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 6. GENERATE MINUTES (preview only)                                      │
│    POST /agent/meetings/:id/minutes/generate?locale=&template=&notes=   │
│    Gemma 4 genius → minutes_md (Summary, Decisions, Action Items, …)    │
│    Shown in UI — NOT committed yet                                      │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 7. MOAT MINT (automatic after Generate)                                 │
│    FE upserts chat "minutes-{meetingId}"                                │
│    FE postTurn → agent calls meeting_minutes_writeback tool             │
│    HMAC draft → pending row in approvals table                          │
│    ApprovalCard appears in MeetingsView                                 │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ 8. OPERATOR APPROVE (hanko)                                             │
│    POST /agent/approve { draft_id }                                     │
│    Token verified byte-intact; executor runs                              │
│    → SQLite file row: kind=minutes, folder=/minutes                     │
│    Committed record — workflow step "Publish" turns green               │
└─────────────────────────────────────────────────────────────────────────┘
```

## Sequence diagram (services)

```mermaid
sequenceDiagram
    autonumber
    actor Op as Operator
    participant FE as MeetingsView / MeetingAudio
    participant BE as core-be
    participant Blob as blobStore
    participant ASR as shinrai-asr :8211
    participant GB as GBrain
    participant LLM as Gemma genius :8003
    participant RT as hermes runtime :8801

    Op->>FE: Open /corporate/meetings
    FE->>BE: GET /agent/calendar/events
    Op->>FE: Record or upload audio
    FE->>BE: POST /agent/meetings/:id/audio
    BE->>Blob: store original bytes
    BE->>BE: insertFile recording (transcribing)
    BE-->>FE: 202 Accepted
    BE->>ASR: POST /transcribe (async)
    ASR-->>BE: segments[], speakers[], text
    BE->>BE: insertFile transcript
    BE->>GB: index chunks (optional)

    Op->>FE: Generate minutes
    FE->>BE: POST .../minutes/generate
    BE->>LLM: llmComplete (genius)
    LLM-->>BE: minutes_md
    BE-->>FE: preview markdown

    FE->>RT: postTurn (commit exact markdown)
    RT->>BE: meeting_minutes_writeback mint
    BE->>BE: insertDraft pending
    Op->>FE: Approve (ApprovalCard)
    FE->>BE: POST /agent/approve
    BE->>BE: insertFile minutes (committed)
```

## Frontend map

| Route | File |
|-------|------|
| `/corporate/meetings` | `projects/shinrai/frontend/src/app/(shell)/[product]/meetings/page.tsx` |

| Component | Role |
|-----------|------|
| `MeetingsView.tsx` | Calendar picker, Join Google Meet, workflow pipeline bars, approval list (KPI grid removed) |
| `MeetingAudio.tsx` | Record/upload, generate minutes, transcript + preview |
| `SyncedTranscriptPanel.tsx` | Diarized transcript, search, speaker chips, minutes preview |
| `RecordingPlayer.tsx` | HTML5 audio + seek sync with transcript timestamps |
| `meetingTemplates.ts` | Minutes templates: standard, standup, decision_log, one_on_one |
| `AssistantDock` | Optional prep/draft via chat (parallel path to Generate) |

**Product gate:** Education and Factory do not expose meetings (`useProductSegmentGuard("corporate")`).

## Backend API (meetings-specific)

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/agent/meetings/:meeting_id/audio?filename=&lang=` | Upload raw audio → 202 + background ASR |
| `POST` | `/agent/meetings/:meeting_id/minutes/generate?locale=&title=&template=&notes=` | Genius minutes preview |

**Supporting routes used by the cockpit:**

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/agent/calendar/events?from=&to=` | Meeting schedule |
| `GET` | `/agent/files` | List recordings, transcripts, minutes |
| `GET` | `/agent/files/:id/audio` | Playback (native or ffmpeg → MP3) |
| `GET` | `/agent/approvals?status=pending` | Pending minutes drafts |
| `POST` | `/agent/approve` | Moat landing — commit minutes |
| `POST` | `/agent/chats` + `/agent/chats/:id/turns` | Agent mint path after Generate |

**Router:** `projects/shinrai/BE/src/routes/meetings.ts`

## ASR sidecar (Layer 1)

| Item | Detail |
|------|--------|
| **Service** | `shinrai-asr` on Docker network `shinrai-net`, host `127.0.0.1:8211` |
| **Compose** | `projects/shinrai/asr/docker-compose.yml` |
| **Endpoint** | `POST /transcribe` — multipart: `tenant_id`, `product`, `file`, optional `language`, `diarize=1` |
| **JA model** | `kotoba-whisper-v2.0-faster` |
| **EN/auto** | `faster-whisper-large-v3-turbo-ct2` (reruns kotoba if auto detects JA ≤20 min) |
| **Diarization** | sherpa-onnx (pyannote-seg-3.0 ONNX + 3D-Speaker embedding) — labels `S1`, `S2`, … |
| **Concurrency** | One job at a time (`_engine_lock`) on CPU |

BE calls ASR from `transcribeJob()` in `meetings.ts` with a **30 minute** timeout.

## Minutes generation (Layer 2)

| Item | Detail |
|------|--------|
| **Module** | `projects/shinrai/BE/src/lib/meetingMinutes.ts` |
| **Prompt** | `MEETING_MINUTES_SIG` in `projects/shinrai/BE/src/lib/prompts.ts` |
| **Model** | Gemma 4 26B via `llmComplete({ fast: false })` |
| **Output sections** | Summary · Decisions · Action Items (table) · Open Questions · Notes |
| **Limits** | ~600 words. A transcript up to 20,000 chars is minuted in ONE call. Longer, it is read in parts of ≤16,000 chars (cut between speaker turns), each part is noted (`MEETING_MINUTES_NOTES_SIG`: decisions, action items, facts, topics), the notes are merged in rounds if they do not fit one call, and the minutes are written from ALL of it (limit raised to ~900 words; early action items count as much as late ones). It used to be CUT at 20,000 chars, which dropped the END of any meeting past ~22 min of English speech. A part the model cannot read makes the review draft (`[TBD]`, names the part) — never a quiet gap. Time grows with length (~55 s for 54,000 chars on the box): a very long meeting behind a proxy with a ~100 s response limit (Cloudflare) can be cut off — on-prem LAN access has no such limit |
| **Locale** | Follows **UI locale** (`ja`/`en`), not spoken language |
| **Fail-soft** | If genius fails → fallback markdown draft still returned (HTTP 200) |

## Moat commit (Layer 3)

| Step | What happens |
|------|----------------|
| **Mint tool** | `meeting_minutes_writeback` — `projects/shinrai/agents/shinrai/tools/meeting_minutes_writeback.py` |
| **Required args** | `meeting_id`, `minutes_md`; optional `action_items` |
| **Draft TTL** | 15 minutes |
| **FE trigger** | After Generate succeeds, `MeetingAudio` auto-sends `postTurn` with exact markdown |
| **Approve** | Operator uses `ApprovalCard` → `POST /agent/approve { draft_id }` |
| **Executor** | `executeMeetingMinutesWriteback` in `recordExecutors.ts` → `kind: minutes` file row |

**Invariant:** Minutes are never committed without human approval. The frozen moat union includes exactly `meeting_minutes_writeback` (10/10 action kinds).

## Data storage

### SQLite `files` table (per tenant × product)

| `kind` | `folder` | When created | Key `meta` fields |
|--------|----------|--------------|-------------------|
| `recording` | `/recordings` | On upload | `meeting_id`, `status` (transcribing/done/failed), `blob_ext`, `duration_s` |
| `transcript` | `/transcripts` | After ASR success | `meeting_id`, `language`, `model`, `diarization`, `speakers`, `segments[]` (max 800) |
| `minutes` | `/minutes` | After approve | `meeting_id`, `minutes_md`, optional `action_items` |

### Blob store

Original audio: `{dataDir}/blobs/{tenant}/{product}/{file_id}{ext}`  
Playback cache: `{file_id}.mp3` for non-browser-native formats (ffmpeg).

### GBrain

After transcription, transcript text is chunked and indexed for Corporate Brain search (`warnTag: "meetings"`). ASR never writes GBrain directly — Core-BE owns indexing.

## Calendar integration

Meetings are **bound to calendar events**, not created as standalone entities:

1. `GET /agent/calendar/events` loads Google Calendar events (requires OAuth connect in Settings).
2. `meeting_id` passed to upload/minutes = `event_id` from calendar.
3. If calendar is disconnected or empty, FE uses synthetic id **`adhoc-workspace`** so operators can still record and approve minutes.
4. Calendar sync runs on-demand with a **90s cooldown** (`calendar.ts`).

There is no separate "Create meeting" API — scheduling lives in Google Calendar / Corporate calendar page.

## Locale & language

| Surface | Rule |
|---------|------|
| UI chrome | Follows app locale (`ja` / `en`) |
| Minutes output | Generated in UI locale (Japanese 敬語 vs English) |
| ASR | Optional `lang=ja|en` on upload; omitted = auto-detect |
| Moat tool | Bilingual descriptions in agent schema |

## Infrastructure required

Two Docker compose stacks on **`shinrai-net`**:

| Stack | Service | Port | Env |
|-------|---------|------|-----|
| Product | `core-be` | 3001 | `SHINRAI_ASR_URL=http://asr:8211` |
| ASR | `shinrai-asr` | 8211 | Models under `/mnt/d/models/asr` |
| LLM stack | `llm-genius` | 8003 | `SHINRAI_BE_GENIUS_URL` |
| Hermes | corporate runtime | 8801 | `SHINRAI_AGENT_RUNTIME_URL` |

If ASR container is down, uploads succeed but recordings end in `status: failed`.

**Operator smoke:** `curl http://127.0.0.1:8211/health` → `diarization: ready` (or `unavailable` for single-speaker degrade).

## Polling & UX timing

| What | Interval |
|------|----------|
| Files + approvals refresh | 8s |
| Calendar reload | 60s |
| While transcribing | 2.5s |

Workflow pipeline in `MeetingsView` shows six steps: **Record → Transcript → Summarize → Review → Pending approval → Publish**.

## Audio formats

**Upload allowlist:** m4a, mp3, wav, webm, ogg, opus, aac, flac, **qta** (iPhone voice memos), mov, mp4, mkv, etc.

| Stage | QTA handling |
|-------|----------------|
| ASR | ffmpeg extracts audio → 16 kHz mono WAV before Whisper |
| Playback | BE ffmpeg transcodes to cached MP3 for `<audio>` |

**Size limits:** BE 250 MiB · FE client 240 MiB · ASR max duration 3 hours.

Large uploads bypass the Next.js proxy via `agentApiBase()` direct to API origin.

## Known limitations

1. **Corporate-only UI** — no Education/Factory meetings page (mint tool allows corporate/education at agent layer only).
2. **Generate auto-triggers mint** — no separate "Commit" button; every Generate fires the agent commit turn.
3. **One primary recording/transcript per meeting** — UI uses `recordings[0]` / `transcripts[0]`.
4. **No `committed_at` in meta** — minutes file uses `created_at`. Meetings KPI grid was removed.
5. **Speaker names** — persist via `PATCH /agent/meetings/:id/speakers` onto TranscriptIR (`speaker_overrides`). Cleared on new ASR ([ADR-0015](../adr/0015-meetings-speaker-override-invalidation.md)). Details: [SHINRAI Meet](../meetings/SHINRAI-MEET.md).
6. **No full e2e CI smoke** — requires live ASR + genius on workstation.
7. **Layer 3 genius audio-in** — queued, not implemented.

## Key source files (quick index)

```
Frontend
  projects/shinrai/frontend/src/app/(shell)/[product]/meetings/page.tsx
  projects/shinrai/frontend/src/components/meetings/MeetingsView.tsx
  projects/shinrai/frontend/src/components/meetings/MeetingAudio.tsx
  projects/shinrai/frontend/src/lib/coreClient.ts

Backend
  projects/shinrai/BE/src/routes/meetings.ts
  projects/shinrai/BE/src/lib/meetingMinutes.ts
  projects/shinrai/BE/src/lib/recordExecutors.ts
  projects/shinrai/BE/src/lib/audioPlayback.ts
  projects/shinrai/BE/src/routes/calendar.ts

ASR
  projects/shinrai/asr/shinrai_asr/server.py
  projects/shinrai/asr/docker-compose.yml

Agents / Moat
  projects/shinrai/agents/shinrai/tools/meeting_minutes_writeback.py
  projects/shinrai/agents/shinrai/tools/_mint.py
  projects/shinrai/BE/src/lib/wireRecordExecutors.ts
```

## Related docs

- **[SHINRAI Meet](../meetings/SHINRAI-MEET.md)** — GMeet companion / in-person product truth
- **[Meetings — full reference](meetings.md)** — API tables, limits, audit, troubleshooting
- **[ASR sidecar](../services/asr.md)** — operations and models
- **[Backend API — meetings routes](../api/backend.md)** — HTTP contract
- **[Frontend architecture — meetings cockpit](../architecture/frontend.md)** — UI map
- **[Chat pipeline — dictation lane](chat.md)** — push-to-talk (sync, no persistence)
