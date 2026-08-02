---
title: Meetings — Observability, Performance, Security, Testing, Future
tags: [meetings, ops, security, testing]
status: normative
date: 2026-08-02
---

# Part VIII — Observability · Performance · Security · Testing · Future

Parent: [Meetings System Architecture](index.md).

---

## 1. Observability

### Logging

| Level | Allowed |
|-------|---------|
| INFO | run_id, stage, status, model id, durations — **no transcript/minutes body** |
| WARN | fail-soft index, diarization unavailable, fallback minutes |
| ERROR | stage failed, executor errors |

Redact: audio paths may log file_id only.

### Tracing

- Propagate `X-Request-Id` / `run_id` FE→BE→ASR.  
- TraceRecorder write-only spans per stage (ADR-0007 pattern).  
- Optional OTel export **FUTURE** — schema stable in `meeting_traces` first.

### Metrics (Prometheus names)

```
shinrai_meetings_runs_total{status,product}
shinrai_meetings_stage_duration_seconds{stage,status}
shinrai_meetings_asr_realtime_factor
shinrai_meetings_minutes_duration_seconds{degraded}
shinrai_meetings_pending_approvals
shinrai_meetings_upload_bytes
shinrai_meetings_rerun_total{from_stage}
```

### Dashboards / Alerts

| Alert | Condition |
|-------|-----------|
| ASR down | health fail 2m |
| Queue depth | pending ASR stages > 5 |
| Minutes P95 | > 180s |
| Fallback rate | > 20% / 1h |
| Failed runs | > 3 / 15m |

### Run / replay history

UI lists `meeting_runs` + stage table; replay shows `rerun_plan` audit in traces.

### Deployment cardinality (P0)

Meetings orchestrator workers: **replicas = 1** per Core DB path ([ADR-0018](../../adr/0018-meetings-orchestrator-cardinality.md)). Optional `meeting_orchestrator.lock`. Multi-replica stage execution forbidden until a lease ADR.

### Quotas (P0)

| Env | Default intent |
|-----|----------------|
| `SHINRAI_MEETINGS_QUOTA_BYTES_PER_TENANT` | e.g. 50 GiB |
| `SHINRAI_MEETINGS_QUOTA_ACTIVE_RUNS_PER_TENANT` | e.g. 3 |
| `SHINRAI_MEETINGS_DISK_RESERVE_BYTES` | e.g. 5 GiB free watermark |

Over quota → **507** at upload ([ADR-0020](../../adr/0020-meetings-tenant-disk-quotas.md)).

---

## 2. Performance budgets

| Budget | Target | Notes |
|--------|--------|-------|
| Upload ACK | ≤ 2s @ 50MB | exclude client uplink |
| Normalize | ≤ 60s / hour audio | ffmpeg |
| ASR RTF | ≤ 0.5× | 60 min → ≤ 30 min |
| Index | ≤ 60s / 400 chunks | paginate beyond |
| Minutes | P95 ≤ 120s | ≤20k chars |
| FE poll | ≤ 100ms server | |

### Memory

| Component | Peak |
|-----------|------|
| ASR sidecar | 2–4 GB |
| BE upload | ≤ 250 MB (stream M2 goal) |
| Genius | llm-stack governed |

### GPU

Minutes only (+ embed/rerank). ASR/diarization **CPU only**.

### CPU

ASR saturates 1 job; queue others. Diarization threads = `SHINRAI_DIAR_THREADS` (default 2).

### Concurrency / backpressure

```mermaid
flowchart LR
  Upload --> Queue
  Queue --> Worker
  Worker --> ASRLock
  ASRLock --> Stages
```

When queue > N: API returns 202 with `queued=true`; FE shows position. Reject new uploads only if disk watermark critical (**OPEN** threshold).

### Large meetings

- Transcript in blob (not meta).  
- Hierarchical summarize before minutes if `full_text` > 20k (**normative M4**): deterministic chunk summaries then genius — or truncate with explicit degraded flag (as-built). Prefer hierarchical when orchestrator flag on.

---

## 3. Security model

