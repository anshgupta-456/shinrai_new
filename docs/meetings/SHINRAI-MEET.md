---
title: SHINRAI Meet — in-person / GMeet companion
tags:
  - meetings
  - google-meet
  - corporate
  - asr
  - moat
status: live
date: 2026-08-21
last_updated: 2026-08-21
---

# SHINRAI Meet — in-person / GMeet companion

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **SKU:** Corporate only — `/corporate/meetings`  
> **Last verified against source:** 2026-08-21  
> **This page is product truth** (what the code does today). It is not a video-SFU design, and it does not treat roadmap rooms as shipped.

!!! info "Start here for operators and users"
    How SHINRAI sits **beside** a Google Meet call (or a room of people) to record the **local microphone**, caption, transcribe, let you name speakers, generate minutes, and HMAC-approve them.
    Engineering internals: [Meetings workflow](../pipelines/meetings-workflow.md) · [Pipeline reference](../pipelines/meetings.md) · [Architecture spec](../architecture/meetings/index.md). Speaker-map invalidation: [ADR-0015](../adr/0015-meetings-speaker-override-invalidation.md).

---

## 1. What SHINRAI Meet is (and is not)

**SHINRAI does not host Google Meet video.** Google hosts the call. SHINRAI is a **companion + recording workspace** on this machine.

| SHINRAI does | SHINRAI does not |
|--------------|------------------|
| Open an allowlisted `meet.google.com` / `stream.meet.google.com` URL in a **new browser tab** | Embed Google’s SFU in an iframe |
| Create a Meet conference on a Calendar event via Google Calendar (`hangoutsMeet` + `conferenceDataVersion=1`) | Run a Meet bot that joins the call as a participant |
| Record **this client’s microphone** (browser `getUserMedia` / file upload) | Tap Meet mixed audio, captions, or Drive recordings |
| Live-caption **this client’s mic**, labeled as the **signed-in principal** | Guess other people’s names from the Meet roster |
| CPU ASR + diarization → ephemeral `S1` / `S2` → operator names → genius minutes → hanko approve | Invent attendees or auto-apply calendar names onto speakers |

**“In-person” in this product** means: humans are in a room **or** on Google Meet, while SHINRAI on **this** machine records the local mic, captions, transcribes, lets the operator name `S1`/`S2`, generates minutes, and moat-commits. It is not a hosted video room.

Product copy (EN / JA) that states the companion model:

| Key | EN | JA |
|-----|----|----|
| `joinGoogleMeet` | Join Google Meet | Google Meet に参加 |
| `addGoogleMeet` | Add Google Meet | Google Meet を追加 |
| `googleMeetHint` | Opens Meet in a new tab. Record, caption, and minutes stay in SHINRAI. | Meet は新しいタブで開きます。録音・字幕・議事録は SHINRAI に残ります。 |

The Join button uses `joinGoogleMeet`. `googleMeetHint` is the i18n string for that companion model (`frontend/src/lib/i18n.ts`).

---

## 2. Two modes the product talks about

### 2.1 GMeet companion — **SHIPPED**

1. Calendar (or Meetings) shows an event that already has a Meet URL, **or** you create an event with **Add Google Meet** (`addGoogleMeet`) checked.
2. **Join Google Meet** opens `https://meet.google.com/…` (or `https://stream.meet.google.com/…`) in a **new tab**. Google runs the video.
3. Keep `/corporate/meetings` open beside it. Record / live captions / named speaker map / minutes / HMAC approve stay in SHINRAI.

### 2.2 On-prem native SHINRAI video room — **NOT BUILT**

A WebRTC room where each login owns a mic is **not in this codebase** (no `RTCPeerConnection`, no SHINRAI SFU). Do not document it as live. Do not demo it.

---

## 3. Prerequisites

