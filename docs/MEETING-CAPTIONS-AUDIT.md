# Real-time meeting captions — Phase 0 architecture audit

> **Status:** Phase 0 complete. No implementation code written.
> **Scope:** live captions + transcription + meeting context as a native SHINRAI capability.
> **Date:** 2026-08-13 · **Branch:** `feat/email-work-intelligence` (post-merge with `shinrai_new/main`)

---

## Headline

**Roughly 70% of this feature already exists in SHINRAI.** Batch meeting transcription,
diarization, ASR↔speaker overlap alignment, transcript persistence and — critically —
**transcript→GBrain context indexing** all ship today. The genuine gap is *realtime*:
the current flow records a whole meeting, uploads it once, transcribes in batch, then indexes.

The second major finding: **`projects/spark` — a centralized GPU model-serving plane with
scheduler, admission control and VRAM accounting — landed in the 41 upstream commits merged
today.** Its runner ABI already declares `ExecuteKind.TRANSCRIBE` and `Modality.AUDIO`.
This is the infrastructure §37 requires us to find before designing GPU ASR, and it removes
the `_engine_lock` problem structurally rather than by hand.

---

## CURRENT SHINRAI ARCHITECTURE

| Layer | Implementation |
|---|---|
| Backend | Express + TypeScript (ESM, `tsx`), routers mounted under `/agent` in `BE/src/app.ts` |
| Frontend | Next.js 15 / React 19 App Router, product-scoped `(shell)/[product]/…`, Tailwind 4 + Astryx design system, EN/JA i18n |
| Realtime | **SSE only** — no WebSocket, no WebRTC, no socket.io anywhere in the BE |
| Database | SQLite via `better-sqlite3`; **no ORM, no migration framework** |
| Model plane | llama.cpp servers (genius/fastlane/vision) + ASR sidecar + **Spark** (new) |
| Context | GBrain `:8210` / `:8212`, per-(tenant,product) SQLite |
| Deployment | Docker Compose, loopback-bound ports, `shinrai-net` |
| Observability | `console.log("[tag] …")`; Spark adds JSON logs + Prometheus metrics |

---

## MEETING ARCHITECTURE

Already implemented, end to end:

```
POST /agent/meetings/:id/audio        (raw bytes, whole recording)
  → blobStore.putBlob + files row kind:'recording', meta.status='transcribing'
  → 202
  → background transcribeJob()
       → ASR sidecar POST /transcribe (diarize=1)
       → files row kind:'transcript'
            meta{ language, model, diarization, speakers, duration_s, segments[≤800] }
       → gbrainClient.index()  ← transcripts ALREADY become context
```

- `POST /agent/meetings/:id/minutes/generate` → Gemma minutes → moat writeback
- Chunking for GBrain: `[S1 12:34] text` lines, ~900 chars, capped at 400 chunks
- FE: `MeetingsView.tsx` (926 L), `MeetingAudio.tsx` (642 L), **`SyncedTranscriptPanel.tsx`**
  (timestamped transcript panel with time sync — already exists), `RecordingPlayer.tsx`
- FE polls every 2.5 s on `meta.status`
- `MeetingAudio.tsx` already calls `rec.start(1000)` — MediaRecorder is **already timeslicing
  at 1 s**, but accumulates chunks and uploads once at `onstop`

**Gap:** no streaming, no partial/final captions, no live UI, no per-session state.

---

## REALTIME ARCHITECTURE

`BE/src/events/emitter.ts` — `SseEmitter`:

- monotone per-emitter `seq` + ISO `ts` stamped on every frame
- `assertShinraiEvent` fail-closed validation against the union in `events/protocol.ts` —
  a malformed frame **throws server-side and is never written to the client**
- `taps` — observers fire even after socket close (journaling survives disconnect)
- `ping()` heartbeat; idempotent `close()`

Durable-run journal: `runs` + `run_events(tenant_id, product, run_id, seq)` with replay via
`after_seq`. **This is the existing reconnect/sequence primitive** — the audio-chunk sequence
handling in §11 should mirror it rather than invent a parallel scheme.

**Confirmed: no WebSocket exists.** The spec's decision (POST chunks up, SSE down) is therefore
not a compromise — it is the only option that doesn't add a second transport.

---

## AUTHORIZATION MODEL