| Concern | Control |
|---------|---------|
| Authentication | JWT + auth_version |
| Authorization | product header; Corporate UI |
| Tenant isolation | openNs; blob paths |
| Product isolation | ADR-0005 |
| Blob security | no world-readable; process UID |
| Transcript privacy | no cloud; log redaction |
| Minutes privacy | moat before durable commit |
| Approval security | HMAC verify; CAS; no token to FE |
| Encryption | disk encryption at rest = deploy concern; TLS at edge |
| Audit | approvals table + meeting_traces + commit meta |

---

## 4. Privacy model

- Tenant audio never leaves on-prem boundary.  
- GBrain embeddings stay in ns SQLite.  
- Operator approve = explicit consent to persist minutes.  
- Speaker enrollment (**FUTURE**) requires separate consent artifact.

---

## 5. Testing strategy

| Class | Scope |
|-------|-------|
| Unit | stage_graph, invalidation, bus enforcement, IR schemas, formatTranscript |
| Golden | JA/EN WAV → TranscriptIR fixture; QTA path |
| Replay | post-seal ASR rerun → 409 `run_sealed`; unsealed ASR rerun → new transcript hash; `minutes_committed` unchanged on prior sealed run |
| Stress | 3h cap; 5 concurrent uploads queued |
| Recovery | kill BE mid-ASR → run failed; rerun works |
| Chaos | ASR 503 injected → retry then fail |
| Performance | RTF benchmarks on WS |
| Security | foreign tenant 404; product mismatch; unsigned approve |
| Acceptance | browser smoke Corporate meetings e2e |
| Moat | byte-parity mint/verify for meeting_minutes_writeback |

**Gate for flag default=1:** golden parity + bus tests + moat mutation suite green.

---

## 6. Deployment diagram

```mermaid
flowchart TB
  subgraph shinrai-net
    FE[core-fe]
    BE[core-be]
    ASR[shinrai-asr]
    GB[gbrain]
  end
  subgraph llm-stack-net
    GEN[llm-genius]
    EMB[embed]
    RR[rerank]
  end
  RT[hermes :8801]
  FE --> BE
  BE --> ASR
  BE --> GB
  BE --> GEN
  FE --> RT
  RT --> BE
  GB --> EMB
  GB --> RR
```

---

## 7. Future architecture (compatibility-preserving)

| Capability | Approach | Constraint |
|------------|----------|------------|
| Live / streaming ASR | New stage `asr_stream`; partial TranscriptIR versions | Batch path remains default |
| Streaming minutes | Incremental KnowledgeIR; mint still one-shot | No auto-commit |
| Voice identification | SpeakerProvider + enrolled ECAPA embeddings | Consent artifact |
| Calendar intelligence | Prep brief from calendar+GBrain before meeting | Moat for outbound |
| Org knowledge graph | GBrain graph lane (env-gated) | ns isolation |
| Cross-meeting memory | episodic memory per tenant | Edu⟂Corp |
| Semantic search | existing GBrain + source_kind filter | |
| Meeting analytics | read-only aggregates | no egress |
| Compliance exports | MeetingIR + blob tar | |
| Video meetings | Audio extract stage first | video decode local |
| Multi-language meetings | per-segment language tag in TranscriptIR v1.1 | |

**Backward compatibility rule:** new capabilities = new optional stages or IR additive fields. Existing clients ignore unknown JSON keys.

---

## 8. Normative implementation checklist

- [ ] `meetings/kernel` stage_graph + artifacts + orchestrator  
- [ ] Provider interfaces + HTTP ASR + genius minutes adapters  
- [ ] SQLite tables migration  
- [ ] Blob transcript dual-read  
- [ ] Flag `SHINRAI_MEETINGS_ORCHESTRATOR`  
- [ ] Run/rerun APIs  
- [ ] FE binds workflow to run stages  
- [ ] Metrics + redacted logs  
- [ ] Golden + replay + moat tests  
- [ ] Eval gate then default flag on  

---

## 9. Document authority

| Doc | Role |
|-----|------|
| **This specification (`architecture/meetings/`)** | **Normative SSoT** |
| `pipelines/meetings.md` | Operational/API audit of as-built |
| `pipelines/meetings-workflow.md` | Operator narrative |
| `architecture/meetings.md` | Short pointer (legacy single-file) |

Conflicts: **this tree wins**. Update as-built companions after code lands.

---

*End of SHINRAI Meetings System Architecture — Engineering Specification.*
