# Meeting Intelligence — implementation handoff

> **Purpose:** everything a fresh session needs to continue at **Phase 6** with zero re-discovery.
> **Spec:** "SHINRAI Meeting Intelligence — Real-Time Captions, Transcription, Meeting Notes,
> Shared Files & RAG Integration" (phases 0–13).
> **Branch:** `feat/email-work-intelligence` · **Date:** 2026-08-16
> **Status:** Phases 0–5 complete and measured. Nothing committed yet.

---

## 1. Where we are

| Phase | Status |
|---|---|
| 0 — Repository audit | ✅ `docs/MEETING-CAPTIONS-AUDIT.md` |
| 1 — Audio transport | ✅ chunk route + session isolation + seq dup/gap |
| 2 — ASR (GPU, bounded concurrency, engine abstraction) | ✅ benchmarked on H200 |
| 3 — Live captions over SSE | ✅ measured 959 ms first caption |
| 4 — VAD | ✅ Silero via faster-whisper, `/vad` endpoint |
| 5 — Transcript persistence | ✅ `meeting_transcript_segments`, live-verified |
| 6 — Participants + meeting events | ⬜ **next** |
| 7 — Shared files | ⬜ |
| 8 — Meeting notes | ⬜ |
| 9 — RAG integration | ⬜ |
| 10 — Cross-meeting retrieval | ⬜ |
| 11 — Notes UI | ⬜ |
| 12 — Benchmarking | ◐ ASR legs done; end-to-end concurrency not done |
| 13 — Hardening | ⬜ |

**Gates green:** BE typecheck clean · 42 BE unit tests · 15 ASR sidecar tests.

---

## 2. Measured results (do not re-derive)

### ASR concurrency — 3 s speech window, H200, `large-v3-turbo`

| Concurrent meetings | Legacy (`_engine_lock`, CPU/int8) | Phase 2 (cuda/float16, bounded 4) |
|---|---|---|
| 1 | 3.15 s · **RTF 1.05×** | 0.09 s · RTF 0.03× |
| 2 | p95 7.02 s | 0.51 s |
| 3 | p95 **10.25 s** | **0.27 s** |
| 6 | — | p95 0.31 s |

The legacy path could not do realtime at all (RTF > 1 for ONE meeting). Latency was linear in
concurrency — the serialization signature. Phase 2 is flat 1→6.

### `/transcribe/window` (the live-caption endpoint)

| Meetings | 2 s window | 3 s window |
|---|---|---|
| 1 | 0.06 s | 0.06 s |
| 3 | 0.15 s | 0.16 s |
| 4 | p95 0.49 s | p95 0.52 s |
| 6 | p95 0.42 s | p95 0.43 s |

Knee of the curve is at **4 concurrent** (`max_concurrency=4`). VRAM: **3,280 MiB**, ONE resident
model shared by all callers (`models_resident` confirms; concurrency comes from CTranslate2
`num_workers`, not duplicated weights).

### End-to-end captions

**First caption 959 ms** after speech starts (upload → buffer → VAD → GPU ASR → SSE).
A 12.6 s passage produced 13 partials → 3 finals → 3 persisted rows, contiguous times,
verbatim-correct text.

### VAD

`speech_ratio 0.964`, 6 spans, `trailing_silence_s 0.334` on real speech.

---

## 3. Architecture decisions already made (do not relitigate)

1. **Upstream = HTTP POST chunks; downstream = existing SSE.** SHINRAI has **no WebSocket**
   anywhere; introducing one would be a second realtime system. Confirmed by audit.
2. **No orchestrator / pipeline framework.** Ordinary services only.
3. **Raw PCM on the wire** (16 kHz mono 16-bit, headerless). Forced by the cumulative-window
   requirement: container files do not concatenate, PCM frames do. One WAV header is added
   server-side in `pcmAudio.ts`.
4. **Cumulative window, not delta.** Each tick re-transcribes the whole open segment so caption
   text *grows*. Draining into disjoint windows produced replacing fragments — that was a real
   bug, found and fixed in Phase 4.
5. **VAD is an optimization, never a gate.** An unavailable or unrecognized VAD response must
   fall through to transcription. There is a regression test for this.
6. **Diarization stays sherpa-onnx** (MIT/Apache, non-gated, CPU) — *not* pyannote.audio, which
   is HF-gated and cannot deploy on-prem. The spec's "preferred pyannote" is superseded.
7. **V1 authorization = `(tenant, product)` only.** No per-meeting ACL. Must be documented, never
   asserted by tests.
