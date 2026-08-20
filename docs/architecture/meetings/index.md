---
title: Meetings System Architecture — Engineering Specification
tags:
  - meetings
  - architecture
  - engineering-specification
  - meeting-ir
  - orchestrator
status: normative
date: 2026-08-02
last_updated: 2026-08-02
authority: single-source-of-truth
---

# SHINRAI Meetings System Architecture

## Engineering Specification (Normative)

> **Producer:** SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社  
> **Document class:** System Architecture — Implementation Binding  
> **Status:** **NORMATIVE** — engineers implement from this document; unresolved items are marked `OPEN` with an owner decision gate  
> **SKU:** Corporate (`/corporate/meetings`)  
> **Doctrine parents:** Factory Architecture · Engineering Orchestration (ADR-0007) · GBrain · Files/Ingest · ADR-0004 (HMAC moat) · ADR-0005 (Edu⟂Corp)  
> **Companion operational docs (non-normative):** [SHINRAI Meet](../../meetings/SHINRAI-MEET.md) (GMeet companion / in-person) · [Workflow](../../pipelines/meetings-workflow.md) · [Pipeline reference](../../pipelines/meetings.md) · [ASR service](../../services/asr.md)

!!! danger "Binding platform invariants (inherited — not renegotiable here)"
    1. **100 % on-prem** — no cloud ASR, LLM, embed, rerank, diarization, or hosted storage on tenant audio/minutes.  
    2. **HMAC moat before commit** — `meeting_minutes_writeback` ∈ frozen 10-member union; executor never re-signs.  
    3. **Edu⟂Corp** — every artifact ns-gated `(tenant_id, product)`; product from header/context, never body.  
    4. **Sidecar purity** — ASR never writes GBrain; Core-BE owns brain writes (same doctrine as ingest).  
    5. **Fail-closed** — wrong minutes / silent empty / unsigned commit are defects, not UX preferences.  
    6. **Strangler evolution** — evolve in place behind `SHINRAI_MEETINGS_ORCHESTRATOR`; do not scrap the cockpit, moat, or ASR contract.

!!! abstract "Document map"
    | Part | File | Contents |
    |------|------|----------|
    | **0** | this page | Executive summary · Vision · Problem · Philosophy · Principles · **Full audit** · Keep/Modify/Remove/Replace/Introduce · Migration · Risk · Success |
    | **I** | [Layered Architecture](layers.md) | Ten layers — purpose, ownership, failure, scale, security |
    | **II** | [Orchestrator & Engines](orchestrator.md) | MeetingOrchestrator · Stage Graph · Artifact Bus · Replay · Checkpoint · Providers |
    | **III** | [Pipelines](pipelines.md) | Every pipeline stage — I/O, retry, replay, CPU/GPU, metrics |
    | **IV** | [Intermediate Representations](irs.md) | AudioIR · TranscriptIR · MeetingIR · KnowledgeIR |
    | **V** | [Artifact System](artifacts.md) | Full artifact vocabulary · contracts · GC · retention |
    | **VI** | [Data Model & Storage](data-model.md) | Schemas · SQLite · blobs · indexes · backup |
    | **VII** | [APIs](apis.md) | Normative HTTP contracts · idempotency · authz |
    | **VIII** | [Observability · Performance · Security · Testing · Future](operations.md) | Budgets · tests · live/streaming roadmap |
    | **P0** | [P0 Resolutions](P0-RESOLUTIONS.md) · [Normative Amendments](NORMATIVE-AMENDMENTS-P0.md) | Review-board BUG-01…12 closed by ADR-0010…0020 |

---

## 0.1 Executive Summary

The Meetings subsystem turns **meeting audio** into **searchable, diarized transcripts**, **structured bilingual minutes**, and **moat-committed records** for Japanese-enterprise Corporate SKU deployments.

**As-built (2026-08-02)** is a **working linear pipeline** without a declared orchestrator: upload → fire-and-forget ASR job → SQLite `files` rows → fail-soft GBrain index → genius minutes preview → Hermes mint → hanko approve → `kind: minutes`. It is **on-prem correct** and **moat correct**. It is **not** Factory-parity: no stage graph, no artifact bus, no computed invalidation, no durable run identity, no replay, transcript capped in JSON meta (800 segments).

**Normative target** is a **strangler** of that path behind `SHINRAI_MEETINGS_ORCHESTRATOR=1`, reusing Factory’s three-module kernel pattern:

