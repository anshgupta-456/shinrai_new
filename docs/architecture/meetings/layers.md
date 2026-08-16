---
title: Meetings — Layered Architecture
tags: [meetings, architecture, layers]
status: normative
date: 2026-08-02
---

# Part I — Layered Architecture

Parent: [Meetings System Architecture](index.md).

Layers are **ownership boundaries**, not process boundaries. A Docker service may span layers; a module must not violate layer direction (Presentation → API → Orchestration → …; Platform is cross-cutting).

```mermaid
flowchart TB
  subgraph Presentation
    FE[MeetingsView · MeetingAudio · SyncedTranscriptPanel]
  end
  subgraph API
    R[meetingsRouter · run/rerun APIs]
  end
  subgraph Orchestration
    O[MeetingOrchestrator · StageGraph · ArtifactBus · Replay]
  end
  subgraph Processing
    P[normalize · VAD · reconstruct · validate]
  end
  subgraph Inference
    I[ASRProvider · SpeakerProvider · MinutesProvider · EmbedProvider]
  end
  subgraph Knowledge
    K[KnowledgeIR · GBrain index/search]
  end
  subgraph Approval
    A[mint · approvals · executor]
  end
  subgraph Persistence
    S[StorageManager · SQLite · blobs]
  end
  subgraph Infrastructure
    Infra[Docker · models · GPU/CPU]
  end
  subgraph Platform
    Plat[auth · ns · moat · product · CORS]
  end
  FE --> R --> O
  O --> P
  O --> I
  O --> K
  O --> A
  O --> S
  I --> Infra
  S --> Infra
  R --> Plat
  A --> Plat
```

---

## 1. Presentation Layer

| Attribute | Specification |
|-----------|----------------|
| **Purpose** | Operator cockpit for Corporate meetings — capture, review, approve |
| **Ownership** | Frontend team · path `frontend/src/components/meetings/` |
| **Components** | `page.tsx`, `MeetingsView`, `MeetingAudio`, `SyncedTranscriptPanel`, `RecordingPlayer`, `meetingTemplates`, ApprovalCard integration, AssistantDock |
| **Dependencies** | API Layer only (`coreClient`); never calls ASR or genius directly |
| **Responsibilities** | MediaRecorder; file picker; poll run/files; render TranscriptIR; show stage state; hanko approve; locale chrome |
| **Must not** | Infer pipeline completion from local heuristics once M3 lands; persist secrets; write blobs |
| **Failure** | Network errors surfaced inline; 401 → session clear; ASR failure shown from server stage status |
| **Scaling** | Browser-local; one active recording per tab |
| **Security** | Bearer in memory; product header; Corporate guard |
| **Concurrency** | Single upload at a time per meeting in UI; disable Generate while generating |

**Normative UI contract (M3+):** workflow steps bind to `MeetingRun.stages[]`. Until M3, legacy poll of `files` remains allowed but marked **deprecated**.

---

## 2. API Layer

| Attribute | Specification |
|-----------|----------------|
| **Purpose** | Authenticated HTTP surface for meetings |
| **Ownership** | Core-BE · `BE/src/routes/meetings.ts` (+ future `meetingsRun.ts`) |
| **Components** | Existing audio + minutes routes; normative additions in [APIs](apis.md) |
| **Dependencies** | Platform (auth/ns); Orchestration; Persistence |
| **Responsibilities** | Validate upload size/ext; mint `run_id`; return 202; expose run status; accept rerun; never run ASR inline on request thread beyond enqueue |
| **Failure** | 400/415/404/503 mapped per [APIs](apis.md); never 500 with stack to client |
| **Scaling** | Stateless BE replicas OK if job lease is in SQLite/blob (single-writer caveat) |
| **Security** | `requireAuth` + `productOf`; `Cache-Control: no-store` |
| **Idempotency** | Upload accepts optional `Idempotency-Key` / `client_upload_id` (M2+) |

---

## 3. Orchestration Layer

| Attribute | Specification |
|-----------|----------------|
| **Purpose** | Declared, replayable execution of the meeting stage graph |
| **Ownership** | `projects/shinrai/meetings/kernel/` (new; Factory-kernel analogue) |
| **Components** | MeetingOrchestrator, StageGraph, ExecutionEngine, DependencyResolver, ReplayEngine, CheckpointManager, InvalidationEngine, RecoveryEngine, RetryEngine, StateManager, TraceRecorder, MetricsCollector, ProgressEngine, ValidationEngine, ConfidenceEngine, EventBus |
| **Dependencies** | Processing, Inference (via providers), Knowledge, Approval, Persistence |
| **Must not** | Import whisper/ffmpeg implementations; import FE; call Google Calendar |
| **Failure** | Stage failure → run `failed` or `degraded` per ConfidenceEngine; never half-commit minutes |
| **Scaling** | One active heavy stage per run; global ASR concurrency = provider pool size (default 1) |
| **Security** | Stages receive only ScopedBus; tenant/product injected at run creation, not from stage code |

Detailed component contracts: [Part II](orchestrator.md).

---

## 4. Inference Layer