- `middleware/auth.ts`: `requireAuth`, `productOf(req,res)`, `tenantOf(res)`
- HS256 JWT (`SUPABASE_JWT_SECRET`); product from `x-shinrai-product` header
- **The boundary is `(tenant, product)`** — the Edu⟂Corp separation invariant
- `openNs(tenant, product)` returns a namespace-locked `Handle` whose every prepared statement
  binds `(tenant_id, product)` as the first parameters — "structural and unforgeable"
- GBrain enforces the same: `require_ns(tenant_id, product)` fail-closed on `/index` and `/search`

**There is no per-meeting ACL.** Within one `(tenant, product)` namespace every user sees every
meeting. Per §27/§28 this is V1's accepted boundary and must be documented, not silently changed.

---

## DATABASE MODEL

Schema is hand-rolled `CREATE TABLE IF NOT EXISTS` at boot in `BE/src/db/shinraiDb.ts`.

Existing tables: `chats`, `chat_turns`, `files`, `approvals`, `google_accounts`,
`github_accounts`, `chat_summaries`, `email_accounts`, `imap_accounts`, `inbox_threads`,
`inbox_messages`, `calendar_cals`, `calendar_events`, `email_ai_cache`, `actions`,
`action_events`, `users`, `user_tenants`, `agent_artifacts`, `runs`, `run_events`.

**No meetings table. No transcript_segments table.** Meetings exist only as `files` rows
(`kind:'recording'` / `kind:'transcript'`) with JSON in `meta`, segments capped at 800.

That representation is adequate for batch upload and inadequate for live streaming
(append-per-segment, query-by-time, partial vs final status).

---

## CONTEXT/RAG ARCHITECTURE

- GBrain `:8210` (Corporate/Education) and `:8212` (Factory), per-(tenant,product) SQLite `NsStore`
- Routes: `/index`, `/search`, `/document/text`, `/memory/remember`, `/memory/recall`
- Retrieval: Sudachi FTS5 (JA) + dense + RRF fusion + bge-reranker-v2-m3
- BE side: `gbrainClient.ts` (`index`, `search`, `searchGrounded`, `searchRaw`),
  `brainClient.groundInBrain` feeding chat turns, `citationLadder` for `[n]` citation refs

**Meeting transcripts are already a context source.** Nothing new is needed here — only a
change of source (from `meta.segments` to the new table) and removal of the 800/400 caps.

---

## MODEL/GPU ARCHITECTURE

### Existing ASR sidecar (`asr:8211`)

- faster-whisper: `kotoba-whisper-v2.0-faster` (JA) / `faster-whisper-large-v3-turbo-ct2`
- `vad_filter=True` → Silero VAD already active inside faster-whisper
- Diarization: sherpa-onnx (pyannote-segmentation-3.0 ONNX + 3D-Speaker ERes2Net),
  MIT/Apache, **non-gated**, CPU-only, dynamic speaker count
- `_assign_speakers()` — **max temporal overlap** assignment. §20 is already satisfied.
- `SHINRAI_ASR_DEVICE` defaults to `cpu`; container has **no GPU reservation**
- **`_engine_lock` — one transcription at a time, process-global**
- Doctrine: sidecar never writes the brain, never egresses (`HF_HUB_OFFLINE=1`, read-only mounts)

### Spark — the centralized model plane (NEW, merged today)

`projects/spark` provides exactly the GPU infrastructure §37 says to find first:

| Concern | Spark component |
|---|---|
| Capability contract | `interfaces/runner.py` — **`ExecuteKind.TRANSCRIBE`**, **`Modality.AUDIO`** already declared |
| Bounded concurrency | `scheduler/admission.py` `AdmissionController`, `queues.py` `BoundedQueuePolicy`, `fairness.py`, `dispatch.py` |
| VRAM accounting | `memory/` pools; manifest declares `weight_bytes`, `activation_high_water_bytes`, `kv_bytes_per_token` |
| Residency | manifest `policy.tier`, `residency_class`, `idle_timeout_s`; env `MAX_LLM_RESIDENTS`, `MAX_NON_LLM_RESIDENTS=4` |
| Per-model concurrency | manifest `policy.max_concurrent_sequences` |
| On-prem hardening | `hostguard/` — read-only rootfs, swap disabled, coredumps disabled, hibernation masked |
| Observability | `metrics_enabled`, JSON logs, decision log |
| Supply chain | `require_signatures = true`, minisign model manifests |

