---
title: Meetings — Orchestrator and Engines
tags: [meetings, orchestrator, stage-graph, providers]
status: normative
date: 2026-08-02
---

# Part II — Meeting Orchestrator and Engines

Parent: [Meetings System Architecture](index.md).  
Pattern authority: [Engineering Orchestration](../../pipelines/engineering-orchestration.md) (Factory kernel).

Orchestration is **kernel-level and dependency-free of model implementations**. The API, eval harness, and FE can plan a rerun without importing whisper.

```mermaid
flowchart LR
  SG[stage_graph<br/>StageSpec · order · invalidation · rerun_plan]
  AB[artifacts<br/>ArtifactBus · ScopedBus · codecs]
  OR[orchestrator<br/>MeetingOrchestrator]
  TR[trace<br/>TraceRecorder write-only]
  ST[stage adapters]
  PR[ProviderRegistry]

  SG --> OR
  AB --> OR
  OR --> ST
  OR --> TR
  ST --> AB
  ST --> PR
```

---

## 1. MeetingOrchestrator

### Responsibilities

- Create `MeetingRun` for `(tenant, product, meeting_id)`.  
- Seed ArtifactBus with intake artifacts (`raw_audio`, calendar binding).  
- Execute stages in `execution_order(graph)`.  
- Apply RetryEngine per StageSpec.  
- Persist checkpoints via CheckpointManager.  
- Emit progress events and metrics.  
- On demand: compute `rerun_plan(stage)` and execute ReplayEngine.

### Why it exists

A long function cannot (1) prove dependencies, (2) rerun one stage with computed staleness, (3) bound repairs. Factory proved this; Meetings inherits it.

### Interface (normative TypeScript sketch)

```typescript
interface MeetingOrchestrator {
  startRun(ctx: RunContext, seed: SeedArtifacts): Promise<MeetingRun>;
  resumeRun(runId: string): Promise<MeetingRun>;
  rerun(runId: string, fromStage: StageId, opts?: RerunOpts): Promise<RerunPlan>;
  getRun(runId: string): Promise<MeetingRunView>;
}
```

### Inputs / Outputs

| Direction | Artifact / type |
|-----------|-----------------|
| In | `RunContext{tenant_id,product,meeting_id,locale,flags}`, seed audio |
| Out | Updated bus + `MeetingRun` status + traces |

### Failure modes

| Mode | Behaviour |
|------|-----------|
| Stage `failed` non-retryable | Run → `failed`; stop |
| Stage `failed` retryable | RetryEngine; then fail |
| Stage `degraded` | ConfidenceEngine may continue (e.g. diarization unavailable) |
| Process crash mid-run | RecoveryEngine marks in-flight stage failed on boot; operator resumes/reruns |

### Extensibility

New StageSpec rows only — no orchestrator fork per feature.

---

## 2. Stage Graph

### Responsibilities

Declare artifact vocabulary, StageSpecs (`requires`, `produces`, `retryable`, `uses_model`, `optional`), `execution_order`, `invalidation_set`, `rerun_plan`.

### Normative stage list

| Stage ID | requires | produces | retryable | uses_model | optional |
|----------|----------|----------|-----------|------------|----------|
| `calendar_bind` | — | `calendar_context` | no | no | no |
| `audio_ingest` | — | `raw_audio` | no | no | no |
| `audio_normalize` | `raw_audio` | `normalized_audio`, `audio_ir` | yes | no | no |
| `audio_enhance` | `normalized_audio` | `enhanced_audio` | yes | yes* | **yes** |
| `vad_segment` | `normalized_audio`\|`enhanced_audio` | `speech_regions` | yes | yes* | **yes** |
| `asr_transcribe` | audio + optional regions | `asr_result` | yes | yes | no |
| `diarize_merge` | `asr_result` | `diarized_segments` | yes | yes | no |
| `transcript_reconstruct` | `diarized_segments` | `transcript_ir` | no | no | no |
| `transcript_validate` | `transcript_ir` | `transcript_ir` (refined) | no | no | no |
| `brain_index` | `transcript_ir` | `index_receipt` | yes | yes | no |
| `meeting_understand` | `transcript_ir` | `knowledge_ir` | yes | yes | **yes** |
| `minutes_generate` | `transcript_ir`, optional `knowledge_ir` | `minutes_draft` | yes | yes | no |
| `minutes_validate` | `minutes_draft` | `minutes_draft` (refined) | no | no | no |
| `moat_mint` | `minutes_draft` | `approval_draft_ref` | no | no | no† |
| `moat_commit` | `approval_draft_ref` | `minutes_committed` | no | no | no† |

