---
title: Meetings Architecture Review — Missing Components
tags: [meetings, architecture-review, gaps]
status: review
date: 2026-08-02
authority: architecture-review
---

# Architecture Review — Missing Components

**Subject:** SHINRAI Meetings System Architecture (`docs/architecture/meetings/`)  
**Reviewer role:** Principal Software Architect  
**Scope:** Gap analysis only. No redesign of existing sections. No praise.

**Assumption:** Implemented by ~100 engineers over ~5 years across on-prem client appliances.

---

# Critical Missing Components

---

### C1. Durable work queue + worker lease protocol

| | |
|---|---|
| **Severity** | Critical |
| **Why missing** | Spec mentions “queue” and leaves multi-replica lease **OPEN**; no `meeting_jobs` schema, visibility timeout, worker_id, heartbeat, or reclaim algorithm. |
| **Why it matters** | ASR is 30+ minutes. Process death without leases causes double ASR, double GBrain index, or stuck `running` forever. |
| **Problems** | Stampede under load; split-brain on two BE replicas; no fair multi-tenant scheduling. |
| **Recommendation** | Normative job table: `job_id, run_id, stage, lease_owner, lease_until, attempts, payload_hash`. Worker heartbeat every N seconds; reclaim when lease expires. Single-writer SQLite OK initially; document appliance = one worker process. |
| **Breaking change?** | No (additive) |
| **Priority** | P0 — before orchestrator flag default ON |
| **Complexity** | M |

---

### C2. Per-stage timeout + heartbeat (not only ASR 30 min)

| | |
|---|---|
| **Severity** | Critical |
| **Why missing** | Pipelines cite ASR timeout; normalize/index/minutes/ffmpeg lack a unified StageSpec `timeout_ms` + liveness heartbeat. |
| **Why it matters** | Hung ffmpeg or genius call holds run `running` indefinitely; RecoveryEngine only runs on boot. |
| **Problems** | Silent stalls; false “still processing” UX; resource leak. |
| **Recommendation** | Every StageSpec declares `timeout_ms` and optional `heartbeat_interval_ms`. ExecutionEngine kills/aborts on timeout; marks `error_code=stage_timeout`. |
| **Breaking change?** | No |
| **Priority** | P0 |
| **Complexity** | S–M |

---

### C3. Cancellation architecture (cooperative cancel)

| | |
|---|---|
| **Severity** | Critical |
| **Why missing** | No `POST .../cancel`, no `AbortSignal` / cancel token through providers, no ASR cancel semantics. |
| **Why it matters** | Operators upload wrong file; 3-hour ASR cannot be stopped; GPU/CPU waste. |
| **Problems** | No cost control; support burden; appliance thermal/load issues. |
| **Recommendation** | Run status `cancelling|cancelled`. Propagate cancel to ASRProvider (HTTP cancel or sidecar job abort). Discard partial artifacts; do not leave half-indexed GBrain docs. |
| **Breaking change?** | No (additive API) |
| **Priority** | P0 |
| **Complexity** | M (ASR sidecar must grow cancel) |

---

### C4. Side-effect transaction / outbox / compensation

| | |
|---|---|
| **Severity** | Critical |
| **Why missing** | Checkpoint covers SQLite stage rows; **GBrain `/index`**, blob writes, and approvals are not in one transaction. No outbox, no compensating `delete_document`. |
| **Why it matters** | Crash after index before checkpoint → orphan GBrain docs. Rerun ASR → stale index unless replace is guaranteed. |
| **Problems** | Search returns obsolete transcript; TRUST citations wrong; hard to GC. |
| **Recommendation** | Document **at-least-once** stage semantics + idempotent providers. For GBrain: always `replace_document(document_id)` with stable id derived from `run_id`+artifact version. Outbox table for index ops; worker drains outbox. Compensation stage `brain_unindex` on invalidate. |
| **Breaking change?** | Possibly if document_id scheme changes |
| **Priority** | P0 |
| **Complexity** | M–L |

---

### C5. Concurrent rerun / mutate locking