Model registry today: `bge-m3`, `bge-reranker-v2-m3`, `gemma-4-26b-a4b-qat`, `null-probe`.
Manifests target `compute: [sm_90, sm_121]` — Hopper **and** Blackwell (GB10), consistent with
the stated 128 GB unified-memory target.

Gateway routes today: `embed`, `generate`, `ocr`, `rerank`, `health`, `metrics`, `admin`.
**There is no `transcribe` route** — the ABI anticipates it, the HTTP surface doesn't expose it.

BE client: `sparkClient.ts` — `sparkConfigured()`, `sparkHealth()`, embed/rerank/generate/ocr.
`SHINRAI_SPARK_URL` unset → OFF (the established optional-plane pattern).

---

## DEPLOYMENT ARCHITECTURE

- `projects/shinrai/asr/docker-compose.yml` → `:8211`, `shinrai-net`, `/mnt/d/models/asr:ro`,
  **no GPU reservation**
- `SHINRAI_ASR_URL=http://asr:8211` consumed by `meetings.ts` and `transcribe.ts`
- Spark: `SHINRAI_SPARK_URL` / `_TOKEN` / `_TIMEOUT_MS`; production requires mutual TLS
- Appliance profiles (`docs/CLIENT-ONPREM-APPLIANCE-ARCHITECTURE.md`):
  **A** NVIDIA discrete (RTX 6000 Ada / L40S) · **B** unified memory (DGX Spark / GB10) ·
  **C** AMD APU. Line 173: *"Keep ASR on CPU unless GPU headroom is proven."*

---

## COMPONENTS TO REUSE

| Component | Reused for |
|---|---|
| `requireAuth` / `productOf` / `tenantOf` | audio-chunk + SSE endpoint auth |
| ns-locked `Handle` (`openNs`) | all transcript reads/writes |
| `SseEmitter` | caption downstream |
| `runs`/`run_events` seq+replay pattern | audio chunk sequencing model |
| `raw()` body parser + CORS allow-list | chunk upload |
| ASR engine, VAD, diarization, overlap alignment | unchanged algorithms |
| `gbrainClient.index()` / `searchGrounded` | context ingestion + retrieval |
| `brainClient.groundInBrain`, `citationLadder` | assistant retrieval + citations |
| `blobStore`, `audioPlayback` | optional raw-audio retention |
| Spark scheduler / memory / hostguard / metrics | GPU concurrency + VRAM + privacy |
| `SyncedTranscriptPanel`, `MeetingsView`, `MeetingAudio` | UI host surfaces |
| Astryx design system, i18n | captions UI |

## COMPONENTS TO EXTEND

| Component | Change |
|---|---|
| `events/protocol.ts` | add `caption_partial` / `caption_final` frames to the union |
| `routes/meetings.ts` | add chunk-ingest + captions-SSE endpoints |
| `db/shinraiDb.ts` | add one table + accessors on `Handle` |
| `MeetingAudio.tsx` | `onstop` upload → per-chunk POST; PCM 16 kHz mono downsample |
| `SyncedTranscriptPanel.tsx` | live append + partial/final rendering |
| ASR sidecar | streaming endpoint; drop `_engine_lock` |
| `sparkClient.ts` | add `sparkTranscribe()` |

## NEW COMPONENTS REQUIRED

Each with justification for why nothing existing suffices:

| New | Why it can't be reused from existing code |
|---|---|
| `meeting_transcript_segments` table | Transcripts live in `files.meta` JSON capped at 800 segments. Live captioning needs append-per-segment, query-by-time-range, and a `partial`/`final` status column. No existing table models time-ranged rows. |
| `MeetingAudioSession` (in-memory, keyed by `(tenant, product, meeting_id, session_id)`) | No per-connection audio state exists anywhere. Must hold the ring buffer, seq watermark, VAD state and open `segment_id`. §13 forbids global state; the ns `Handle` is DB-only. |
| `POST …/audio/chunk` route | The existing `/audio` route takes one complete recording and fires a batch job. Streaming semantics (session, seq, dup/gap detection) cannot be retrofitted onto it without breaking the current upload path. |
| `GET …/captions` SSE route | `SseEmitter` is reused, but no existing route streams meeting events; chat SSE is bound to a chat run. |
| Spark `transcribe` gateway route + `asr-whisper` model manifest | `ExecuteKind.TRANSCRIBE` exists in the ABI but there is no HTTP route and no ASR manifest. This is the *smallest* new surface that gets GPU residency, admission control and VRAM accounting for free. |
| ASR sidecar `/transcribe/stream` | The current endpoint takes a complete file and returns once. Partial results require a rolling-window endpoint. Kept as the CPU/no-Spark fallback. |
| `MeetingCaptions.tsx` | No caption overlay component exists. Small; built from the existing design system. |