| Factory module | Meetings analogue | Authority |
|----------------|-------------------|-----------|
| `stage_graph.py` | `meetings/kernel/stage_graph` | *What depends on what* |
| `artifacts.py` | `meetings/kernel/artifacts` | *What a stage may touch* |
| `orchestrator.py` | `meetings/kernel/orchestrator` | *When stages run / skip / retry / abort* |
| Engineering Trace | `meetings/kernel/trace` | *Write-only explicability* |

**Trust thesis for Meetings** (Factory’s “needs_clarify over wrong CAD” analogue):

> **ASR owns verbatim. Diarization owns speaker labels. Genius owns prose synthesis. The human owns commit. The kernel is deterministic and fail-closed between those authorities.**

Nothing semantic lands as durable truth without moat approval. Nothing verbatim is invented by the minutes model — `[TBD]` is mandatory when evidence is absent.

---

## 0.2 Vision

A Corporate operator opens `/corporate/meetings`, binds a calendar event (or `adhoc-workspace`), captures or uploads audio, and obtains:

1. A **replayable run** (`run_id`) with stage-level truth visible in the UI.  
2. A **versioned TranscriptIR** persisted as a content-addressed blob (not truncated JSON meta).  
3. **GBrain** chunks with time/speaker provenance for Assistant grounding.  
4. A **minutes draft** synthesised by the on-prem genius, then **minted** and **approved** via the existing HMAC moat.  
5. The ability to **rerun one stage** (e.g. ASR after model upgrade) and **compute** which artifacts go stale — the same contract Factory’s `rerun_plan` provides for CAD.

The architecture is **provider-pluggable**: Whisper implementations are `ASRProvider` plugins; swapping kotoba → another local engine must not change MeetingIR or the orchestrator.

---

## 0.3 Problem Statement

Enterprise meeting records must be **trustworthy under air-gap**:

| Requirement | As-built gap |
|-------------|--------------|
| Operator can answer “what stage failed?” | UI **infers** workflow from file presence; server has no `meeting_stages` |
| Operator can rerun ASR without re-upload | Must re-upload; no checkpoint reload |
| Long meetings (≫800 segments) | Segments truncated in `files.meta` |
| Lineage recording → transcript → minutes | No content hashes; no run id |
| Dual audio paths (meetings vs ingest) | Two implementations, different artifact shapes |
| Observability | Console logs only; no stage spans or counters |
| Model swap | Hard-coded ASR routes in sidecar |

Without a declared graph, every new capability (VAD, denoise, speaker enrollment, streaming) will accrete as nested `if` branches in `transcribeJob` — the failure mode Factory escaped via Engineering Orchestration.

---

## 0.4 Design Philosophy

Inherited from Factory / Files / GBrain, specialised for meetings:

1. **Strangler, not scrap** — keep routes, moat kind, FE cockpit, ASR HTTP contract; put the orchestrator behind a flag.  
2. **Artifacts are the only inter-stage channel** — stages do not read each other’s private state; `StageContext.notes` is never used for transcript geometry or minutes content.  
3. **Deterministic spine, semantic leaves** — FFmpeg, VAD, segment merge, chunking, moat verify = deterministic; minutes / optional understanding = genius only.  
4. **Estimate ≠ verdict** (Factory pattern) — e.g. operator speaker rename overrides are **not** ASR labels; store as a separate artifact key.  
5. **Sidecars stay pure** — ASR returns JSON; Node indexes GBrain (ingest doctrine clone).  
6. **CPU owns verbatim; GPU owns synthesis** — ASR/diarization never contend for the genius GPU in production doctrine.  
7. **Write-only traces** — the orchestrator records traces; it never reads traces to decide control flow (ADR-0007).  
8. **Frozen moat union** — minutes commit stays `meeting_minutes_writeback`; no new action kinds without platform ADR.

---

## 0.5 Architecture Principles (normative)