| | |
|---|---|
| **Severity** | Critical |
| **Why missing** | `409 run busy` mentioned once; no lock model for concurrent Generate, Rerun, Mint, Speaker PATCH. |
| **Why it matters** | Two operators / tabs can race mint + rerun ASR. |
| **Problems** | Minutes for wrong transcript; double drafts; corrupted MeetingIR. |
| **Recommendation** | Optimistic concurrency: `run.version` / `etag` on all mutating APIs. Exclusive lease while stage executes. |
| **Breaking change?** | No if etag additive |
| **Priority** | P0 |
| **Complexity** | M |

---

### C6. Kernel language / package ownership left OPEN

| | |
|---|---|
| **Severity** | Critical |
| **Why missing** | Spec explicitly leaves TS vs Python **OPEN**. |
| **Why it matters** | 100 engineers will fork implementations; Factory already Python — dual kernels diverge. |
| **Problems** | Duplicate bugs; no shared StageSpec library; hiring/onboarding confusion. |
| **Recommendation** | **ADR before coding:** either (A) TS-only Meetings kernel with no Factory code share, or (B) extract language-agnostic StageSpec JSON + thin runtimes. Record decision; remove OPEN. |
| **Breaking change?** | Decision delay is the break; late flip is L |
| **Priority** | P0 (governance) |
| **Complexity** | S decision / L if wrong |

---

### C7. Configuration & feature-flag matrix (typed)

| | |
|---|---|
| **Severity** | Critical |
| **Why missing** | Flags named ad hoc (`ORCHESTRATOR`, `AUTO_MINT`, `DENOISE`); no config schema, defaults, precedence (env vs product.env vs file), or per-tenant overrides. |
| **Why it matters** | Five-year sprawl of env vars; client appliances misconfigured silently. |
| **Problems** | Undebuggable behavioural drift across sites. |
| **Recommendation** | `MeetingsConfig` typed object + JSON Schema; single loader; doctor validates. Feature flags listed with default, owner, sunset date. |
| **Breaking change?** | No |
| **Priority** | P0 |
| **Complexity** | M |

---

### C8. Admission control / quotas / disk watermarks

| | |
|---|---|
| **Severity** | Critical |
| **Why missing** | Backpressure “OPEN threshold”; no per-tenant concurrent runs, max queued hours of audio, or disk free % gate. |
| **Why it matters** | One tenant can fill appliance disk with 250 MiB × N uploads. |
| **Problems** | DoS of shared WS/appliance; backup failure. |
| **Recommendation** | Quotas: max concurrent runs/tenant, max queued bytes, reject at 90% disk with `507 insufficient_storage`. |
| **Breaking change?** | No |
| **Priority** | P0 |
| **Complexity** | M |

---

### C9. GBrain invalidation on transcript supersession

| | |
|---|---|
| **Severity** | Critical |
| **Why missing** | Invalidation Engine marks artifacts stale; does not specify brain delete/replace on ASR rerun. |
| **Why it matters** | Search is a product surface; stale chunks violate TRUST. |
| **Problems** | Wrong citations after rerun. |
| **Recommendation** | Normative: `document_id = f(run_id, transcript_version)`; on invalidate, delete or replace prior doc before new index. |
| **Breaking change?** | Yes if current document_id = transcript file_id only |
| **Priority** | P0 |
| **Complexity** | M |

---

### C10. Exactly-once / at-least-once semantics document

| | |
|---|---|
| **Severity** | Critical |
| **Why missing** | Moat CAS is one-shot; stages/providers lack delivery semantics. |
| **Why it matters** | Implementers will assume exactly-once and under-build idempotency. |
| **Problems** | Duplicate minutes drafts; duplicate index churn. |
| **Recommendation** | Normative statement: **stages are at-least-once**; providers **must be idempotent** keyed by `(run_id, stage, attempt)` or content hash. |
| **Breaking change?** | No |
| **Priority** | P0 |
| **Complexity** | S (spec) / M (impl) |

---

### C11. RBAC inside Corporate product

