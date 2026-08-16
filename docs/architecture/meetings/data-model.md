---
title: Meetings — Data Model and Storage
tags: [meetings, sqlite, schema, storage]
status: normative
date: 2026-08-02
---

# Part VI — Data Model and Storage

Parent: [Meetings System Architecture](index.md).

---

## 1. Entity relationship

```mermaid
erDiagram
  CALENDAR_EVENTS ||--o{ MEETING_RUNS : binds
  MEETING_RUNS ||--|{ MEETING_STAGES : has
  MEETING_RUNS ||--|{ MEETING_ARTIFACTS : has
  MEETING_RUNS ||--o{ MEETING_TRACES : records
  MEETING_RUNS ||--o{ FILES : legacy
  APPROVALS ||--o| MEETING_ARTIFACTS : draft
  MEETING_ARTIFACTS }o--|| BLOBS : stores
```

---

## 2. Logical entities

### Meeting

Logical (calendar-bound). No mandatory row beyond `calendar_events` + runs.

| Field | Constraints |
|-------|-------------|
| meeting_id | PK logical; ≤120 chars |
| tenant_id, product | ns |
| title, starts_at, ends_at, attendees | from calendar |

### MeetingRun

| Field | Constraints |
|-------|-------------|
| run_id | PK with ns |
| meeting_id | indexed |
| status | enum |
| pipeline_version | not null |
| created_at, updated_at | ISO |

### MeetingStage

| Field | Constraints |
|-------|-------------|
| (run_id, stage) | PK with ns |
| status | enum |
| attempt | ≥0 |
| error_code, error_message | nullable |
| artifact_hashes | JSON |

### MeetingArtifact

See Part V registry fields. Unique `(run_id, artifact_key, version)`.

### MeetingTrace

Append-only spans: `trace_id`, `run_id`, `stage`, `duration_ms`, `payload_hash`.

### Speaker / Transcript / Segment / Decision / Action / Topic / Summary / Minutes / Embedding / Chunk / Evaluation

Shapes live in IRs (Part IV) and GBrain documents. Do **not** normalize every segment into SQL rows in v1 (growth risk). Blob + GBrain is authoritative for segment text.

---

## 3. SQLite DDL (normative target)

Additive migration; legacy `files` retained.

```sql
CREATE TABLE meeting_runs (
  tenant_id TEXT NOT NULL,
  product TEXT NOT NULL,
  run_id TEXT NOT NULL,
  meeting_id TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN (
    'pending','running','succeeded','failed','degraded','awaiting_approval','cancelled','superseded')),
  pipeline_version TEXT NOT NULL,
  locale TEXT,
  flags_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, product, run_id)
);
CREATE INDEX idx_mrun_meeting ON meeting_runs(tenant_id, product, meeting_id, created_at DESC);

CREATE TABLE meeting_stages (
  tenant_id TEXT NOT NULL,
  product TEXT NOT NULL,
  run_id TEXT NOT NULL,
  stage TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN (
    'pending','running','succeeded','failed','skipped','degraded')),
  attempt INTEGER NOT NULL DEFAULT 0,
  generation INTEGER NOT NULL DEFAULT 0,
  job_id TEXT,
  started_at TEXT,
  finished_at TEXT,
  error_code TEXT,
  error_message TEXT,
  artifact_hashes TEXT NOT NULL DEFAULT '{}',
  model_json TEXT,
  PRIMARY KEY (tenant_id, product, run_id, stage)
);

CREATE TABLE meeting_artifacts (
  tenant_id TEXT NOT NULL,
  product TEXT NOT NULL,
  artifact_id TEXT NOT NULL,
  run_id TEXT NOT NULL,
  artifact_key TEXT NOT NULL,
  version INTEGER NOT NULL,
  content_hash TEXT NOT NULL,
  blob_path TEXT,
  file_id TEXT,
  producer_stage TEXT NOT NULL,
  stale INTEGER NOT NULL DEFAULT 0,
  schema_version TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, product, artifact_id)
);
CREATE UNIQUE INDEX idx_mart_ver ON meeting_artifacts(
  tenant_id, product, run_id, artifact_key, version);
CREATE INDEX idx_mart_run ON meeting_artifacts(tenant_id, product, run_id);

CREATE TABLE meeting_traces (
  tenant_id TEXT NOT NULL,
  product TEXT NOT NULL,
  trace_id TEXT NOT NULL,
  run_id TEXT NOT NULL,
  stage TEXT NOT NULL,
  duration_ms INTEGER,
  status TEXT NOT NULL,
  detail_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, product, trace_id)
);
CREATE INDEX idx_mtr_run ON meeting_traces(tenant_id, product, run_id, created_at);
```

`generation` increments on each attempt start, cancel, and recovery interrupt ([ADR-0017](../../adr/0017-meetings-asr-job-fencing.md)).  
`job_id` = stage attempt UUID sent to ASR.

### Authority (orchestrator ON)

When `SHINRAI_MEETINGS_ORCHESTRATOR=1`, `meeting_runs` / `meeting_stages` / `meeting_artifacts` + blobs are authoritative. Legacy `files` rows are a **compat projection** updated after stage commit ([ADR-0012](../../adr/0012-meetings-dual-persistence-authority.md)). FE must not treat `files.meta.status` as pipeline truth.

### Active run constraint

Application-enforced: at most one non-terminal active run per `(tenant_id, product, meeting_id)` where status ∈ `{pending,running,degraded,awaiting_approval,cancelling}` ([ADR-0019](../../adr/0019-meetings-active-run-policy.md)).

### Legacy `files` kinds (keep)

| kind | folder | meta (compat) |
|------|--------|---------------|
| recording | /recordings | meeting_id, status, blob_ext, duration_s, run_id? |
| transcript | /transcripts | meeting_id, transcript_blob?, segments? (legacy) |
| minutes | /minutes | meeting_id, minutes_md, committed_at?, run_id?, content_hash? |

---

## 4. Blob layout

```
{dataDir}/blobs/{tenant}/{product}/{file_id}{ext}
{dataDir}/blobs/{tenant}/{product}/{file_id}.mp3

{dataDir}/meetings/{tenant}/{product}/{run_id}/
  raw{ext}
  normalized.wav
  enhanced.wav          # optional
  audio_ir.json
  asr_result.json
  transcript_v1.json
  knowledge_v1.json
  minutes_draft_v1.md
  meeting_ir_v1.json
  trace.jsonl
```

**Partitioning:** by tenant/product/run_id directories (filesystem partition).  
**Growth:** audio dominates; expect ~1–2× raw size with normalized copy.

---

## 5. Indexes strategy

| Access | Index |
|--------|-------|
| Latest run for meeting | `idx_mrun_meeting` |
| Artifacts by run | `idx_mart_run` |
| Traces by run | `idx_mtr_run` |
| Files by kind (legacy) | existing listFiles scan — **debt**; add generated columns later if needed |

---

## 6. Retention · Backup · Recovery · Archiving

| Concern | Policy |
|---------|--------|
| Retention | Align tenant backup; failed runs GC 30d |
| Backup | restic + `ws-sqlite-consistent-backup` includes ns DB + blob roots |
| Recovery | Restore DB + blobs; resume not automatic — operator rerun |
| Archiving | FUTURE: export MeetingIR tar to cold storage |

---

## 7. Migration steps

1. Create tables empty.  
2. M1: new transcripts write blob + pointer in files.meta.  
3. M2: dual-write meeting_runs on upload.  
4. M3: FE reads runs API.  
5. M5: stop writing inline segments.

Next: [Part VII — APIs](apis.md).