| ID | Principle | Normative consequence |
|----|-----------|----------------------|
| **MP-1** | On-prem only | `HF_HUB_OFFLINE=1` on ASR; local genius/embed/rerank only |
| **MP-2** | Artifact bus enforcement | Reading undeclared keys **raises**; writing undeclared keys **raises** |
| **MP-3** | Declared stage graph | Execution order and invalidation are **computed**, not comments |
| **MP-4** | Content-addressed artifacts | Every durable artifact has `sha256`; replay skips if hash matches |
| **MP-5** | Run identity | Every pipeline execution has `run_id`; UI and APIs key off it |
| **MP-6** | Moat is the only commit | Preview and draft ≠ committed; executor is sole writer of `kind: minutes` |
| **MP-7** | Namespace isolation | All tables and blobs keyed by `(tenant_id, product)` |
| **MP-8** | Provider abstraction | Stages call `ASRProvider` / `MinutesProvider` interfaces, not concrete model classes |
| **MP-9** | Fail-closed validation | Invalid TranscriptIR / MeetingIR aborts the stage; no silent coerce |
| **MP-10** | Bilingual construction | Minutes locale = UI locale; tool descriptions EN+JA |
| **MP-11** | Bounded retries | Per-stage `max_attempts` + backoff; no infinite loops |
| **MP-12** | Observability first-class | Every stage emits duration, status, model id; no stage without metrics |
| **MP-13** | Post-commit verbatim immutability | After `minutes_committed`, verbatim-chain stages must not rerun on same `run_id`; corrections require new `run_id` ([ADR-0010](../../adr/0010-meetings-post-commit-verbatim-immutability.md)) |
| **MP-14** | Mint byte-identity | Sealed `minutes_md` sha256 must equal `minutes_draft.content_hash`; server-authoritative mint preferred ([ADR-0011](../../adr/0011-meetings-mint-byte-identity.md)) |
| **MP-15** | Dual-persistence authority | When orchestrator ON, `meeting_*` + blobs are SoT; `files` is projection only ([ADR-0012](../../adr/0012-meetings-dual-persistence-authority.md)) |
| **MP-16** | External side-effect fencing | GBrain `document_id` fenced by transcript hash; unindex before index success ([ADR-0013](../../adr/0013-meetings-gbrain-document-fencing.md)) |
| **MP-17** | Atomic stage commit | Stage `succeeded` iff complete produce-set durable ([ADR-0014](../../adr/0014-meetings-atomic-stage-commit.md)) |
| **MP-18** | Single orchestrator writer | Meetings stage workers cardinality = 1 per Core DB until lease ADR ([ADR-0018](../../adr/0018-meetings-orchestrator-cardinality.md)) |

!!! note "P0 review-board closure"
    Critical bugs BUG-01…BUG-12 are closed by [ADR-0010…0020](../../adr/) + [P0-RESOLUTIONS](P0-RESOLUTIONS.md) + [NORMATIVE-AMENDMENTS-P0](NORMATIVE-AMENDMENTS-P0.md). Implement from those ADRs; do not re-open sealed verbatim reruns or agent mint without hash gates.

---

## 0.6 Current Architecture Audit

### 0.6.1 As-built topology

```mermaid
flowchart LR
  FE[MeetingsView / MeetingAudio] --> BE[core-be meetings.ts]
  BE --> BLOB[blobStore]
  BE --> SQL[(files SQLite)]
  BE --> ASR[shinrai-asr :8211]
  BE --> GB[gbrain :8210]
  BE --> GEN[llm-genius :8003]
  FE --> RT[hermes :8801]
  RT --> BE
  BE --> SQL
```

**Primary code authorities (verified):**

| Concern | Path |
|---------|------|
| Upload + `transcribeJob` | `projects/shinrai/BE/src/routes/meetings.ts` |
| Minutes synthesis | `projects/shinrai/BE/src/lib/meetingMinutes.ts` |
| Moat land | `projects/shinrai/BE/src/lib/recordExecutors.ts` |
| ASR | `projects/shinrai/asr/shinrai_asr/server.py` |
| Mint tool | `projects/shinrai/agents/shinrai/tools/meeting_minutes_writeback.py` |
| FE cockpit | `projects/shinrai/frontend/src/components/meetings/` |
| Dictation (parallel, not meetings) | `BE/src/routes/transcribe.ts` |
| Ingest audio (parallel) | `BE/src/routes/ingest.ts` |

### 0.6.2 Current strengths

1. **Hybrid doctrine is correct** — CPU ASR + GPU genius + HMAC moat matches AGENTS.md §2026-06-17.  
2. **On-prem ASR** — sherpa-onnx (non-gated) replaces HF-gated pyannote community-1.  
3. **Large upload path** — FE uses `agentApiBase()`; avoids Next rewrite ECONNRESET.  
4. **202 + poll** — correct async pattern for long ASR.  
5. **Moat byte-parity path** — mint → `insertDraft` → approve → executor.  
6. **Fail-soft minutes** — genius failure yields explicit fallback draft, not empty 200.  
7. **GBrain ownership** — sidecar never indexes.  
8. **Corporate product gate** — FE `useProductSegmentGuard("corporate")`.

### 0.6.3 Current weaknesses

