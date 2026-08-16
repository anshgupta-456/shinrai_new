---
title: Meetings Architecture — Normative Amendments (P0)
tags: [meetings, architecture, amendments]
status: normative
date: 2026-08-02
authority: principal-architect
parent: P0-RESOLUTIONS.md
---

# Normative Amendments — P0 (BUG-01…BUG-12)

This document is the **patch set** against `docs/architecture/meetings/*`.  
Engineers apply these changes; do **not** regenerate the architecture.

Authoritative decisions: ADR-0010…ADR-0020. Summary: [P0-RESOLUTIONS.md](P0-RESOLUTIONS.md).

Legend: **OLD** = text as of 2026-08-02 pre-amendment · **NEW** = binding replacement.

---

# A. Principles (`index.md` §0.5)

## A.1 Add principles MP-13…MP-18

**OLD:** Table ends at MP-12 Observability.

**NEW:** Append rows:

| ID | Principle | Normative consequence |
|----|-----------|----------------------|
| **MP-13** | Post-commit verbatim immutability | After `minutes_committed`, verbatim-chain stages must not rerun on same `run_id`; corrections require new `run_id` (ADR-0010) |
| **MP-14** | Mint byte-identity | Sealed `minutes_md` sha256 must equal `minutes_draft.content_hash`; server-authoritative mint preferred (ADR-0011) |
| **MP-15** | Dual-persistence authority | When orchestrator ON, `meeting_*` + blobs are SoT; `files` is projection only (ADR-0012) |
| **MP-16** | External side-effect fencing | GBrain `document_id` fenced by transcript hash; unindex before index success (ADR-0013) |
| **MP-17** | Atomic stage commit | Stage `succeeded` iff complete produce-set durable (ADR-0014) |
| **MP-18** | Single orchestrator writer | Meetings stage workers cardinality = 1 per Core DB until lease ADR (ADR-0018) |

**Affected diagrams:** none (table only).  
**Affected schemas/APIs/IRs:** none directly.

---

# B. Replay Engine (`orchestrator.md` §6)

## B.1 Rules

**OLD:**
```
1. Never mutate `minutes_committed` — new version only.
2. If required blob missing → fail with `checkpoint_incomplete`.
3. Skip stage if `uses_model=false` and inputs hash unchanged **and** prior outcome succeeded (optional optimisation; default off until proven).
```

**NEW:**
```
1. Never mutate or delete `minutes_committed` — immutable archive.
2. If run has `minutes_committed`, refuse `rerun`/`invalidate` for any stage in the verbatim chain
   {audio_*, asr_*, diarize_*, transcript_*, brain_index, knowledge_*} with HTTP/engine error `run_sealed` (ADR-0010).
   Operator must `startRun` (new run_id), optionally seeding from prior `raw_audio` artifact ref; prior run → `superseded`.
3. If required blob missing → fail with `checkpoint_incomplete`.
4. Skip stage if `uses_model=false` and inputs hash unchanged **and** prior outcome succeeded (optional; default off).
5. Late provider responses whose `job_id`/`generation` ≠ current stage attempt are discarded (ADR-0017).
```

**Affected replay logic:** verbatim post-seal blocked; generation fence.  
**Affected orchestration:** ReplayEngine preflight checks seal + generation.

---

# C. Checkpoint Manager (`orchestrator.md` §7)

## C.1 Responsibilities + algorithm

**OLD:** “After each stage success/skip/degraded/fail, write `meeting_stages` row + flush artifact registry pointers.”

**NEW:**

After each stage terminal outcome, perform **atomic produce-set commit** (ADR-0014 / ADR-0012):

1. Buffer all `produces` payloads.  
2. Write blobs to `*.tmp`; fsync.  
3. SQLite transaction: all `meeting_artifacts` rows for produces + `meeting_stages` status + MeetingIR pointer updates + optional traces.  
4. Commit.  
5. Promote tmp → final.  
6. Best-effort update `files` projection (never SoT when orchestrator ON).  

Stage may be marked `succeeded` **only** if every required produce key is durable. Partial flush ⇒ `failed` / `checkpoint_incomplete`.

ArtifactBus is a **cache** rebuilt from `meeting_artifacts` after crash — not a durability plane.

**Affected schemas:** none required (existing tables).  
**Affected artifacts:** all multi-produce stages.

---

# D. Invalidation Engine (`orchestrator.md` §8)