\*Enhance/VAD use local ML providers, still on-prem.  
†Mint/commit are **operator-gated**: orchestrator may stop after `minutes_validate` and wait for explicit mint/approve API (normative M3+). Legacy auto-mint remains behind `SHINRAI_MEETINGS_AUTO_MINT=1` for FE parity during strangler.

### Originates vs refines

Same Factory helper semantics: a stage that both requires and produces `transcript_ir` **refines** it (e.g. validate). Rerun of a refiner does not delete the key; invalidation still marks downstream consumers stale.

---

## 3. Execution Engine

### Responsibilities

Walk `execution_order`; for each stage: build ScopedBus → invoke Stage → record StageOutcome → checkpoint.

### StageOutcome

```typescript
type StageOutcome =
  | { status: "succeeded"; produces: ArtifactKey[] }
  | { status: "skipped"; reason: "optional_disabled" | "upstream_degraded" }
  | { status: "failed"; error_code: string; retryable: boolean; message: string }
  | { status: "degraded"; error_code: string; continues: boolean };
```

### Failure

Unhandled exception → `failed` retryable=false unless Stage declares mapping.

---

## 4. Artifact Bus

### Responsibilities

In-memory **cache** of artifact keys → values/refs, rebuilt from `meeting_artifacts` after crash. Durability is the registry + blobs via atomic stage commit ([ADR-0014](../../adr/0014-meetings-atomic-stage-commit.md)). **ScopedBus** exposes only declared requires/produces.

### Enforcement

| Violation | Result |
|-----------|--------|
| `get` undeclared key | raise `ArtifactAccessError` |
| `set` undeclared key | raise `ArtifactAccessError` |
| Missing required key at stage start | raise `MissingArtifactError` — do not run stage |

### Why

Comments are not dependencies. Factory’s bus is the precedent; Meetings copies the contract.

Full vocabulary: [Part V](artifacts.md).

---

## 5. Dependency Resolver

### Responsibilities

Given StageSpecs, compute:

- `execution_order()` — topological  
- `invalidation_set(stage)` — all transitive consumers of produced keys  
- `rerun_plan(stage)` — stages to re-execute + artifacts that become stale  

### Interface

```typescript
rerun_plan(from: StageId): {
  stages: StageId[];
  invalidate: ArtifactKey[];
  uses_model: boolean; // true if any stage uses_model
  estimated_cost_hint: "cpu" | "gpu" | "mixed";
}
```

FE **must** show this plan before operator confirms rerun (Factory UI doctrine).

---

## 6. Replay Engine

### Responsibilities

Reload artifact blobs by content hash for all `requires` of `from` stage; wipe invalidated keys; re-enter Execution Engine from `from`.

### Rules

1. Never mutate or delete `minutes_committed` — immutable archive.  
2. If run has `minutes_committed`, refuse `rerun`/`invalidate` for any stage in the verbatim chain  
   `{audio_*, asr_*, diarize_*, transcript_*, brain_index, knowledge_*}` with error `run_sealed` ([ADR-0010](../../adr/0010-meetings-post-commit-verbatim-immutability.md)).  
   Operator must `startRun` (new `run_id`), optionally seeding from prior `raw_audio` artifact ref; prior run → `superseded`.  
3. If required blob missing → fail with `checkpoint_incomplete`.  
4. Skip stage if `uses_model=false` and inputs hash unchanged **and** prior outcome succeeded (optional; default off).  
5. Late provider responses whose `job_id`/`generation` ≠ current stage attempt are discarded ([ADR-0017](../../adr/0017-meetings-asr-job-fencing.md)).

---

## 7. Checkpoint Manager

### Responsibilities

After each stage terminal outcome, perform **atomic produce-set commit** ([ADR-0014](../../adr/0014-meetings-atomic-stage-commit.md), [ADR-0012](../../adr/0012-meetings-dual-persistence-authority.md)):