| Need | Why |
|------|-----|
| **Corporate** product | Meetings is corp-only (`useProductSegmentGuard("corporate")`, `CORP_ONLY_SEGMENTS`). Education / Factory have no Meetings cockpit. |
| Signed-in operator | All `/agent/meetings/*` routes require the session JWT + `X-Shinrai-Product: corporate`. |
| **Google connected** (same Calendar OAuth) | Meet links and “Add Google Meet” use Calendar’s `calendar.events` scope. There is **no extra Meet OAuth**. Scopes: `gmail.modify`, `calendar.events`, `openid`, `email` (`BE/src/lib/google/config.ts`). |
| Local stack (this machine) | UI **core-fe `:3137`**, API **core-be `:3001`**. Login: `http://127.0.0.1:3137/login` then `/corporate/meetings`. Live: `https://shinrai.shristyverse.com/corporate/meetings`. |
| ASR sidecar `:8211` | Post-recording transcription + diarization. Live captions also call ASR on this client’s mic chunks. |
| Genius + Corporate hermes runtime | Minutes preview (Gemma 4) and `meeting_minutes_writeback` mint. |

**You can still record without Google.** If Calendar is disconnected or the ±14-day window is empty, Meetings opens **Quick meeting workspace** / **クイック会議ワークスペース** (`adhoc-workspace`). Record, caption, transcribe, name speakers, and approve minutes without a calendar event or Meet URL.

Connect Google from Settings / Email / Calendar (same Connect Google Workspace flow). App OAuth client lives in workstation `product.env` — never in git.

---

## 4. End-to-end (operator view)

```mermaid
sequenceDiagram
    autonumber
    actor Op as Operator
    participant FE as Meetings / Calendar
    participant GMeet as Google Meet tab
    participant BE as core-be :3001
    participant ASR as shinrai-asr :8211
    participant Genius as Gemma 26B
    participant Moat as HMAC approve

    Op->>FE: Open /corporate/meetings
    FE->>BE: GET /agent/calendar/events
    alt Event has allowlisted meet_url
        Op->>FE: Join Google Meet
        FE->>GMeet: window.open https://meet.google.com/… (new tab)
        Note over GMeet: Google hosts video. SHINRAI never iframes it.
    else No calendar event
        FE->>FE: adhoc-workspace
    end
    Op->>FE: Record local mic (or upload)
    FE->>BE: POST /agent/meetings/:id/audio
    BE->>ASR: POST /transcribe diarize=1
    ASR-->>BE: segments speaker=S1/S2
    BE->>BE: TranscriptIR blob, speaker_overrides all null
    Op->>FE: Name S1/S2 (suggestions only)
    FE->>BE: PATCH /speakers { overrides: { S1: "Tanaka" } }
    Op->>FE: Generate minutes
    FE->>BE: POST /minutes/generate (named segments)
    BE->>Genius: MEETING_MINUTES_SIG
    Genius-->>FE: minutes_md preview
    FE->>Moat: meeting_minutes_writeback mint
    Op->>Moat: Hanko POST /agent/approve
```

---

## 5. Join an existing Meet from Meetings or Calendar

Meet URLs are **read from Google Calendar**, never scraped from Meet itself (`meet.ts` header). Sync stores `meet_url` on the calendar row; the API only exposes it if it passes the allowlist.

**Meetings** (`MeetingsView`): if the selected event has `meet_url`, the primary **Join Google Meet** / **Google Meet に参加** button calls `window.open(url, "_blank", "noopener,noreferrer")` after `isGoogleMeetUrl`.

**Calendar** (`calendar/page.tsx`): the selected-event card does the same when `connected` and `meet_url` is allowlisted.

If there is no Meet URL, the Join button is simply not shown. SHINRAI does not invent a conference for an existing event from the Join control — creating a room is a **create-event** path (next section).

---

## 6. Create an event with Add Google Meet

### 6.1 Calendar UI (default ON)

`EventModal` checkbox **Add Google Meet** / **Google Meet を追加** starts **checked** (`useState(true)`). Submit does **not** write Calendar directly. It asks the calendar Assistant to mint `calendar_create_event` with either:

- “Attach a Google Meet video conference (set `attach_meet` true).”
- “Do not attach Google Meet (set `attach_meet` false).”