| | |
|---|---|
| **Severity** | Critical (enterprise) |
| **Why missing** | Auth = JWT + product header only; any Corporate user can mint/approve/rerun any meeting in tenant. |
| **Why it matters** | Japanese enterprises require role separation (recorder vs approver vs admin). |
| **Problems** | Compliance failure; insider risk. |
| **Recommendation** | Capability checks: `meetings:upload`, `meetings:rerun`, `meetings:approve`, `meetings:export`. Wire to membership/roles without widening moat union. |
| **Breaking change?** | Behavioural yes for open tenants |
| **Priority** | P0 for GA client; P1 for internal WS |
| **Complexity** | L (platform) |

---

### C12. Encryption / key management for blobs at rest

| | |
|---|---|
| **Severity** | Critical (compliance) |
| **Why missing** | “Disk encryption = deploy concern” — no Meetings-level requirement, key rotation, or sealed audio. |
| **Why it matters** | Meeting audio is high-sensitivity PII; client RFPs ask for app-level crypto. |
| **Problems** | Failed security reviews; shared disk leakage. |
| **Recommendation** | At minimum: normative dependency on volume encryption + backup encryption. Target: per-tenant data key wrapping for `meetings/` blob tree; document rotation. |
| **Breaking change?** | Yes if encrypting existing blobs |
| **Priority** | P0 for GA |
| **Complexity** | L |

---

### C13. Legal hold / retention override

| | |
|---|---|
| **Severity** | Critical (compliance) |
| **Why missing** | GC “30d failed runs”; no legal hold flag blocking GC/delete. |
| **Why it matters** | Litigation / labour disputes freeze meeting records. |
| **Problems** | Accidental GC of evidence. |
| **Recommendation** | `retention_hold` on meeting_id/run; GC and export delete APIs must check hold. |
| **Breaking change?** | No |
| **Priority** | P0 for GA |
| **Complexity** | M |

---

### C14. Disaster recovery RPO/RTO + restore drill for meetings blobs

| | |
|---|---|
| **Severity** | Critical |
| **Why missing** | Points at restic; no Meetings-specific RPO/RTO, blob+DB consistency check, or restore verification of `run_id` integrity. |
| **Why it matters** | Wipe lesson (2026-06-10) — meetings blobs are large and easy to omit from restore tests. |
| **Problems** | “Backup green” but transcripts unrestorable. |
| **Recommendation** | RPO ≤ 24h, RTO ≤ 4h (example); monthly restore drill that replays one MeetingIR + audio; doctor check. |
| **Breaking change?** | No |
| **Priority** | P0 |
| **Complexity** | M |

---

### C15. Shared vs forked orchestrator vs Factory (governance)

| | |
|---|---|
| **Severity** | Critical (5-year) |
| **Why missing** | “Same pattern as Factory” but no decision: shared kernel package vs copy-paste. |
| **Why it matters** | Two orchestrators will drift (invalidation bugs fixed in one only). |
| **Problems** | Double maintenance; inconsistent semantics. |
| **Recommendation** | ADR: extract `shinrai_orchestrator_core` (graph+bus+rerun) **or** explicitly accept divergence with quarterly sync checklist. |
| **Breaking change?** | No if decided early |
| **Priority** | P0 |
| **Complexity** | L if shared |

---

# Important Missing Components

---

### I1. Capability registry (separate from Provider registry)

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Providers expose `health()` only; no capability discovery (`supports_diarize`, `max_duration_s`, `languages[]`, `streaming`). |
| **Impact** | FE/orchestrator cannot degrade gracefully when ASR lacks diarization models. |
| **Recommendation** | `CapabilityDescriptor` published by sidecars; orchestrator selects stages from capabilities. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | M |

---

### I2. IR / artifact schema evolution policy

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Mentions additive vs v2; no compatibility matrix, dual-read windows, or CI contract tests. |
| **Impact** | Rolling appliance upgrades break FE/BE skew. |
| **Recommendation** | VERSIONING.md: N-1 read support; consumer-driven contract tests in CI. |
| **Breaking?** | Process only |
| **Priority** | P1 |
| **Complexity** | M |