| Attribute | Specification |
|-----------|----------------|
| **Purpose** | Pluggable model backends behind stable interfaces |
| **Ownership** | Platform ML + Meetings kernel adapters |
| **Components** | `ASRProvider`, `SpeakerProvider`, `EmbeddingProvider`, `UnderstandingProvider`, `MinutesProvider`, `SearchProvider` (facade over GBrain), ProviderRegistry |
| **Dependencies** | Infrastructure (model mounts, ports) |
| **Responsibilities** | Translate IR/audio → provider I/O; report model id + version into provenance |
| **Failure** | Provider errors mapped to stage errors with retryable flag |
| **Scaling** | Registry enforces max concurrent calls per provider |
| **Security** | Providers receive temp paths or byte handles; no ambient network |

**Why providers exist:** swapping kotoba → another local Whisper must not change StageSpecs or MeetingIR. Binding stages to concrete classes recreates today’s hard-coded sidecar coupling.

---

## 5. Processing Layer

| Attribute | Specification |
|-----------|----------------|
| **Purpose** | Deterministic transforms on AudioIR / TranscriptIR |
| **Ownership** | Meetings kernel + FFmpeg/VAD utilities |
| **Components** | Audio normalize, optional denoise/VAD, diarization merge, transcript reconstruct, transcript validate, chunk formatter |
| **Dependencies** | Persistence for blob I/O; Inference only when a processing stage *invokes* a provider (ASR) — merge itself is deterministic |
| **Failure** | Invalid audio → fail stage; empty transcript → fail closed before minutes |
| **CPU/GPU** | CPU-only for this layer’s pure transforms |
| **Security** | No egress; subprocess ffmpeg with allowlisted args |

---

## 6. Knowledge Layer

| Attribute | Specification |
|-----------|----------------|
| **Purpose** | Structured understanding + retrieval integration |
| **Ownership** | Meetings kernel (KnowledgeIR) + Core-BE GBrain client |
| **Components** | Optional understanding stage; indexing pipeline; search facade |
| **Dependencies** | EmbeddingProvider / GBrain; Minutes may consume KnowledgeIR |
| **Failure** | Index fail-soft (transcript kept); understanding fail → skip, minutes from transcript only |
| **Security** | Index only into Corporate GBrain ns |

---

## 7. Approval Layer

| Attribute | Specification |
|-----------|----------------|
| **Purpose** | Human commit gate for minutes |
| **Ownership** | Moat + Hermes + Core-BE approvals |
| **Components** | `meeting_minutes_writeback` mint; approvals table; `POST /agent/approve`; `executeMeetingMinutesWriteback` |
| **Dependencies** | Platform moat secret; Persistence for draft + minutes row |
| **Must not** | Auto-approve; re-sign tokens; widen frozen union |
| **Failure** | Expired draft → re-mint; verify fail → 409/403; no executor side effect |
| **Security** | Token never on FE wire; draft_id only |

---

## 8. Persistence Layer

| Attribute | Specification |
|-----------|----------------|
| **Purpose** | Durable runs, stages, artifacts, blobs, legacy files |
| **Ownership** | Core-BE StorageManager |
| **Components** | SQLite ns DB; blob store; artifact registry; optional trace store |
| **Dependencies** | Infrastructure disk |
| **Failure** | Disk full → fail closed; WAL busy → retry with timeout |
| **Scaling** | Single-writer SQLite; short transactions |
| **Security** | Path traversal guards; ns open required |
| **Backup** | Included in campus restic / sqlite-consistent-backup |

Schemas: [Part VI](data-model.md).

---

## 9. Infrastructure Layer

| Attribute | Specification |
|-----------|----------------|
| **Purpose** | Process, network, model mounts |
| **Ownership** | Ops · `deploy/product`, `asr/docker-compose.yml`, llm-stack |
| **Components** | `shinrai-asr`, `core-be`, `gbrain`, `llm-genius`, embed, rerank, hermes runtime |
| **Failure** | ASR down → uploads 202 then stage fail; genius down → minutes fallback/503 policy |
| **Scaling** | Vertical on WS; ASR lock = 1 unless provider pool expanded |
| **Security** | Models RO mounts; loopback binds where applicable |

---

## 10. Platform Layer (cross-cutting)

| Attribute | Specification |
|-----------|----------------|
| **Purpose** | Auth, product, ns, moat, CORS, rate limits |
| **Ownership** | Core platform |
| **Components** | `requireAuth`, `openNs`, moat verify, product header, JWT `auth_version` |
| **Dependencies** | None on Meetings kernel |
| **Meetings must** | Never invent a second auth path; never pass product in body |

---

## Layer interaction rules (normative)

1. **Downward only** for control (Presentation→…→Persistence).  
2. **Events** may bubble upward via EventBus for UI progress (Orchestration → API → Presentation).  
3. **No lateral smuggling** — Processing must not call Approval; Knowledge must not write minutes files.  
4. **Providers are the only Inference entry** — Processing stages that need ASR call `ASRProvider`, not HTTP URLs hardcoded (URL lives in provider config).

Next: [Part II — Orchestrator & Engines](orchestrator.md).
