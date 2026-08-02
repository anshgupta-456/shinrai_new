---
title: Meetings — Intermediate Representations
tags: [meetings, ir, meeting-ir, transcript-ir]
status: normative
date: 2026-08-02
---

# Part IV — Intermediate Representations

Parent: [Meetings System Architecture](index.md).

**Law:** Stages communicate **only** through versioned IRs / artifact keys. No stage may mutate another stage’s private buffers. Schema bumps are additive (`v1` → `v1.1`) or hard (`v2`) with dual-read migration.

```mermaid
flowchart LR
  A[AudioIR] --> T[TranscriptIR]
  T --> K[KnowledgeIR]
  T --> M[MeetingIR]
  K --> M
  M --> C[minutes_committed meta]
```

---

## 1. AudioIR — `shinrai.audio_ir/v1`

### Why it exists

Decouples container/codec quirks from ASR. Every provider receives a described audio object, not an ad-hoc filename.

### Ownership

Produced by `audio_normalize` (refined by enhance). Owned by Orchestration/Persistence.

### Lifecycle

created (normalize) → optionally enhanced → consumed by ASR/VAD → retained for replay.

### Schema

```json
{
  "schema_version": "shinrai.audio_ir/v1",
  "meeting_id": "string",
  "run_id": "string",
  "source": {
    "file_id": "recording_...",
    "original_ext": ".webm",
    "sha256": "hex",
    "size_bytes": 0
  },
  "normalized": {
    "blob_ref": "meetings/.../normalized.wav",
    "sha256": "hex",
    "sample_rate_hz": 16000,
    "channels": 1,
    "codec": "pcm_s16le",
    "duration_s": 0.0
  },
  "enhanced": null,
  "speech_regions": null,
  "language_hint": "ja|en|null"
}
```

### Validation

- `sample_rate_hz == 16000`, `channels == 1` for normalized  
- `duration_s` ∈ (0, 10800]  
- sha256 present for every blob_ref  

### Serialization / Persistence

JSON UTF-8 + WAV bytes in blob store.  

### Migration

Additive fields only in v1.x. Breaking audio contract → `audio_ir/v2` + dual-read one release.

### Replay

Reload `normalized.blob_ref` by hash; skip normalize if hash matches and stage skipped optimisation enabled.

---

## 2. TranscriptIR — `shinrai.transcript_ir/v1`

### Why it exists

Single verbatim authority. Minutes, index, and UI must not each invent segment shapes.

### Ownership

Produced by `transcript_reconstruct`; refined by `transcript_validate`.  

### Schema

```json
{
  "schema_version": "shinrai.transcript_ir/v1",
  "meeting_id": "string",
  "run_id": "string",
  "language": "ja",
  "duration_s": 0.0,
  "diarization": "on|off|unavailable",
  "asr_model": "kotoba-whisper-v2.0-faster",
  "speaker_model": "sherpa-onnx|null",
  "speakers": ["S1", "S2"],
  "segments": [
    {
      "segment_id": "seg_00001",
      "start": 0.0,
      "end": 1.2,
      "speaker": "S1",
      "text": "…",
      "confidence": null
    }
  ],
  "full_text": "…",
  "speaker_overrides": {
    "S1": { "display_name": null }
  }
}
```

### Validation

- `end > start`  
- `speaker ∈ speakers ∪ {UNKNOWN}`  
- `full_text` non-empty  
- segment count ≤ 10000  
- `segment_id` unique  

### Relationships

`AudioIR.run_id == TranscriptIR.run_id`.  

### Persistence

Blob `transcript_v1.json`. SQLite `files` legacy row may point via meta `{ transcript_blob, segment_count }` — **not** inline segments after M1.

### Replay

Content-hash of transcript blob is input hash for minutes/index.

---

## 3. KnowledgeIR — `shinrai.knowledge_ir/v1`

### Why it exists

Separates structured extraction from prose minutes (Factory estimate≠verdict pattern). Minutes may refine presentation; KnowledgeIR is the structured claim set.

### Ownership

`meeting_understand` (optional).  

### Schema

```json
{
  "schema_version": "shinrai.knowledge_ir/v1",
  "run_id": "string",
  "topics": [{ "topic_id": "top_1", "title": "…", "start_s": 0, "end_s": 0, "segment_ids": [] }],
  "decisions": [{ "decision_id": "dec_1", "text": "…", "segment_refs": [], "status": "proposed|confirmed|TBD" }],
  "action_items": [{ "action_id": "act_1", "owner": "…", "action": "…", "due": null, "status": "open", "segment_refs": [] }],
  "open_questions": [{ "id": "q_1", "text": "…", "segment_refs": [] }],
  "provenance": { "provider": "genius", "model": "shinrai-genius" }
}
```

### Validation

Unknown status → reject. Empty arrays allowed.  

### Failure policy

Missing KnowledgeIR is valid; minutes_generate still runs.

---

## 4. MeetingIR — `shinrai.meeting_ir/v1`

### Why it exists

**Envelope** for compliance export, Assistant context, and run debugging — the meetings analogue of SketchIR/EngineeringIR envelope.

### Ownership

Orchestrator assembles/updates after major stages; StorageManager persists `meeting_ir_v1.json`.

### Schema (canonical)

```json
{
  "schema_version": "shinrai.meeting_ir/v1",
  "meeting_id": "string",
  "run_id": "string",
  "tenant_id": "string",
  "product": "corporate",
  "pipeline_version": "meetings/1.0.0",
  "status": "pending|running|awaiting_approval|succeeded|failed|degraded|cancelled|superseded",
  "calendar": {
    "event_id": "string",
    "title": "string",
    "starts_at": "ISO8601|null",
    "ends_at": "ISO8601|null",
    "attendees": [],
    "location": null
  },
  "artifacts": {
    "raw_audio": { "ref": "…", "sha256": "…" },
    "audio_ir": { "ref": "…", "sha256": "…" },
    "transcript_ir": { "ref": "…", "sha256": "…" },
    "speaker_overrides": { "ref": null, "sha256": null },
    "index_receipt": { "ref": null, "sha256": null },
    "knowledge_ir": { "ref": null, "sha256": null },
    "minutes_draft": { "ref": "…", "sha256": "…", "locale": "ja" },
    "minutes_committed": {
      "file_id": null,
      "sha256": null,
      "committed_at": null,
      "sealed_transcript_hash": null,
      "sealed_run_id": null,
      "degraded": "0",
      "degraded_codes": ""
    }
  },
  "provenance": {
    "asr_model": "…",
    "speaker_model": "…",
    "minutes_model": "…"
  },
  "flags": {
    "denoise": false,
    "vad": false,
    "understand": false,
    "auto_mint": true
  }
}
```

### Lifecycle

Seeded at `startRun` → updated each checkpoint → frozen snapshot on `succeeded`.

### Export / compliance

Tar of MeetingIR + referenced blobs = archive unit (FUTURE API).

### Migration

Dual-write MeetingIR during M2+; FE may ignore until M3.

---

## 5. Cross-IR rules

1. **Hash closure** — MeetingIR artifact refs must match registry hashes.  
2. **No embedded megabytes** — IRs reference blobs; do not inline audio.  
3. **Locale** lives on minutes_draft, not on TranscriptIR (spoken ≠ UI).  
4. **Product** immutable for run lifetime.

Next: [Part V — Artifact System](artifacts.md).