---

### I3. Event sourcing / durable audit log (beyond traces)

| | |
|---|---|
| **Severity** | Important |
| **Reason** | EventBus is in-process; `meeting_traces` are operational, not an immutable audit stream. |
| **Impact** | Cannot reconstruct “who approved what when” under forensic requirements beyond approvals table. |
| **Recommendation** | Append-only `meeting_audit_events` (actor, action, run_id, hash); WORM or signed chain optional. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | M |

---

### I4. Dead-letter queue (DLQ) for poison runs

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Failed runs exist; no DLQ, operator triage API, or auto-park after N attempts. |
| **Impact** | Retry loops; support cannot classify permanent failures. |
| **Recommendation** | After max attempts → `dead_lettered`; API list + reason codes. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | S–M |

---

### I5. Resumable / chunked upload protocol

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Single raw body ≤250 MiB; no tus/multipart resume. |
| **Impact** | Flaky WAN / large QTA fails mid-upload; user restarts. |
| **Recommendation** | Optional tus or chunked PUT with assemble stage; keep simple POST for small files. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | L |

---

### I6. Malware / content scanning gate

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Extension allowlist only; no AV/clamav stage for uploaded containers. |
| **Impact** | Malicious media as upload vector on appliance. |
| **Recommendation** | Optional `content_scan` stage before normalize; fail-closed on positive. |
| **Breaking?** | No |
| **Priority** | P1 for GA |
| **Complexity** | M |

---

### I7. PII detection / redaction pipeline

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Privacy = no cloud; no classification of personal data inside transcripts. |
| **Impact** | Exports and Brain search expose PII without controls. |
| **Recommendation** | Optional Knowledge/privacy stage tagging PII spans; redacted export mode. |
| **Breaking?** | No |
| **Priority** | P1–P2 |
| **Complexity** | L |

---

### I8. Model provenance pin + rollback

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Provenance fields exist; no pin file, checksum of GGUF/CT2 dirs, or rollback procedure. |
| **Impact** | Silent model directory updates change WER/minutes quality. |
| **Recommendation** | `models.lock.json` with hashes; doctor verifies; eval gate on unlock. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | M |

---

### I9. GPU / genius admission control shared with product

| | |
|---|---|
| **Severity** | Important |
| **Reason** | “Serialise minutes per tenant” — no shared scheduler with chat/Factory. |
| **Impact** | Meetings minutes starve Assistant or vice versa on one GPU. |
| **Recommendation** | Platform GPU admission queue with priority classes; Meetings documents class. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | L (platform) |

---

### I10. SSE / push progress (normative alternative to poll)

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Progress EventBus internal; FE still polls; no SSE contract. |
| **Impact** | 2.5s poll scales poorly with many operators; laggy UX. |
| **Recommendation** | `GET /runs/:id/events` SSE; poll remains fallback. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | M |

---

### I11. Soft-delete / tombstone model

| | |
|---|---|
| **Severity** | Important |
| **Reason** | No delete meeting/run API semantics; GC only. |
| **Impact** | Operators cannot remove mistaken uploads; GDPR-style erasure undefined. |
| **Recommendation** | Soft-delete + tombstone; hard-delete after grace; Brain unindex. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | M |

---

### I12. Multi-recording / append recording model

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Future lists merge; as-built one primary; no artifact model for `recordings[]`. |
| **Impact** | Real meetings have multiple takes; engineers will hack meta. |
| **Recommendation** | Early IR: `recordings: AudioRef[]` + optional merge stage; UI selects primary. |
| **Breaking?** | Yes if deferred then bolted on |
| **Priority** | P1 |
| **Complexity** | M–L |

---

### I13. Meeting entity table (first-class Meeting)

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Meeting is “logical only”; queries are file scans / calendar joins. |
| **Impact** | 5-year analytics, permissions, retention binds awkwardly to calendar ids. |
| **Recommendation** | `meetings` table: meeting_id PK, calendar_event_id nullable, title, holds, owners. |
| **Breaking?** | No if additive |
| **Priority** | P1 |
| **Complexity** | M |