The operator still **hanko-approves** the draft. After approve, `executeCalendarCreate` calls Google Calendar `POST …/events?conferenceDataVersion=1` with `conferenceSolutionKey.type = "hangoutsMeet"` when Meet is wanted.

### 6.2 What “default ON” means in code

`wantsMeetConference(attach_meet)` (`meet.ts`):

- omitted / empty / `true` / `1` / `yes` / `on` → **attach Meet**
- `false` / `0` / `no` / `off` → **no Meet**
- any other string → **attach Meet** (fail-open toward creating a room)

So a mint that **omits** `attach_meet` still gets a Meet room.

### 6.3 Agent / email suggestion exception

The calendar tool documents: set `attach_meet` true (default) for a Meet room, false for in-person-only (`calendar_create_event.py`).

**Email → calendar suggestion** is stricter: the automated prompt tells the agent to **set `attach_meet` false unless the email is explicitly a video/online meeting** (`google/extraction.ts`). That is the one path that should *not* sprinkle Meet rooms onto every parsed invite.

---

## 7. In-person recording beside the call (or without Meet)

### 7.1 Bind a workspace

`meeting_id` is the Google Calendar `event_id`, or the synthetic id **`adhoc-workspace`**.

Ad-hoc title: **Quick meeting workspace** / **クイック会議ワークスペース**. Hint: record or upload even when the ±2-week calendar window is empty. When real events arrive, the UI upgrades selection from ad-hoc to today / upcoming / past.

The Meetings cockpit **does not show a KPI grid** (`MeetingsKpiGrid` is gone). Layout is hero, filters, timeline, workflow bars, workspace, live captions, recordings/transcript/minutes.

### 7.2 Capture

From the workspace:

1. **Record** — browser `MediaRecorder` on `getUserMedia({ audio: true })` (this machine’s mic). Typical MIME: webm/opus, else m4a/ogg.
2. **Upload** — file allowlist (m4a, mp3, wav, webm, **qta**, mov, …). Client cap 240 MiB; BE 250 MiB.

Upload: `POST /agent/meetings/:meeting_id/audio?filename=&lang=` as **raw bytes**, direct to the API origin (`agentApiBase()`), not through the Next rewrite (long recordings). Response **202** with a `kind: recording` row `status: transcribing`. ASR runs in the background.

### 7.3 What the mic actually hears

SHINRAI records **this browser’s microphone**, not Google’s mix.

- In a conference room, that is the table / laptop mic.
- Beside GMeet, remote voices are **not** a first-class audio source. They appear only if they leak into the mic (speakers in the room). Headphones → you will mostly transcribe **yourself**.
- There is no tab-capture of the Meet tab in this path.

That is why mixed GMeet audio is an **honest limitation**, not a bug in Join.

---

## 8. Two name systems (do not mix them up)

Live captions and the post-ASR transcript are **different pipelines** with **different speaker rules**.

### 8.1 Live captions — this client’s mic = signed-in principal

UI: **Start captions** / **字幕を開始** (`LiveCaptions.tsx`).

- Browser streams PCM chunks to `POST /agent/meetings/:id/audio/chunk`.
- Captions return on SSE `GET /agent/meetings/:id/captions` (no second WebSocket).
- `captionSourceSpeaker(principal)` loads the signed-in user’s `display_name` or email local-part (`humanizeSpeakerName`). That string is `sourceSpeaker` for the caption loop.
- The loop **prefers `sourceSpeaker` over any ASR speaker id**. It never invents a second person on this mic.
- UI: **`{name} is saying`** / **`{name} が話しています`**. If the name is missing, the generic **Speaker** / **話者** prefix.

Final captions persist as SQLite transcript segments for **this** live session (`speaker_id` = principal label). They are **not** the `S1`/`S2` TranscriptIR from a full recording upload.

Degraded ASR: captions show a warning; **the meeting and the archive recording continue**.

### 8.2 Post-ASR transcript — ephemeral `S1` / `S2`

After `POST …/audio` succeeds:

1. CPU ASR (`kotoba-whisper` JA / `faster-whisper` EN-auto) + **sherpa-onnx** diarization.
2. Speakers are **`S1`, `S2`, …** (cluster ids). They are not people.
3. Core-BE writes `kind: transcript` plus a **TranscriptIR** blob (`shinrai.transcript_ir/v1`). `speaker_overrides` starts as `{ S1: { display_name: null }, … }`.
4. Meta keeps a short preview of segments; full segments live in the blob.

A **new** ASR/transcript file **clears names** (new IR, all `display_name: null`). That is [ADR-0015](../adr/0015-meetings-speaker-override-invalidation.md): after diarize rerun, `S1` may be a different person, so old names must not stick.

---

## 9. How to name `S1` / `S2`

On the transcript panel (`SyncedTranscriptPanel`):

1. Each diarization id has a chip: mono `S1` plus an editable display name (**Name the speakers** / **話者に名前をつける**).
2. Hint: **S1/S2 are labels from this recording. Names you set are saved and used in minutes.** / **S1 / S2 はこの録音のラベルです。付けた名前は保存され、議事録に使われます。**
3. Typing commits **`PATCH /agent/meetings/:meeting_id/speakers`** after **500 ms** debounce.
4. Body: `{ "overrides": { "S1": "Tanaka" } }` (string values, not nested objects).

**Suggestions:** calendar **attendee emails** are turned into a `<datalist>` (local-part if `user@domain`). Max 24. They are **suggestions only** — never auto-applied.

**Server rules** (`mergeSpeakerOverrides` in `meetingSpeaker.ts`):

| Rule | Effect |
|------|--------|
| Unknown keys | Dropped (cannot invent `S99`) |
| Blank / whitespace | Stored as `display_name: null` |
| Name equal to the id (`S1` → `S1`) | Treated as identity → `null` |
| Length | Cap **80** characters; control chars stripped |
| ASR labels | `applySpeakerOverridesToIR` **does not rewrite** `segments[].speaker`. `S1` stays `S1` on the verbatim IR. |

The UI still **shows** the operator name on lines. Minutes generation copies names onto a **display** segment list (`namedSegmentsForMinutes` → `applySpeakerNames`). **Unmapped labels stay `S1`.** Genius is told not to invent people; `[TBD]` when unknown.

**Moat union is unchanged.** Minutes still mint `meeting_minutes_writeback` (one of the **10 frozen** `ApprovalActionKind` values). Speaker PATCH is not a new approval kind.

Legacy transcripts with only inline `meta.segments` (no blob) cannot store overrides: PATCH returns **409** `transcript_ir_required` (re-transcribe).

---

## 10. Generate minutes → approve (HMAC / hanko)

1. Need a **post-ASR transcript** row (not only live captions).
2. Optional template (`standard`, `standup`, `decision_log`, `one_on_one`) and operator notes (sessionStorage; sent as `notes=` on generate — prepended as meeting notes, distinct from speaker names).
3. **Generate** → `POST /agent/meetings/:id/minutes/generate?locale=&title=&template=&notes=`
4. BE formats `[Tanaka 0:45] …` (or `[S1 0:45]` if unnamed), caps ~20k chars, calls genius (`MEETING_MINUTES_SIG`). Minutes language follows **UI locale** (`ja` 敬語 / `en`), not automatically the spoken language.
5. Preview is **not** committed. FE upserts chat `minutes-{meetingId}` and `postTurn`s: commit **this exact markdown** via `meeting_minutes_writeback`.
6. Pending card in Meetings / Approvals. Operator seals → `POST /agent/approve { draft_id }`. Token never goes to the browser.
7. Executor writes `kind: minutes`. Nothing emails itself.

If genius fails, a fallback markdown draft can still return (confirm in UI before approving). Empty transcript → generate **404**.

---

## 11. Allowlisted Meet URLs only

BE (`meet.ts`) and FE (`coreClient.isGoogleMeetUrl`) share the same rule:

- Protocol **https** only
- No URL username/password
- Host **exactly** `meet.google.com` or `stream.meet.google.com`

`extractGoogleMeetUrl` tries, in order: `hangoutLink` → conference `entryPoints` type `video` → `location` if it is a Meet URL → first Meet URL in `description`. Anything else (Zoom, `http://`, random HTTPS) is stored/shown as **empty** `meet_url`. Join will not open it.

Creating a room always uses Google’s `hangoutsMeet` conference create request, not a hand-typed URL.

---

## 12. Honest limitations (not live)

| Topic | Today |
|-------|--------|
| Native SHINRAI video room | **Not built** |
| Meet bot / headless joiner | **Not built** (historical P9 stretch only) |
| iframe of Google Meet | **Not built** |
| Import Meet recordings from Drive | **Not built** |
| Capture of GMeet’s mixed remote audio | **Not built** — local mic only |
| Auto-name speakers from calendar attendees | **Not built** — datalist suggestions only |
| Live-caption names for *other* people on this mic | **Not built** — this client = signed-in principal |
| Genius audio-in as verbatim backbone | **Not shipped** — CPU ASR remains Layer 1 |
| KPI grid on Meetings | **Removed** from `MeetingsView` |
| Extra OAuth for Meet | **None** — Calendar `calendar.events` only |
| Education / Factory Meetings UI | **None** |

`POST /agent/meetings/:id/notes/build` can derive structured notes from **live-caption** SQLite segments. The Meetings UI does **not** call it today; the operator minutes path is **Generate minutes** on the ASR transcript.

---

## 13. Operator API summary

All routes: `Authorization: Bearer <session>` + `X-Shinrai-Product: corporate`. Reads: `Cache-Control: no-store`. Mounted under `/agent`.

### Recording → ASR TranscriptIR

```http
POST /agent/meetings/:meeting_id/audio?filename=recording.webm&lang=ja
Content-Type: audio/webm

<raw bytes>
```

**202** `{ "recording": FileRow }` with `meta.status: transcribing`. Background job writes `kind: transcript` + TranscriptIR blob (`speaker_overrides` all `null`). **415** unsupported format. **400** empty body.

### Name speakers

```http
PATCH /agent/meetings/:meeting_id/speakers
Content-Type: application/json

{ "overrides": { "S1": "Tanaka", "S2": "Sato" } }
```

**200** `{ meeting_id, speaker_overrides, transcript_content_hash }`. **404** no transcript. **409** `transcript_ir_required`. Does not rewrite `segments[].speaker`. New ASR file wipes the map.

### Minutes preview (uses named segments)

```http
POST /agent/meetings/:meeting_id/minutes/generate?locale=ja&title=Weekly&template=standard
```

**200** `{ minutes_md, meeting_id }`. Unmapped speakers remain `S1` in the prompt. Then mint + `POST /agent/approve`.

### GET transcript

`GET /agent/meetings/:meeting_id/transcript` returns the meeting's transcript in the TranscriptIR shape, whichever
way it was made; `source` says which:

1. **`source: "recording"`**: the uploaded recording's TranscriptIR (the blob, or legacy inline meta). When a
   meeting has both, this one wins.
2. **`source: "live_captions"`**: otherwise, the live-caption finals (`listTranscriptSegments`) mapped to
   `{start, end, speaker, text, segment_id}`. These speakers are the **principal label**, not `S1`/`S2`. An
   unattributed segment is `UNKNOWN` and names no speaker.
3. **404** `not_found` when there is neither.

Until 2026-10-06 two handlers shared this path and the live-caption one, registered first, always answered: a
recording's transcript was unreachable here, and a meeting with nothing came back 200 with no segments.
`BE/tests/meeting-transcript-route.smoke.mjs` covers all three cases, and `BE/tests/route-uniqueness.smoke.mjs` now
fails if any method + path is registered twice.

The Meetings UI does **not** call GET transcript for the ASR panel. It lists files (`GET /agent/files`) and reads transcript **meta** (preview segments + `speaker_overrides`). `PATCH /speakers` and `POST /minutes/generate` load the TranscriptIR **blob** from that files row themselves.