1. **Monolithic job** — `transcribeJob` owns normalize-ish behaviour (inside ASR), ASR call, recording patch, transcript insert, and index — one function, no graph.  
2. **No `run_id`** — cannot correlate logs or replay.  
3. **Status in `files.meta`** — `transcribing|done|failed` only; no stage vocabulary.  
4. **Delete+reinsert** for status updates — race-prone under concurrent polls.  
5. **800-segment meta cap** — long meetings lose stored segments (GBrain may still get truncated chunk set).  
6. **UI-inferred pipeline** — “Summarize” marks done when transcript exists, not when minutes exist.  
7. **Generate auto-mints** — every Generate fires `postTurn`; no explicit “Submit for approval”.  
8. **Speaker labels session-only** — not an artifact.  
9. **Unbounded fire-and-forget** — concurrent uploads can stampede the single ASR lock.  
10. **No GET meeting/run API** — FE scans all files client-side.

### 0.6.4 Architectural debt

| Debt | Impact | Paydown |
|------|--------|---------|
| Files-as-records instead of run/artifact registry | No lineage | Part VI schemas |
| Dual audio implementations | Drift risk | Unify on Meeting orchestrator; ingest delegates |
| Hard-coded whisper routes | Swap cost | `ASRProvider` registry |
| Minutes template = prompt hint only | Weak structure | KnowledgeIR + validation |
| Missing `source_kind` on GBrain index | Filter/analytics gap | Indexing pipeline |

### 0.6.5 Operational debt

| Debt | Impact | Paydown |
|------|--------|---------|
| ASR not in product compose | Bring-up footgun | Document + optional compose profile |
| No queue for ASR | Tail latency under load | Job queue table + worker |
| No Prometheus metrics | Blind ops | Part VIII |
| Console-only errors | Weak RCA | Trace recorder |

### 0.6.6 Technical debt

| Item | Notes |
|------|-------|
| Stale ASR docstring (“pyannote community-1”) | Implementation is sherpa-onnx |
| `generateMeetingMinutes` comment says THROWS; catch returns fallback | Doc/impl mismatch |
| `num_speakers_hint` in docstring, not parsed | Wire or delete |
| `committed_at` expected by FE KPI; never written | Add on executor |

---

## 0.7 Existing Components

| Component | Keep? | Role |
|-----------|-------|------|
| `/corporate/meetings` FE | **Keep** | Cockpit |
| `POST .../audio` | **Keep** (extend) | Intake |
| `POST .../minutes/generate` | **Keep** (extend) | Preview |
| ASR `POST /transcribe` | **Keep** (extend optional fields) | Verbatim |
| `meeting_minutes_writeback` | **Keep** (frozen) | Moat mint |
| `executeMeetingMinutesWriteback` | **Keep** (extend meta) | Commit |
| GBrain index from meetings | **Modify** | Search |
| `transcribeJob` monolith | **Replace** behind flag | Orchestrated stages |
| Dictation `/agent/transcribe` | **Keep** (out of scope) | Composer voice |
| Ingest audio path | **Modify** (delegate long-term) | Files SKU |

---

## 0.8 Components To Keep (unchanged contracts)

- Frozen moat union member `meeting_minutes_writeback`.  
- Corporate-only UI guard.  
- ASR response shape `{ language, duration_s, model, diarization, speakers, text, segments[] }` — **additive only**.  
- HTTP 202 on audio upload; 200 on minutes generate.  
- Blob path `{tenant}/{product}/{file_id}{ext}`.  
- Playback `GET /agent/files/:id/audio` + ffmpeg MP3 cache.

---

## 0.9 Components To Modify

| Component | Change | Why |
|-----------|--------|-----|
| `meetings.ts` | Call orchestrator when flag on | Strangler |
| Transcript persistence | Blob `transcript_v1.json` + meta pointer | Scale |
| GBrain index | `source_kind`, time/speaker metadata | TRUST / search |
| Minutes executor | Write `committed_at`, `run_id`, `content_hash` | KPI + lineage |
| FE workflow bars | Drive from `GET .../run` | Server truth |
| Generate UX | Optional explicit mint step | Operator control |

---

## 0.10 Components To Remove

| Item | When | Why |
|------|------|-----|
| Inline 800-segment-only storage as sole transcript | After M1 | Insufficient |
| FE heuristic “Summarize=transcript exists” | After M3 | Misleading |
| Unbounded parallel `void transcribeJob` | After queue lands | Stampede |
| Stale pyannote docstring | Immediately | Accuracy |

---

## 0.11 Components To Replace