## D.1 Body

**OLD:** “Applies `invalidation_set` to ArtifactBus and registry: mark `stale=true` or delete version pointer for downstream keys. Does not delete committed minutes.”

**NEW:**

1. Apply `invalidation_set` to bus + registry (`stale=true` or drop version pointer).  
2. **Never** delete `minutes_committed`.  
3. If invalidating `transcript_ir` (or upstream that forces new transcript): enqueue **brain_unindex** compensation using prior `index_receipt.document_id` before allowing new `brain_index` success (ADR-0013).  
4. If invalidating `diarize_merge` outputs: **also invalidate `speaker_overrides`** (ADR-0015).  
5. If run is sealed (`minutes_committed` present): refuse verbatim invalidation (ADR-0010) — same as Replay rule 2.

---

# E. Recovery Engine (`orchestrator.md` §9)

## E.1 Boot recovery

**OLD:**
```
1. Find runs status=running.
2. Mark current stage failed with error_code=process_interrupted.
3. Run → failed (operator must resume/rerun).
Why not auto-resume: … Lease protocol is OPEN …
```

**NEW:**
```
1. Find runs status=running or cancelling.
2. Increment meeting_stages.generation for in-flight stage (ADR-0017).
3. Mark stage failed error_code=process_interrupted (or cancelled if cancelling).
4. Run → failed | cancelled.
5. Best-effort ASR cancel for last known job_id.
6. Reconciler: orphan tmp blobs; registry/blob mismatches; files projection repair (ADR-0012).

Hard constraint: orchestrator worker cardinality = 1 (ADR-0018). Lease protocol remains OPEN for future HA; multi-replica Meetings workers are forbidden until a lease ADR lands.
```

---

# F. State Manager (`orchestrator.md` §12)

## F.1 Status enum + diagram

**OLD status:** `pending | running | succeeded | failed | degraded | awaiting_approval`

**NEW status:** `pending | running | succeeded | failed | degraded | awaiting_approval | cancelled | superseded`

**OLD diagram:** (see orchestrator.md) ends `succeeded --> [*]`, `failed --> running: rerun`

**NEW diagram:**

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> running: startRun
  running --> degraded: ConfidenceEngine
  running --> awaiting_approval: minutes_validate done
  running --> cancelling: cancel
  cancelling --> cancelled: fence+cleanup
  awaiting_approval --> succeeded: moat_commit
  awaiting_approval --> running: regenerate_minutes
  awaiting_approval --> cancelled: cancel
  awaiting_approval --> failed: draft_expired
  running --> failed
  degraded --> awaiting_approval
  degraded --> failed
  failed --> running: rerun_unsealed
  succeeded --> superseded: new_run_after_seal
  cancelled --> [*]
  superseded --> [*]
  succeeded --> [*]