1. Buffer all `produces` payloads.  
2. Write blobs to `*.tmp`; fsync.  
3. SQLite transaction: all `meeting_artifacts` rows for produces + `meeting_stages` status + MeetingIR pointer updates + optional traces.  
4. Commit.  
5. Promote tmp → final.  
6. Best-effort update `files` projection (never SoT when orchestrator ON).  

Stage may be marked `succeeded` **only** if every required produce key is durable. Partial flush ⇒ `failed` / `checkpoint_incomplete`.  
ArtifactBus is a **cache** rebuilt from `meeting_artifacts` after crash — not a durability plane.

### Checkpoint record

```json
{
  "run_id": "run_...",
  "stage": "asr_transcribe",
  "status": "succeeded",
  "attempt": 1,
  "artifact_hashes": { "asr_result": "sha256:..." },
  "model": { "provider": "faster_whisper", "name": "kotoba-whisper-v2.0-faster" },
  "started_at": "...",
  "finished_at": "..."
}
```

---

## 8. Invalidation Engine

1. Apply `invalidation_set` to bus + registry (`stale=true` or drop version pointer).  
2. **Never** delete `minutes_committed`.  
3. If invalidating `transcript_ir` (or upstream that forces a new transcript): enqueue **brain_unindex** compensation using prior `index_receipt.document_id` before allowing new `brain_index` success ([ADR-0013](../../adr/0013-meetings-gbrain-document-fencing.md)).  
4. If invalidating `diarize_merge` outputs: **also invalidate `speaker_overrides`** ([ADR-0015](../../adr/0015-meetings-speaker-override-invalidation.md)).  
5. If run is sealed (`minutes_committed` present): refuse verbatim invalidation ([ADR-0010](../../adr/0010-meetings-post-commit-verbatim-immutability.md)).

---

## 9. Recovery Engine

On BE boot / worker start:

1. Find runs `status=running` or `cancelling`.  
2. Increment `meeting_stages.generation` for the in-flight stage ([ADR-0017](../../adr/0017-meetings-asr-job-fencing.md)).  
3. Mark stage `failed` with `error_code=process_interrupted` (or `cancelled` if cancelling).  
4. Run → `failed` | `cancelled`.  
5. Best-effort ASR cancel for last known `job_id`.  
6. Reconciler: orphan tmp blobs; registry/blob mismatches; `files` projection repair ([ADR-0012](../../adr/0012-meetings-dual-persistence-authority.md)).  

**Hard constraint:** orchestrator worker cardinality = 1 per Core DB ([ADR-0018](../../adr/0018-meetings-orchestrator-cardinality.md)). Lease protocol remains **OPEN** for future HA; multi-replica Meetings workers are **forbidden** until a lease ADR lands.

**Why not auto-resume:** ASR may have completed externally; auto-resume without leases risks double index. Generation fencing discards late responses.

---

## 10. Parallel Scheduler

**v1 normative:** sequential stages; ASR provider concurrency = 1.  

**v2 (future, marked):** shard `asr_transcribe` by `speech_regions` with bounded pool; merge barrier before `diarize_merge` if diarization is global. Until then Parallel Scheduler is a no-op shim so call sites exist.

---

## 11. Retry Engine

| Policy field | Meaning |
|--------------|---------|
| `max_attempts` | From StageSpec (default 1) |
| `backoff_ms` | Exponential base 5s, cap 60s |
| `retryable` | From StageOutcome |

Non-retryable: validation errors, 415, empty transcript, moat verify fail.

---

## 12. State Manager

Owns `MeetingRun.status`: `pending | running | succeeded | failed | degraded | awaiting_approval | cancelled | superseded`.

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> running: startRun
  running --> degraded: ConfidenceEngine
  running --> awaiting_approval: minutes_validate done
  running --> cancelling: cancel
  cancelling --> cancelled: fence_cleanup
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

| From | To | Trigger |
|------|----|---------|
| * | `cancelled` | `POST .../cancel` ([ADR-0017](../../adr/0017-meetings-asr-job-fencing.md)) |
| `succeeded` | `superseded` | New run for same meeting after seal ([ADR-0010](../../adr/0010-meetings-post-commit-verbatim-immutability.md), [ADR-0019](../../adr/0019-meetings-active-run-policy.md)) |
| `awaiting_approval` | `running` | Regenerate minutes (same transcript) |
| `awaiting_approval` | `failed` | Moat draft TTL expire without approve |