---

### I14. Idempotency store specification

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Idempotency-Key mentioned; no TTL store schema or hash comparison rules. |
| **Impact** | Inconsistent replay of POST audio across replicas. |
| **Recommendation** | `idempotency_keys(tenant, key, request_hash, response_ref, expires_at)`. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | S |

---

### I15. Clock / monotonic time authority

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Moat TTL 15m, leases, durations — no clock skew / NTP dependency stated. |
| **Impact** | Expired drafts “early” or leases never reclaim on wrong clocks. |
| **Recommendation** | Use DB server time; document NTP requirement for appliances. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | S |

---

### I16. Health aggregation / dependency readiness

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Per-service health exists; no Meetings composite readiness (`asr+genius+gbrain+disk`). |
| **Impact** | FE starts upload when ASR down → guaranteed fail. |
| **Recommendation** | `GET /agent/meetings/health` degraded modes; disable Generate when genius down. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | S |

---

### I17. Eval / regression harness ownership in CI

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Golden tests listed; no path, CI job, baseline artifact store, or flaky policy. |
| **Impact** | Flag flips without measurable gate. |
| **Recommendation** | `projects/shinrai/meetings/eval/` + CI required checks; baselines in git-lfs or WS cache. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | M |

---

### I18. Plugin loading / versioning for providers

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Interfaces exist; no discovery, semver, or sandbox for third-party providers. |
| **Impact** | “Swap Whisper” becomes edit-core, not plugin. |
| **Recommendation** | Provider manifest YAML + version; registry load at boot; compatibility test. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | M |

---

### I19. Caching architecture (playback, MeetingIR, FE)

| | |
|---|---|
| **Severity** | Important |
| **Reason** | MP3 cache mentioned; no cache keys, invalidation on rerun, or ETag for transcript GET. |
| **Impact** | Stale audio/transcript in browser after rerun. |
| **Recommendation** | ETag = content_hash; purge playback cache when raw_audio changes. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | S |

---

### I20. Compensation for auto-mint / chat side effects

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Legacy `postTurn` creates chats; orchestrated mint path doesn’t specify chat lifecycle. |
| **Impact** | Chat spam; orphan chats; confused Assistant history. |
| **Recommendation** | Prefer explicit mint API; if chat used, document chat_id = `minutes-{run_id}` and GC policy. |
| **Breaking?** | Behavioural for FE |
| **Priority** | P1 |
| **Complexity** | S |

---

### I21. Cross-document consistency program

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Authority table exists; no sync process when `pipelines/meetings.md` drifts. |
| **Impact** | Engineers implement from wrong doc. |
| **Recommendation** | CI link-check + “normative vs as-built” banner tests; quarterly sync owner. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | S |

---

### I22. Architecture Decision Records for Meetings

| | |
|---|---|
| **Severity** | Important |
| **Reason** | References platform ADRs; no Meetings ADR series (language, queue, encryption, RBAC). |
| **Impact** | Decisions buried in chat; relitigated yearly. |
| **Recommendation** | `docs/adr/001x-meetings-*.md` for each P0 OPEN. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | S |

---

### I23. Streaming / incremental IR contract (pre-need)

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Future streaming listed; no partial TranscriptIR versioning rules now. |
| **Impact** | When live ASR lands, forces breaking IR rewrite. |
| **Recommendation** | Reserve `transcript_ir` partial flag + monotonic `revision` now (additive). |
| **Breaking?** | Avoided if done early |
| **Priority** | P1 |
| **Complexity** | S |

---

### I24. Rate-limit enforcement architecture

| | |
|---|---|
| **Severity** | Important |
| **Reason** | “Recommend 10/min” — no middleware, storage, or 429 contract. |
| **Impact** | Abuse / accidental loops. |
| **Recommendation** | Platform rate limiter keyed by tenant+route; document 429 body. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | M |

---

### I25. Blob integrity scrubber