8. **Spark is the long-term ASR home.** Its runner ABI already declares `ExecuteKind.TRANSCRIBE`
   and `Modality.AUDIO`, and it owns admission/VRAM/residency. The gateway has **no
   `/v1/transcribe` route yet**, so `auto` falls back to the sidecar today.

---

## 4. Files (all uncommitted)

### Created
```
projects/shinrai/BE/src/lib/meetingAudioSession.ts    session registry: ring buffer, seq, bounds
projects/shinrai/BE/src/lib/asrClient.ts              THE transcription boundary (§14)
projects/shinrai/BE/src/lib/meetingCaptions.ts        caption loop: partial/final, persistence
projects/shinrai/BE/src/lib/pcmAudio.ts               PCM wire format + WAV framing
projects/shinrai/BE/tests/unit/meeting_audio_session.test.mts   16 tests
projects/shinrai/BE/tests/unit/asr_client.test.mts              10 tests
projects/shinrai/BE/tests/unit/meeting_captions.test.mts         7 tests
projects/shinrai/BE/tests/unit/meeting_transcript_store.test.mts 9 tests
projects/shinrai/asr/tests/test_concurrency.py                   9 tests
docs/MEETING-CAPTIONS-AUDIT.md                        Phase 0 audit
```

### Modified
```
projects/shinrai/asr/shinrai_asr/server.py    _engine_lock → BoundedSemaphore; /vad; /transcribe/window
projects/shinrai/events/protocol.ts           caption_partial / caption_final / caption_status
projects/shinrai/BE/src/db/shinraiDb.ts       meeting_transcript_segments table + 4 accessors
projects/shinrai/BE/src/types/shinraiDb.d.ts  TranscriptSegmentRow / TranscriptSegmentInsert
projects/shinrai/BE/src/routes/meetings.ts    5 new routes (below)
```

⚠ `app.ts` also carries an **unrelated** uncommitted CORS fix (`x-idempotency-key`) from earlier
Factory work, plus the user's own `actionsRouter` changes. Do not conflate when committing.

### API surface added
```
POST   /agent/meetings/:id/audio/chunk?session=&seq=   raw PCM → 202 + accounting
GET    /agent/meetings/:id/audio/session?session=      seq/gap state (reconnect aid)
DELETE /agent/meetings/:id/audio/session?session=      close, idempotent
GET    /agent/meetings/:id/captions?session=&lang=     SSE partial/final captions
GET    /agent/meetings/:id/transcript                  canonical final segments
```

### Env knobs introduced
```
SHINRAI_MEETING_CHUNK_MAX_BYTES / _SESSION_BUFFER_BYTES / _SESSION_IDLE_MS
SHINRAI_MEETING_MAX_SESSIONS / _SEQ_WINDOW
SHINRAI_ASR_ENGINE=auto|spark|sidecar · SHINRAI_ASR_WINDOW_TIMEOUT_MS
SHINRAI_ASR_MAX_CONCURRENCY / _NUM_WORKERS / _ADMIT_TIMEOUT_S / _WINDOW_BEAM
SHINRAI_VAD_THRESHOLD / _MIN_SPEECH_MS / _MIN_SILENCE_MS / _MAX_SPEECH_S
SHINRAI_CAPTION_TICK_MS / _SEGMENT_IDLE_MS / _SEGMENT_MAX_MS / _VAD_SILENCE_S
SHINRAI_AUDIO_SAMPLE_RATE
```

---

## 5. Running environment

### GPU ASR sidecar on the H200 (`hcd-dept-h200`, 192.168.2.69)

Runs in `~/asr-phase2/` on **port 8311** — their own `:8211` sidecar and their `shinrai_new`
checkout are untouched.

```bash
# launch (script already on the box)
ssh anshgupta456ansh@192.168.2.69 \
  "(setsid nohup /tmp/launch_asr.sh > \$HOME/asr-phase2.log 2>&1 < /dev/null & disown)"
```

`/tmp/launch_asr.sh` runs, under `gpurun`:
```
LD_LIBRARY_PATH=$HOME/cudalibs          # REQUIRED — else libcublas.so.12 not found
PYTHONPATH=$HOME/asr-phase2
SHINRAI_ASR_MODELS=$HOME/ansh/models/asr
SHINRAI_ASR_DEVICE=cuda  SHINRAI_ASR_COMPUTE=float16
SHINRAI_ASR_MAX_CONCURRENCY=4  SHINRAI_ASR_NUM_WORKERS=4
uvicorn shinrai_asr.server:app --host 127.0.0.1 --port 8311
```

