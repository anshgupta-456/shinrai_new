---
title: Meetings — Pipelines
tags: [meetings, pipelines, stages]
status: normative
date: 2026-08-02
---

# Part III — Pipelines

Parent: [Meetings System Architecture](index.md).

Every stage below is **normative** unless marked **FUTURE** or **OPTIONAL**. Stage template fields are mandatory in implementation tickets.

```mermaid
flowchart LR
  A[Intake] --> B[Audio processing]
  B --> C[ASR + Speaker]
  C --> D[Transcript]
  D --> E[Knowledge + Index]
  E --> F[Minutes]
  F --> G[Approval + Commit]
  G --> H[Search / Analytics]
```

---

## Stage template (apply to all)

For each stage the implementation **must** document and enforce:

Purpose · Responsibilities · Consumes · Produces · Artifacts · Validation · Retry · Replay · Checkpoint · Failure · CPU · GPU · Memory · Concurrency · Security · Metrics · Tracing · Future extensions · Implementation notes

---

## 1. Audio Intake Pipeline

### Stage `calendar_bind`

| Field | Spec |
|-------|------|
| **Purpose** | Bind run to calendar identity |
| **Consumes** | `meeting_id`, optional calendar snapshot from API |
| **Produces** | `calendar_context` |
| **Validation** | `meeting_id` length ≤ 120; product corporate |
| **Retry** | no |
| **Failure** | Missing id → 400 at API (never reaches stage) |
| **CPU/GPU/Mem** | negligible |
| **Security** | No Google call inside kernel — API prefetches |
| **Metrics** | `meetings_calendar_bind_total` |
| **Notes** | `adhoc-workspace` is valid |

### Stage `audio_ingest`

| Field | Spec |
|-------|------|
| **Purpose** | Persist raw bytes; create recording identity |
| **Consumes** | raw body, filename, content-type |
| **Produces** | `raw_audio` `{file_id, ext, size, sha256, blob_ref}` |
| **Validation** | Extension allowlist; size ≤ 250 MiB; non-empty |
| **Retry** | Client re-upload with same Idempotency-Key |
| **Replay** | Reuse blob if hash matches |
| **Checkpoint** | yes |
| **Failure** | 415 / 400 |
| **CPU** | hash + write |
| **GPU** | none |
| **Memory** | stream preferred; max buffer = upload size |
| **Concurrency** | one ingest per run |
| **Security** | ns path; no URL fetch |
| **Metrics** | upload_bytes, ingest_ok/fail |
| **Impl** | Today: `meetings.ts` POST audio; migrate to stage |

---

## 2. Audio Processing Pipeline

### Stage `audio_normalize`

| Field | Spec |
|-------|------|
| **Purpose** | Canonical PCM WAV 16 kHz mono for ASR/VAD |
| **Consumes** | `raw_audio` |
| **Produces** | `normalized_audio`, `audio_ir` |
| **Tool** | FFmpeg allowlisted argv |
| **Validation** | Duration ≤ 3 h; channels/sample rate recorded in AudioIR |
| **Retry** | 2 |
| **Failure** | `normalize_error` → run failed |
| **CPU** | medium |
| **GPU** | none |
| **Impl** | Extend ASR `audio_util` QTA path to all exotic containers |

### Stage `audio_enhance` (OPTIONAL)

| Field | Spec |
|-------|------|
| **Purpose** | Noise suppression |
| **Provider** | DeepFilterNet2 (local) |
| **Default** | off (`SHINRAI_MEETINGS_DENOISE=0`) |
| **Eval gate** | Must not regress WER on clean JA fixture |
| **Failure** | skip / degrade — do not fail run if optional |

### Stage `vad_segment` (OPTIONAL)

| Field | Spec |
|-------|------|
| **Purpose** | Speech regions for cost control / future parallel ASR |
| **Provider** | Silero VAD ONNX |
| **Produces** | `speech_regions[]` |
| **Default** | off until eval |

---

## 3. Audio Intelligence / Speaker / Speech Recognition

### Stage `asr_transcribe`

| Field | Spec |
|-------|------|
| **Purpose** | Verbatim transcription |
| **Consumes** | normalized/enhanced audio, optional language, optional regions |
| **Produces** | `asr_result` |
| **Provider** | `ASRProvider` → kotoba (JA) / faster-whisper turbo (EN/auto) |
| **Retry** | 2 on 503/timeout |
| **Timeout** | 30 min |
| **CPU** | high (int8) |
| **GPU** | **forbidden** in production doctrine |
| **Concurrency** | provider pool default 1 |
| **Failure** | run failed; recording status failed (legacy compat) |
| **Metrics** | duration_s, realtime_factor, model |
| **Security** | multipart to ASR with tenant/product |

### Stage `diarize_merge`

| Field | Spec |
|-------|------|
| **Purpose** | Attach speaker labels; merge overlaps |
| **Consumes** | `asr_result` |
| **Produces** | `diarized_segments` |
| **Provider** | `SpeakerProvider` (sherpa-onnx) |
| **Failure** | `unavailable` → degraded single speaker `S1` |
| **Deterministic merge** | sort by start; assign speaker from diarization windows |

---

## 4. Transcript Reconstruction Pipeline

### Stage `transcript_reconstruct`

| Field | Spec |
|-------|------|
| **Purpose** | Build TranscriptIR + full_text |
| **Consumes** | `diarized_segments`; optional `speaker_overrides` when present ([ADR-0015](../../adr/0015-meetings-speaker-override-invalidation.md)) |
| **Produces** | `transcript_ir` blob |
| **Validation** | segment_id assign; end>start; speakers set |
| **Retry** | no |
| **Checkpoint** | write `transcript_v1.json` (atomic produce-set — [ADR-0014](../../adr/0014-meetings-atomic-stage-commit.md)) |