| | |
|---|---|
| **Severity** | Important |
| **Reason** | content_hash at write; no periodic verify / bitrot detection. |
| **Impact** | Silent corruption until replay fails. |
| **Recommendation** | Cron job verify sha256 vs registry; quarantine mismatches. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | M |

---

### I26. SLO / error budget definition

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Latency budgets exist; no availability SLO or error budget for meetings. |
| **Impact** | No release freeze criteria when ASR flaky. |
| **Recommendation** | e.g. 99% runs succeed within budget monthly; tie to flag rollout. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | S |

---

### I27. Developer experience: local fake providers

| | |
|---|---|
| **Severity** | Important |
| **Reason** | No `NullASRProvider` / fixture provider for Mac thin-dev without GPU/ASR. |
| **Impact** | Engineers cannot run orchestrator unit/integration locally; ship untested. |
| **Recommendation** | Deterministic fake providers + checked-in tiny WAV; `MEETINGS_PROVIDERS=fake`. |
| **Breaking?** | No |
| **Priority** | P1 |
| **Complexity** | M |

---

### I28. Hierarchical summarization stage (underspecified)

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Marked normative M4 in ops but absent from stage graph table. |
| **Impact** | Long meetings remain truncated or ad hoc. |
| **Recommendation** | Add StageSpec `transcript_compact` between validate and minutes; declare artifacts. |
| **Breaking?** | No if optional |
| **Priority** | P1 |
| **Complexity** | M |

---

### I29. Index pagination / continuation tokens

| | |
|---|---|
| **Severity** | Important |
| **Reason** | “Paginate” mentioned; no API between BE and GBrain for multi-batch index. |
| **Impact** | Long meetings silently capped at 400 chunks. |
| **Recommendation** | Loop replace/append contract; receipt lists all batch ids. |
| **Breaking?** | Depends on GBrain API |
| **Priority** | P1 |
| **Complexity** | M |

---

### I30. Moat draft expiry vs long review UX

| | |
|---|---|
| **Severity** | Important |
| **Reason** | Re-mint noted; no FE/API flow for expiry, refresh, or extend. |
| **Impact** | Approve fails after 15m; users lose context. |
| **Recommendation** | `draft_expires_at` in run view; one-click re-mint; optional longer TTL for minutes kind via ADR. |
| **Breaking?** | TTL change needs ADR |
| **Priority** | P1 |
| **Complexity** | S |

---

# Nice-to-Have Components

---

### N1. Full event-sourced orchestrator journal

| | |
|---|---|
| **Severity** | Nice-to-have |
| **Reason** | Checkpoints suffice for v1; event sourcing would enable time-travel debug. |
| **Impact** | Harder deep debugging without it. |
| **Recommendation** | Optional later; don’t block GA. |
| **Breaking?** | No |
| **Priority** | P3 |
| **Complexity** | L |

---

### N2. Distributed execution across nodes

| | |
|---|---|
| **Severity** | Nice-to-have |
| **Reason** | Appliance is single WS; multi-node ASR farm not required yet. |
| **Impact** | Limits horizontal scale. |
| **Recommendation** | Keep interfaces lease-ready (C1); defer mesh. |
| **Breaking?** | No |
| **Priority** | P3 |
| **Complexity** | L |

---

### N3. Chaos engineering suite (normative)

| | |
|---|---|
| **Severity** | Nice-to-have |
| **Reason** | Chaos listed under tests; no schedule or fault injection framework. |
| **Impact** | Rare failure modes found in production. |
| **Recommendation** | Quarterly chaos day: kill ASR mid-job, fill disk, delay genius. |
| **Breaking?** | No |
| **Priority** | P2 |
| **Complexity** | M |

---

### N4. Meeting analytics warehouse

| | |
|---|---|
| **Severity** | Nice-to-have |
| **Reason** | Future analytics; no OLAP path. |
| **Impact** | Ad hoc SQL on SQLite will not scale. |
| **Recommendation** | Export aggregates job; keep offline. |
| **Breaking?** | No |
| **Priority** | P3 |
| **Complexity** | M |