```

**Normative transitions added:**

| From | To | Trigger |
|------|----|---------|
| * | `cancelled` | `POST .../cancel` (ADR-0017) |
| `succeeded` | `superseded` | New run started for same meeting after seal (ADR-0010/0019) |
| `awaiting_approval` | `running` | Regenerate minutes (same transcript) |
| `awaiting_approval` | `failed` | Moat draft TTL expire without approve |

---

# G. Confidence Engine (`orchestrator.md` §17)

**OLD:** “Minutes fallback draft → degraded; allow mint with UI banner”

**NEW:** “Minutes fallback draft → degraded; allow mint **only if** mint body carries `degraded=1` + codes (ADR-0016); FE requires ack checkbox before Approve.”

---

# H. Stage Graph (`orchestrator.md` §2 + `pipelines.md`)

## H.1 `transcript_reconstruct`

**OLD requires (implied):** diarized ASR / segments.

**NEW requires:** prior transcript inputs **and**, when present, `speaker_overrides`.

**NEW produces:** `transcript_ir` (unchanged).

## H.2 `brain_index`

**NEW behaviour:**

- `document_id = mtg_{sha256(tenant|product|run_id|transcript_content_hash)[0:32]}`  
- Produce `index_receipt` with `{document_id, transcript_content_hash, chunk_count, indexed_at}`  
- On replace: delete prior receipt’s document_id then index (ADR-0013)  
- Search chunk meta includes `run_id`, `transcript_content_hash`

## H.3 `moat_mint`

**NEW:** Reads `minutes_draft` from StorageManager; sets body hashes + degraded fields; **does not** trust model-supplied markdown when orchestrator ON (ADR-0011).

## H.4 Compensation stage (logical)

Introduce logical stage / recovery action `brain_unindex` (not user-visible in happy path): consumes prior `index_receipt`; produces tombstone receipt or clears pointer. Required before re-index after transcript invalidation.

---

# I. Artifacts (`artifacts.md`)

## I.1 `minutes_committed`

**OLD contract:** immutable version; files kind=minutes.

**NEW meta (required when orchestrator ON):**

```json
{
  "sealed_transcript_hash": "sha256:…",
  "sealed_run_id": "run_…",
  "minutes_content_hash": "sha256:…",
  "degraded": "0",
  "degraded_codes": "",
  "draft_id": "…"
}
```

## I.2 `speaker_overrides`

**OLD:** FE/API patch → reconstruct refine.

**NEW:** Artifact key in registry; content_hash of overrides JSON; **invalidated** when `diarize_merge` invalidated (ADR-0015). Keying remains label map for v1; cluster/time-range keys = P1.

## I.3 `index_receipt`

**OLD:** `document_id, chunk_count`

**NEW:** `document_id, transcript_content_hash, chunk_count, indexed_at` — document_id per ADR-0013.

## I.4 GC

**OLD:** GC only failed runs; succeeded keep raw forever.

**NEW:** Quotas (ADR-0020) admit uploads. Optional `SHINRAI_MEETINGS_RAW_RETENTION_DAYS` may delete `raw_audio` after succeeded (P1 ops). GC still refuses if `minutes_committed` references run. Orphan tmp cleanup via reconciler (ADR-0012).

---

# J. Data model (`data-model.md`)

## J.1 `meeting_runs.status` CHECK

**OLD:**
```sql
'pending','running','succeeded','failed','degraded','awaiting_approval'
```

**NEW:**
```sql
'pending','running','succeeded','failed','degraded','awaiting_approval','cancelled','superseded'
```

## J.2 `meeting_stages` columns

**OLD:** attempt, artifact_hashes, …

**NEW:** add:

```sql
generation INTEGER NOT NULL DEFAULT 0,
job_id TEXT,
```

`generation` increments on each attempt start, cancel, and recovery interrupt (ADR-0017).  
`job_id` = stage attempt UUID sent to ASR.

## J.3 Authority note

**NEW subsection after DDL:**

> When `SHINRAI_MEETINGS_ORCHESTRATOR=1`, `meeting_runs`/`meeting_stages`/`meeting_artifacts` + blobs are authoritative. Legacy `files` rows are a **compat projection** updated after stage commit (ADR-0012). FE must not treat `files.meta.status` as pipeline truth.

## J.4 Active run constraint

**NEW:** Application-enforced (not SQLite CHECK): at most one non-terminal active run per `(tenant, product, meeting_id)` where status ∈ `{pending,running,degraded,awaiting_approval,cancelling}` (ADR-0019).

---

# K. APIs (`apis.md`)

## K.1 `POST .../audio`

**OLD:** Concurrency: Enqueues job; Idempotency same key+hash → existing.

**NEW additions:**

| | |
|---|---|
| **Active run** | If another active run exists → **409** `active_run_exists` `{ run_id }` unless `?supersede=1` (cancel then start) (ADR-0019) |
| **Quota** | Over tenant/disk reserve → **507** `quota_exceeded` / `disk_reserve` (ADR-0020) |
| **Idempotency** | unchanged |
| **FE** | Must persist returned `run_id`; `recordings[0]` forbidden when orchestrator ON |

## K.2 `POST .../runs/:run_id/rerun`

**OLD errors:** 409 busy; 400; 422 confirm.

**NEW errors:** also **409** `run_sealed` if verbatim `from_stage` and `minutes_committed` exists (ADR-0010).

## K.3 `POST .../runs/:run_id/mint`

**OLD:** Explicit mint → draft_id.

**NEW:**

- Server reads `minutes_draft` blob; builds moat body with `run_id`, `transcript_content_hash`, `minutes_content_hash`, `degraded`, `degraded_codes` (ADR-0011/0016).  
- Optional client-supplied `minutes_md` must match draft hash or **422** `content_hash_mismatch`.  
- **200** `{ draft_id, minutes_content_hash, degraded }`.

## K.4 `POST .../runs/:run_id/cancel` (**NEW**)

| | |
|---|---|
| **Effect** | Run → cancelling → cancelled; bump generation; best-effort ASR cancel |
| **200** | `{ run_id, status: "cancelled" }` |
| **409** | already terminal |

## K.5 `PATCH .../speakers`

**NEW note:** Writing overrides creates/replaces `speaker_overrides` artifact and enqueues `transcript_reconstruct`. Overrides **do not survive** diarize/ASR verbatim rerun (ADR-0015).

## K.6 Generate response

**NEW fields:** `minutes_content_hash`, `transcript_content_hash`, `degraded`, `degraded_codes`, `run_id` (required when orchestrator ON).

## K.7 Error table

**NEW codes:**

| Code | HTTP |
|------|------|
| active_run_exists | 409 |
| run_sealed | 409 |
| content_hash_mismatch | 422 |
| quota_exceeded | 507 |
| disk_reserve | 507 |

## K.8 ASR sidecar

**OLD additive:** `num_speakers_hint`, `request_id`

**NEW additive:** `job_id`, `generation`; response must echo them. Optional `POST /v1/cancel` `{ job_id }` (ADR-0017).

## K.9 Approve path

Unchanged route `POST /agent/approve`. Executor gains gates in ADR-0011 (not a new HTTP verb).

---

# L. IRs (`irs.md`)

## L.1 MeetingIR pointers

**NEW required pointers when orchestrator ON after mint/commit:**

- `sealed_transcript_hash`  
- `minutes_draft_hash`  
- `minutes_committed_hash` (after commit)  
- `degraded` / `degraded_codes`  
- `index_receipt` ref  

## L.2 Speaker overrides

Remain external artifact; MeetingIR may point to `speaker_overrides` hash. No S1 stability guarantee across diarize versions.

---

# M. Layers (`layers.md`) — authority note

**NEW (Layer: Persistence / Compat):** Under orchestrator ON, Core-BE Persistence layer owns `meeting_*`; Files layer is projection adapter. Approval layer mint admission applies hash gates before insertDraft.

---

# N. Operations (`operations.md`)

## N.1 Deployment

**NEW:** `core-be` Meetings orchestrator: **replicas = 1** (ADR-0018). Optional `meeting_orchestrator.lock`.

## N.2 Quotas

**NEW env:** `SHINRAI_MEETINGS_QUOTA_BYTES_PER_TENANT`, `SHINRAI_MEETINGS_QUOTA_ACTIVE_RUNS_PER_TENANT`, `SHINRAI_MEETINGS_DISK_RESERVE_BYTES` (ADR-0020).

## N.3 Tests (add)

| Test | Asserts |
|------|---------|
| Post-seal ASR rerun | 409 run_sealed |
| Mint paraphrase | 422 content_hash_mismatch |
| Orphan mint no run | reject at executor |
| Crash mid dual-produce | no succeeded without full set |
| Diarize rerun | speaker_overrides cleared |
| Degraded approve | meta degraded=1 |
| Restart mid-ASR | late response ignored |
| Second upload | 409 active_run_exists |
| Over quota | 507 |

---

# O. Affected summary (quick index)

| Area | Amendments |
|------|------------|
| Diagrams | State machine (§F); optional write-order sequence in ops |
| Schemas | run status; stage generation/job_id |
| APIs | audio 409/507; rerun run_sealed; mint hashes; cancel; ASR fields |
| State machines | cancelled, superseded, regenerate, expire |
| Artifacts | minutes_committed meta; overrides lifecycle; index_receipt |
| IRs | MeetingIR seal/degraded pointers |
| Replay | seal block; generation fence |
| Orchestration | Checkpoint atomic; Invalidation brain+overrides; Recovery fence; cardinality |

---

# P. Explicit non-changes (compatibility)

- Frozen `ApprovalActionKind` union — **unchanged**.  
- ASR never writes GBrain — **unchanged**.  
- Edu⟂Corp header product — **unchanged**.  
- Factory orchestrator code sharing — **OPEN** (C15); Meetings may fork kernel; no P0 requirement to unify.  
- Kernel language TS vs Python — **OPEN** (C6); amendments are language-agnostic.  
- Embedding-keyed speakers — **P1**, not P0.  
- Full durable lease queue — **deferred**; cardinality constraint closes BUG-09 without new abstraction.