---

## 13. Trace Recorder

Write-only (ADR-0007). Appends stage spans to `meeting_traces` / `trace.jsonl`. Orchestrator **never** reads traces for control flow.

---

## 14. Metrics Collector

Emits counters/histograms listed in [Part VIII](operations.md). Required labels: `stage`, `product`, `status`, `provider`.

---

## 15. Progress Engine

Maps stage index → percent for FE (`stage_i / N`). Emits EventBus `meeting.run.progress`.

---

## 16. Validation Engine

JSON Schema validation for AudioIR, TranscriptIR, MeetingIR, KnowledgeIR at stage boundaries. Fail-closed.

---

## 17. Confidence Engine

| Signal | Effect |
|--------|--------|
| `diarization=unavailable` | `degraded`; continue single-speaker |
| Minutes fallback draft | `degraded`; allow mint **only if** body carries `degraded=1` + codes ([ADR-0016](../../adr/0016-meetings-degraded-provenance.md)); FE requires ack before Approve |
| Index fail | `degraded`; continue |
| Empty transcript | `failed`; stop |

---

## 18. Event Bus

In-process events for API SSE/poll enrichment:

- `meeting.run.started|stage|progress|finished|failed`  
- `meeting.artifact.produced`  

No durable queue v1 (SQLite stages are source of truth).

---

## 19. Provider Registry

### Interfaces (normative)

```typescript
interface ASRProvider {
  id: string;
  transcribe(input: ASRRequest): Promise<ASRResult>;
  health(): Promise<ProviderHealth>;
}

interface SpeakerProvider {
  id: string;
  diarize(input: DiarizeRequest): Promise<DiarizeResult>;
}

interface MinutesProvider {
  id: string;
  generate(input: MinutesRequest): Promise<MinutesResult>;
}

interface EmbeddingProvider {
  id: string;
  // usually delegated to GBrain index path
}

interface UnderstandingProvider {
  id: string;
  extract(input: UnderstandingRequest): Promise<KnowledgeIR>;
}

interface StorageProvider {
  put(path: string, bytes: Uint8Array): Promise<BlobRef>;
  get(ref: BlobRef): Promise<Uint8Array>;
}

interface ApprovalProvider {
  mint(body: MinutesMintBody): Promise<DraftRef>; // hermes/moat path
}
```

### Default bindings (WS product)

| Interface | Implementation |
|-----------|----------------|
| ASRProvider | HTTP client → `shinrai-asr` (kotoba / faster-whisper) |
| SpeakerProvider | Same sidecar (`diarize=1`) or split later |
| MinutesProvider | `llmComplete` genius lane |
| EmbeddingProvider | GBrain `/index` |
| UnderstandingProvider | genius JSON (optional stage) |
| StorageProvider | `blobStore` |
| ApprovalProvider | Hermes mint tool + BE insertDraft |

### Swap rule

Changing Whisper implementation = new `ASRProvider` registration + eval gate. **No StageSpec edits** unless I/O schema changes (then bump IR version).

---

## 20. Storage Manager

Facade over SQLite + blobs used by CheckpointManager and Artifact Registry. See [Part VI](data-model.md).

---

## Package layout (normative)

```
projects/shinrai/meetings/
  kernel/
    stage_graph.py|.ts
    artifacts.py|.ts
    orchestrator.py|.ts
    trace.py|.ts
    providers/
      base.ts
      asr_http.ts
      minutes_genius.ts
    schemas/
      audio_ir.schema.json
      transcript_ir.schema.json
      meeting_ir.schema.json
      knowledge_ir.schema.json
  tests/
    test_stage_graph.*
    test_rerun_plan.*
    test_bus_enforcement.*
```

Language choice **OPEN**: prefer TypeScript colocated with BE for one deploy unit **or** Python kernel called via subprocess — decision gate: Founder/PM. Default recommendation: **TypeScript in BE** for Meetings (fewer processes); Factory stays Python. Interfaces above are language-agnostic.

Next: [Part III — Pipelines](pipelines.md).