---

### N5. Dual-language segment tagging (IR v1.1)

| | |
|---|---|
| **Severity** | Nice-to-have |
| **Reason** | Future multi-language; can wait if revision field reserved (I23). |
| **Impact** | Code-switching meetings imperfect. |
| **Recommendation** | After streaming IR revision. |
| **Breaking?** | No if additive |
| **Priority** | P2 |
| **Complexity** | M |

---

### N6. Webhook outbound to client ITSM

| | |
|---|---|
| **Severity** | Nice-to-have |
| **Reason** | Enterprises want “minutes committed” → Jira/ServiceNow (on-prem). |
| **Impact** | Manual copy. |
| **Recommendation** | Optional signed webhook provider; moat already done. |
| **Breaking?** | No |
| **Priority** | P3 |
| **Complexity** | M |

---

### N7. UI accessibility / offline PWA for cockpit

| | |
|---|---|
| **Severity** | Nice-to-have |
| **Reason** | Architecture is backend-heavy; a11y not specified. |
| **Impact** | Enterprise a11y audits fail. |
| **Recommendation** | FE design-system ownership; not blocking kernel. |
| **Breaking?** | No |
| **Priority** | P2 |
| **Complexity** | M |

---

### N8. Cost accounting / resource metering

| | |
|---|---|
| **Severity** | Nice-to-have |
| **Reason** | No CPU-seconds / GPU-seconds per tenant. |
| **Impact** | Hard to charge or capacity-plan multi-tenant appliance. |
| **Recommendation** | Meter from stage durations; export metrics. |
| **Breaking?** | No |
| **Priority** | P2 |
| **Complexity** | M |

---

### N9. Formal verification of stage graph acyclicity in CI

| | |
|---|---|
| **Severity** | Nice-to-have |
| **Reason** | Graph assumed DAG; no CI assert. |
| **Impact** | Accidental cycle if stages added carelessly. |
| **Recommendation** | Unit test already implied — make CI required. |
| **Breaking?** | No |
| **Priority** | P2 |
| **Complexity** | S |

---

### N10. Blue/green ASR model directory swap

| | |
|---|---|
| **Severity** | Nice-to-have |
| **Reason** | Model pin (I8) helps; no hot swap without downtime. |
| **Impact** | Maintenance windows. |
| **Recommendation** | Side-by-side model dirs + provider config switch. |
| **Breaking?** | No |
| **Priority** | P3 |
| **Complexity** | M |

---

# Summary Matrix (P0 only)

| ID | Topic | Breaking? | Complexity |
|----|-------|-----------|------------|
| C1 | Durable queue + leases | No | M |
| C2 | Stage timeouts + heartbeat | No | S–M |
| C3 | Cancellation | No | M |
| C4 | Outbox / compensation / idempotent index | Maybe | M–L |
| C5 | Concurrency locks / etag | No | M |
| C6 | Kernel language ADR | Delay is costly | S/L |
| C7 | Typed config + flags | No | M |
| C8 | Admission / quotas / disk | No | M |
| C9 | GBrain invalidation | Maybe | M |
| C10 | Delivery semantics | No | S/M |
| C11 | RBAC | Behavioural | L |
| C12 | Encryption/KMS | Yes if retrofit | L |
| C13 | Legal hold | No | M |
| C14 | DR RPO/RTO drills | No | M |
| C15 | Shared vs forked orchestrator ADR | No | L |

---

# Review conclusion (gaps only)

The specification defines a credible Factory-style **target shape** (graph, bus, IRs, moat). It does **not** yet specify the **operating system** around that shape: durable leases, cancellation, side-effect atomicity, admission control, compliance holds, encryption, RBAC, and resolved ownership/language ADRs.

Those omissions are what will burn a 100-engineer, five-year program—not missing Mermaid diagrams.

**Required before implementation sprint 1:** resolve **C6** and **C15** (ADRs), then implement **C1–C5, C7–C10** in the kernel skeleton. Treat **C11–C14** as GA blockers for client appliances.
