---
title: Meetings — Artifact System
tags: [meetings, artifacts, artifact-bus]
status: normative
date: 2026-08-02
---

# Part V — Artifact System

Parent: [Meetings System Architecture](index.md).  
Pattern: Factory ArtifactBus — artifacts are the **only** inter-stage channel.

---

## 1. Artifact record (registry)

Every durable artifact:

| Field | Type | Meaning |
|-------|------|---------|
| `artifact_id` | string | Unique in ns |
| `run_id` | string | Owning run |
| `artifact_key` | string | Bus key |
| `version` | int | Monotonic per key |
| `content_hash` | sha256 | Bytes identity |
| `blob_path` / `file_id` | string | Storage |
| `producer_stage` | StageId | Owner |
| `created_at` | ISO8601 | |
| `stale` | bool | Invalidation mark |
| `schema_version` | string | IR version if applicable |

---

## 2. Complete artifact vocabulary

| Key | Producer | Consumers | Persistence | Notes |
|-----|----------|-----------|-------------|-------|
| `calendar_context` | calendar_bind | MeetingIR | sqlite/json | |
| `raw_audio` | audio_ingest | normalize | blob + files recording | |
| `normalized_audio` | audio_normalize | enhance, vad, asr | blob | |
| `enhanced_audio` | audio_enhance | vad, asr | blob | optional |
| `audio_ir` | audio_normalize | asr, export | json blob | |
| `speech_regions` | vad_segment | asr | json | optional |
| `asr_result` | asr_transcribe | diarize_merge | json | provider raw |
| `diarized_segments` | diarize_merge | reconstruct | json | |
| `transcript_ir` | reconstruct/validate | index, understand, minutes, UI | json blob | **verbatim authority** |
| `index_receipt` | brain_index | ops | json | `document_id`, `transcript_content_hash`, `chunk_count`, `indexed_at` ([ADR-0013](../../adr/0013-meetings-gbrain-document-fencing.md)) |
| `knowledge_ir` | understand | minutes_validate | json | optional |
| `minutes_draft` | minutes_generate/validate | moat_mint, UI | md blob | |
| `approval_draft_ref` | moat_mint | moat_commit | approvals row | draft_id |
| `minutes_committed` | moat_commit | UI, export | files kind=minutes | immutable; must store `sealed_transcript_hash` ([ADR-0010](../../adr/0010-meetings-post-commit-verbatim-immutability.md)) |
| `meeting_ir` | orchestrator | export, debug | json blob | envelope |
| `speaker_overrides` | FE/API patch | `transcript_reconstruct` | json | estimate≠verdict; invalidated on diarize rerun ([ADR-0015](../../adr/0015-meetings-speaker-override-invalidation.md)) |

---

## 3. Per-artifact contract template

For **each** key, implementation tickets must fill:

Producer · Consumers · Owner · Version · Hash · Storage · Validation · Serialization · Checkpoint · Replay · Lifecycle · Retention · GC · Migration

### Example: `transcript_ir`

| Field | Value |
|-------|-------|
| Producer | `transcript_reconstruct` (+ validate refine) |
| Consumers | brain_index, meeting_understand, minutes_generate, FE |
| Owner | Orchestration |
| Version | bump on reconstruct after ASR rerun |
| Hash | sha256 of canonical JSON (sorted keys) |
| Storage | `meetings/{tenant}/{product}/{run_id}/transcript_v1.json` |
| Validation | TranscriptIR schema |
| Serialization | UTF-8 JSON, no BOM |
| Checkpoint | after reconstruct + validate |
| Replay | reload by hash; skip if inputs unchanged (opt) |
| Lifecycle | created → active → stale → archived |
| Retention | with run; ≥ committed minutes lifetime |
| GC | only if run failed >30d and no minutes_committed |
| Migration | dual-read inline meta → blob |

### Example: `minutes_committed`

| Field | Value |
|-------|-------|
| Producer | moat_commit only |
| Consumers | FE, search, compliance |
| Owner | Approval layer |
| Version | new file_id each approve (no in-place edit) |
| Hash | sha256(minutes_md) — must equal `minutes_draft.content_hash` at mint ([ADR-0011](../../adr/0011-meetings-mint-byte-identity.md)) |
| Storage | files table + optional md blob copy |
| Validation | moat verify + required fields including seal meta |
| Meta (orchestrator ON) | `sealed_transcript_hash`, `sealed_run_id`, `minutes_content_hash`, `degraded`, `degraded_codes`, `draft_id` |
| Replay | **never** auto-rewrite; post-seal verbatim correction = **new run_id** ([ADR-0010](../../adr/0010-meetings-post-commit-verbatim-immutability.md)) |
| Retention | tenant policy; backup critical |
| GC | **never** auto-delete without founder policy |

---

## 4. Lifecycle diagram

```mermaid
stateDiagram-v2
  [*] --> created: stage produces
  created --> validated: ValidationEngine
  validated --> active
  active --> stale: invalidation
  stale --> active: new version
  active --> archived: retention job
  archived --> [*]
```

---

## 5. Garbage collection

| Candidate | Condition | Action |
|-----------|-----------|--------|
| Enhanced WAV | run succeeded > 7d | delete optional |
| Normalized WAV | run succeeded and ASR complete > 30d | keep if replay desired — **default keep** |
| Failed run blobs | failed > 30d, no committed minutes | delete tree |
| Playback MP3 cache | LRU | regenerate on demand |
| Orphan `*.tmp` | reconciler after crash | delete or promote per registry ([ADR-0012](../../adr/0012-meetings-dual-persistence-authority.md)) |

Admission control: tenant byte quota + disk reserve → **507** before new uploads ([ADR-0020](../../adr/0020-meetings-tenant-disk-quotas.md)).

GC **must** refuse if `minutes_committed` references run.

---

## 6. Artifact graph

```mermaid
flowchart TB
  raw_audio --> normalized_audio
  normalized_audio --> enhanced_audio
  normalized_audio --> speech_regions
  normalized_audio --> asr_result
  enhanced_audio --> asr_result
  speech_regions --> asr_result
  asr_result --> diarized_segments
  diarized_segments --> transcript_ir
  transcript_ir --> index_receipt
  transcript_ir --> knowledge_ir
  transcript_ir --> minutes_draft
  knowledge_ir --> minutes_draft
  minutes_draft --> approval_draft_ref
  approval_draft_ref --> minutes_committed
  calendar_context --> meeting_ir
  transcript_ir --> meeting_ir
  minutes_committed --> meeting_ir
```

Next: [Part VI — Data Model & Storage](data-model.md).