| As-built | Replacement | Pattern |
|----------|-------------|---------|
| `transcribeJob` sequential body | Meeting Orchestrator + StageSpecs | Factory orchestrator |
| Meta-only status | `meeting_runs` + `meeting_stages` | JobRecord analogue |
| Client-side file scan | Meeting/run APIs | Explicit query |

---

## 0.12 Components To Introduce (normative)

| Component | Part | Purpose |
|-----------|------|---------|
| MeetingOrchestrator | II | Schedule / skip / retry / abort stages |
| Stage Graph | II | Declared requires/produces |
| Execution Engine | II | Run stages in order |
| Artifact Bus + ScopedBus | II / V | Enforced channel |
| Dependency Resolver | II | Invalidation + rerun_plan |
| Replay Engine | II | Reload checkpoints |
| Checkpoint Manager | II | Persist stage outcomes |
| Artifact Registry | V / VI | Durable catalog |
| AudioIR / TranscriptIR / MeetingIR / KnowledgeIR | IV | Versioned IRs |
| Validation Engine | II | Schema fail-closed |
| Confidence Engine | II | Degraded vs failed |
| Metrics / Tracing / Event Bus | VIII | Ops |
| Provider Registry | II | Pluggable models |
| Storage Manager | VI | Blob + SQLite facade |

---

## 0.13 Migration Strategy

| Phase | Flag / gate | Deliverable | Rollback |
|-------|-------------|-------------|----------|
| **M0** | — | This specification (normative) | N/A |
| **M1** | always-on additive | Blob transcript + meta pointer; legacy read path | Keep inline meta reader |
| **M2** | `SHINRAI_MEETINGS_ORCHESTRATOR=0` default | Kernel + stages; parity tests vs legacy | Flag off |
| **M3** | flag opt-in on WS | `run` + `rerun` APIs; FE server stages | Flag off |
| **M4** | eval-gated | Optional VAD / denoise providers | Stage skip |
| **M5** | flag default `1` | Legacy `transcribeJob` deleted | Revert default |

**Cutover rule:** HTTP contracts for existing two POSTs remain byte-compatible for FE. New fields are additive. No downtime required; flag flip is the release unit.

---

## 0.14 Risk Analysis

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Orchestrator diverges from legacy ASR results | Med | High | Golden WAV parity suite before flag default |
| SQLite schema migration mid-flight | Med | Med | Additive tables first; dual-write M2–M3 |
| ASR queue starvation | Med | Med | Fair queue + timeout + operator cancel |
| Genius OOM under concurrent minutes | Low | High | Serialise minutes per tenant; reuse product genius budget |
| Moat TTL expiry during long review | Med | Low | Re-mint from `minutes_draft` blob without re-ASR |
| Blob GC deletes live audio | Low | High | GC only failed runs > 30d with no committed minutes |

---

## 0.15 Success Criteria

| ID | Criterion | Measurement |
|----|-----------|-------------|
| **SC-1** | Flag-on path produces identical moat commit semantics | Mutation tests A–G style for minutes |
| **SC-2** | Golden JA fixture ASR parity ≤ baseline WER delta | Eval harness |
| **SC-3** | Rerun ASR invalidates transcript+index+minutes_draft only | Unit test on `rerun_plan` |
| **SC-4** | 60-min JA meeting ASR P95 ≤ 30 min on WS CPU | Ops timer |
| **SC-5** | Minutes P95 ≤ 120 s for ≤20k-char transcript | Ops timer |
| **SC-6** | No cloud egress on tenant audio path | Network policy / doctor |
| **SC-7** | FE workflow matches server stage state | Browser smoke |
| **SC-8** | Transcript >800 segments survives | Blob round-trip test |

---

## 0.16 Layer diagram (preview)

```mermaid
flowchart TB
  L1[Presentation Layer — FE cockpit]
  L2[API Layer — meetings routes]
  L3[Orchestration Layer — MeetingOrchestrator]
  L4[Inference Layer — Providers ASR/Minutes/Embed]
  L5[Processing Layer — normalize VAD merge validate]
  L6[Knowledge Layer — KnowledgeIR GBrain]
  L7[Approval Layer — moat mint/approve]
  L8[Persistence Layer — runs artifacts blobs]
  L9[Infrastructure Layer — Docker networks models]
  L10[Platform Layer — auth ns moat product]

  L1 --> L2 --> L3
  L3 --> L5
  L3 --> L4
  L3 --> L6
  L3 --> L7
  L3 --> L8
  L4 --> L9
  L8 --> L9
  L2 --> L10
  L7 --> L10
```

Continue: [Part I — Layered Architecture](layers.md).