---

## RISKS / BLOCKERS

| # | Risk | Assessment |
|---|---|---|
| 1 | **`_engine_lock` serialization** | Resolved by design: route GPU ASR through Spark, whose `AdmissionController` + manifest `max_concurrent_sequences` own concurrency. The lock is deleted, not tuned. Sidecar keeps it for the CPU fallback path. |
| 2 | **1–2 s latency is unproven** | Must be measured, not assumed (§8). `large-v3-turbo` on CPU will not hit it; on GPU it is plausible but unverified. **Benchmark before Phase 3 UI work.** |
| 3 | **Spark is not currently running locally** | `SHINRAI_SPARK_URL` is unset in this dev environment; the remote H200 runs Spark under `gpurun` in `SPARK_ENGINE__MODE=remote`. Phase 2 needs a reachable Spark or it falls back to the sidecar. |
| 4 | **Two ASR paths risk divergence** | Mitigation: one BE-side abstraction (`transcribeStream()`) choosing Spark when `sparkConfigured()`, else sidecar. The rest of SHINRAI never sees the difference (§16). |
| 5 | **No per-meeting ACL** | Accepted V1 limitation per §27/§28. Must be stated in docs and **must not** be asserted by tests. |
| 6 | **GBrain 400-chunk cap** | A 2-hour meeting will exceed it. Needs raising or paginating at Phase 7. |
| 7 | **`assertShinraiEvent` is fail-closed** | A malformed caption frame throws server-side. Caption events must be added to the union *before* emitting, or captions silently never reach the client. |
| 8 | **Model licensing** | Diarization is deliberately sherpa-onnx (MIT/Apache, non-gated) because pyannote.audio community-1 is HF-gated and could not deploy on-prem. §18's "preferred pyannote.audio" is already superseded — keep sherpa. |
| 9 | **Signed manifests in production** | `require_signatures = true` means an ASR model manifest needs minisign at deploy. Operator step, not a code step. |
| 10 | **Raw audio retention** | Currently every meeting upload is persisted via `putBlob`. §30 wants retention **off by default** — this is a behaviour change to the existing path, needs an explicit flag. |

---

## Phase plan — existing → reuse → minimum new code

| Phase | Reuses | New code |
|---|---|---|
| 1 Audio transport | auth, `raw()`, CORS, seq pattern from `run_events` | chunk route + session registry |
| 2 GPU ASR | Spark scheduler/memory/metrics | transcribe route + manifest + `sparkTranscribe()`; delete `_engine_lock` |
| 3 SSE captions | `SseEmitter` | 2 protocol frames + captions route |
| 4 VAD | `vad_filter` already on | expose env knobs |
| 5 Persistence | ns `Handle` | one table + accessors |
| 6 Diarization | sherpa + overlap alignment | speaker→participant map (honest "Speaker 2" when unmapped) |
| 7 Context | `gbrainClient.index()` — already wired | switch source, lift caps |
| 8 Assistant | `groundInBrain`, `citationLadder` | none |
| 9 Reliability | SSE close/replay semantics | retry + degradation paths |
| 10 UI | design system, `SyncedTranscriptPanel` | captions overlay |

Net: **one table, one Spark route + manifest, one sidecar endpoint, two event frames,
one FE component.** Everything else is wiring into what already exists.

---

## V1 limitation to document in-product

> Meeting transcripts and their derived context inherit SHINRAI's existing
> `(tenant, product)` authorization boundary. Any user within a namespace can retrieve any
> meeting in that namespace. Per-meeting access control is a future security-model change
> (meeting ACL → meeting API authz → transcript authz → context metadata → GBrain retrieval
> filtering) and is explicitly **not** implemented in V1.