### Live captions (this client’s mic)

| Method | Path | Role |
|--------|------|------|
| `POST` | `/agent/meetings/:id/audio/chunk?session=&seq=` | PCM/WAV chunk |
| `GET` | `/agent/meetings/:id/captions?session=&lang=` | SSE `caption_partial` / `caption_final` |
| `GET` / `DELETE` | `/agent/meetings/:id/audio/session` | Session stats / close |

### Supporting

| Method | Path | Role |
|--------|------|------|
| `GET` | `/agent/calendar/events?from=&to=` | Events + allowlisted `meet_url` |
| `GET` | `/agent/files` · `/agent/files/:id/audio` | Recordings, transcripts, playback |
| `GET` | `/agent/approvals?status=pending` | Minutes drafts |
| `POST` | `/agent/approve` | Hanko land |

---

## 14. Related docs

- [Meetings workflow](../pipelines/meetings-workflow.md) — ASR → minutes → moat (pipeline operator guide)
- [Meetings full reference](../pipelines/meetings.md) — limits, ASR internals, troubleshooting
- [Meetings architecture](../architecture/meetings/index.md) — normative engineering spec (orchestrator target)
- [ADR-0015 speaker override invalidation](../adr/0015-meetings-speaker-override-invalidation.md)
- [ADR-0004 HMAC approve-then-send](../adr/0004-hmac-approve-then-send.md)
- [ASR sidecar](../services/asr.md)
- [Manual startup](../RUNBOOK-STARTUP.md) — `:3137` / `:3001`

---

## 15. Source registry (verified 2026-08-21)

| Area | Path |
|------|------|
| Meet allowlist + create request | `projects/shinrai/BE/src/lib/google/meet.ts` |
| Calendar list/create + `conferenceDataVersion` | `projects/shinrai/BE/src/lib/google/calendar.ts` |
| `meet_url` on API summaries | `projects/shinrai/BE/src/lib/calendarEventApi.ts` |
| Persist `meet_url` on sync | `projects/shinrai/BE/src/lib/google/sync.ts` |
| Moat executor `attach_meet` | `projects/shinrai/BE/src/lib/googleExecutors.ts` |
| OAuth scopes (no Meet-only scope) | `projects/shinrai/BE/src/lib/google/config.ts` |
| Email suggestion: `attach_meet` false unless video | `projects/shinrai/BE/src/lib/google/extraction.ts` |
| Agent `attach_meet` | `projects/shinrai/agents/shinrai/tools/calendar_create_event.py` |
| Captions `sourceSpeaker` | `projects/shinrai/BE/src/lib/meetingCaptions.ts` |
| `captionSourceSpeaker` | `projects/shinrai/BE/src/routes/meetings.ts` |
| TranscriptIR + overrides | `projects/shinrai/BE/src/lib/meetingTranscript.ts` |
| Merge / minutes names | `projects/shinrai/BE/src/lib/meetingSpeaker.ts` |
| Join Meet + ad-hoc + no KPI | `projects/shinrai/frontend/src/components/meetings/MeetingsView.tsx` |
| Live captions UI | `projects/shinrai/frontend/src/components/meetings/LiveCaptions.tsx` |
| 500 ms PATCH + datalist | `projects/shinrai/frontend/src/components/meetings/SyncedTranscriptPanel.tsx` |
| Record / generate / patch | `projects/shinrai/frontend/src/components/meetings/MeetingAudio.tsx` |
| Calendar Join | `projects/shinrai/frontend/src/app/(shell)/[product]/calendar/page.tsx` |
| Add Google Meet checkbox | `projects/shinrai/frontend/src/components/calendar/EventModal.tsx` |
| i18n | `projects/shinrai/frontend/src/lib/i18n.ts` |
| Frozen union | `projects/shinrai/moat/hmac/agentApprovals.ts` |

---

*Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社 · SHINRAI Meet companion — source-verified 2026-08-21.*