To deploy code changes: `cat shinrai_asr/server.py | ssh … "cat > /tmp/server_phase2.py"`, then
`cp /tmp/server_phase2.py ~/asr-phase2/shinrai_asr/server.py`, kill and relaunch.

**Models are already staged** at `~/ansh/models/asr/{faster-whisper-large-v3-turbo-ct2,
kotoba-whisper-v2.0-faster}`. No download needed.

### Tunnels
```bash
ssh -f -N -L 8311:127.0.0.1:8311 anshgupta456ansh@192.168.2.69   # ASR
ssh -L 11434:localhost:11434 anshgupta456ansh@192.168.2.69        # ollama (LLM, for notes)
```

### Local core-be
```powershell
$env:SHINRAI_ASR_URL='http://127.0.0.1:8311'
$env:SHINRAI_ASR_ENGINE='sidecar'
$env:SHINRAI_CAPTION_TICK_MS='700'
npx tsx src/server.ts    # NOT watch — restart to pick up changes
```
Logs: `C:\Users\akaks\.shinrai\logs\core-be.log` (UTF-16 — decode before grepping).

### Test harnesses (scratchpad)
```
asr_bench.py       /transcribe concurrency benchmark
window_bench.py    /transcribe/window benchmark
e2e_caption.mjs    full path: PCM chunks → SSE captions → persisted transcript
speech16k.wav      16 kHz mono test speech (generated via Windows SAPI, no download)
```

---

## 6. Known issues carried forward

| # | Issue | Where it belongs |
|---|---|---|
| 1 | **Words lost at segment boundaries** — cumulative buffer resets on finalize, so speech spanning the cut drops ("We need to" lost). Fix: carry ~0.5 s of PCM past the boundary. | Phase 13 |
| 2 | **Duplicate identical partials** — re-transcribing a growing buffer re-emits unchanged text and costs more each tick. Fix: skip emit when text unchanged; bound window to last VAD span. | Phase 13 |
| 3 | `SHINRAI_CAPTION_VAD_SILENCE_S=0.7` untuned against real conference audio (test sample had only 0.33 s trailing silence). | Phase 12/13 |
| 4 | **Spark `/v1/transcribe` route does not exist.** `asrClient` Spark branch is written but unusable. | Phase 2 remainder |
| 5 | **No FE work at all.** `MeetingAudio.tsx` still uploads at `onstop`; no captions UI. | Phase 11 |
| 6 | **Raw audio still persisted** on every `/audio` upload via `putBlob` — §52 wants retention OFF by default. Behaviour change to an existing path. | Phase 13 |
| 7 | GBrain index caps (400 chunks / 800 segments) will truncate a long meeting. | Phase 9 |
| 8 | End-to-end concurrency (N simultaneous meetings through the full path) never measured — only the ASR leg. | Phase 12 |

---

## 7. Next: Phase 6 — participants and meeting events

**Goal:** meeting notes must state who was *actually present*, not who was mentioned (§21, §26, §50).

**Audit first — do not assume:** there is currently **no meetings table and no participants
table**. Meetings exist only as `files` rows (`kind:'recording'` / `'transcript'`) with JSON meta.
So "existing meeting/session infrastructure" for participants is thinner than the spec assumes.
Establish what exists before designing:
```
grep -rn "participant" projects/shinrai/BE/src projects/shinrai/frontend/src
```

**Likely shape** (confirm against the repo first):
- `meeting_participants` table on the ns-locked Handle: `meeting_id, participant_id, user_id,
  joined_at, left_at`
- events recorded only where **observably true** (§22) — a caption session opening/closing is a
  real join/leave signal; anything else must not be fabricated
- speaker→participant mapping stays `NULL` unless reliable; the transcript schema already has
  `participant_id` and `COALESCE` semantics ready for it

**Then Phase 7** (shared files → existing file/document system, preserving meeting+timestamp
relationship) and **Phase 8** (structured notes via the existing LLM plane — ollama `gemma3:12b`
or the 26B on the H200; JSON-validated before persistence; grounded, no invented owners/deadlines).

---

## 8. Working agreements observed so far

- Small, verifiable increments; each phase ends with tests + a live measurement.
- Never claim a latency target without measuring it.
- Unknown stays unknown (speaker, participant, deadline, owner) — no fabrication.
- Reuse before create; every new component justified against an existing one in the audit.
- Report honestly when something is broken or unmeasured, including my own mistakes.