### Stage `transcript_validate`

| Field | Spec |
|-------|------|
| **Purpose** | Fail-closed schema + business rules |
| **Rules** | non-empty full_text; segment count ≥ 1; duration consistent |
| **Failure** | stop before minutes/index |

---

## 5. Meeting Understanding + Knowledge Extraction

### Stage `meeting_understand` (OPTIONAL)

| Field | Spec |
|-------|------|
| **Purpose** | Topics, decisions, action items → KnowledgeIR |
| **Provider** | `UnderstandingProvider` (genius JSON) |
| **Failure** | skip; minutes use transcript only |
| **Anti-hallucination** | status TBD when unsupported |

---

## 6. Indexing + Search Pipelines

### Stage `brain_index`

| Field | Spec |
|-------|------|
| **Purpose** | Index transcript into Corporate GBrain |
| **Consumes** | `transcript_ir` |
| **Produces** | `index_receipt` `{ document_id, transcript_content_hash, chunk_count, indexed_at }` |
| **Chunking** | ~900 chars; preserve `[speaker MM:SS]`; max 400/call then paginate |
| **document_id** | `mtg_{sha256(tenant_id\|product\|run_id\|transcript_content_hash)[0:32]}` ([ADR-0013](../../adr/0013-meetings-gbrain-document-fencing.md)) |
| **source_kind** | `meeting_transcript` (normative) |
| **Replace** | Unindex prior `index_receipt.document_id` before marking success |
| **Chunk meta** | include `run_id`, `transcript_content_hash` |
| **Failure** | fail-soft degraded |
| **GPU** | embed/rerank stack as configured |

### Search pipeline (query path — not a run stage)

API/Assistant → GBrain `/search` → dense+BM25 RRF → rerank → citations with `start_s`/`speaker` when present; prefer latest non-superseded `run_id`.

---

## 7. Minutes Pipeline

### Stage `minutes_generate`

| Field | Spec |
|-------|------|
| **Purpose** | Structured Markdown minutes |
| **Consumes** | `transcript_ir`, optional `knowledge_ir`, title, locale, template, notes |
| **Produces** | `minutes_draft` |
| **Provider** | `MinutesProvider` / Gemma 4 genius |
| **Prompt** | `MEETING_MINUTES_SIG` |
| **Caps** | 20k transcript chars; 4096 tokens; 180s; temp 0.2 |
| **Failure** | fallback draft (degraded) or 503 if policy forbids fallback |
| **GPU** | genius |

### Stage `minutes_validate`

| Field | Spec |
|-------|------|
| **Purpose** | Require section headings; locale; non-empty |
| **Failure** | fail or force fallback regeneration once |

---

## 8. Approval + Commit Pipelines

### Stage `moat_mint`

| Field | Spec |
|-------|------|
| **Purpose** | HMAC draft from orchestrator-owned bytes |
| **Consumes** | `minutes_draft` (StorageManager read — not model args) |
| **Produces** | `approval_draft_ref` |
| **Body gates** | `run_id`, `transcript_content_hash`, `minutes_content_hash`, `degraded`, `degraded_codes` ([ADR-0011](../../adr/0011-meetings-mint-byte-identity.md), [ADR-0016](../../adr/0016-meetings-degraded-provenance.md)) |
| **TTL** | 15 min |
| **Trigger** | Operator / auto-mint flag (auto-mint still hash-gated when orchestrator ON) |
| **Security** | token not to FE; executor rejects orphan mints |

### Stage `moat_commit`

| Field | Spec |
|-------|------|
| **Purpose** | Land `kind: minutes` |
| **Consumes** | approved draft |
| **Produces** | `minutes_committed` |
| **Executor** | `executeMeetingMinutesWriteback` |
| **Meta** | `meeting_id`, `minutes_md`, `action_items?`, `committed_at`, `run_id`, `content_hash` |
| **Idempotency** | CAS; replay 409 |

---

## 9. Replay Pipeline

Operator → `rerun_plan` → confirm → ReplayEngine → ExecutionEngine from stage.  
Invalidates downstream artifacts per graph. Never rewrites committed minutes in place.

---

## 10. Evaluation Pipeline (offline)

Golden WAV/QTA fixtures → ASR → compare TranscriptIR → minutes snapshot with stub provider → moat mint/verify unit tests.  
Gates block flag default flip (SC-2, SC-3).

---

## 11. Analytics Pipeline (FUTURE)

Aggregate talk-time, decision counts, pending approval age — read-only over committed artifacts. No new PII egress.

---

## Sequence — happy path (orchestrated)

```mermaid
sequenceDiagram
  actor Op
  participant API
  participant Orch
  participant ASR as ASRProvider
  participant Gen as MinutesProvider
  participant Moat

  Op->>API: POST audio
  API->>Orch: startRun + audio_ingest
  Orch->>Orch: normalize → asr → diarize → reconstruct → validate
  Orch->>ASR: transcribe
  ASR-->>Orch: asr_result
  Orch->>Orch: brain_index
  Op->>API: POST minutes/generate
  API->>Orch: minutes_generate/validate
  Orch->>Gen: generate
  Gen-->>Orch: minutes_draft
  Op->>Moat: mint + approve
  Moat-->>API: minutes_committed
```

Next: [Part IV — Intermediate Representations](irs.md).
