---
title: Meetings Architecture — P0 Resolutions (Principal Architect)
tags: [meetings, architecture, p0, amendments]
status: normative
date: 2026-08-02
authority: principal-architect
closes: ARCHITECTURE-REVIEW-BOARD.md BUG-01..BUG-12
---

# Meetings P0 Resolutions

**Disposition:** Review Board **REJECT** gate is **CLOSED** for BUG-01…BUG-12 by ADR-0010…ADR-0020 + amendments below.  
**Scope:** Architectural amendments only — no redesign.  
**Binding ADRs:** [0010](../../adr/0010-meetings-post-commit-verbatim-immutability.md) … [0020](../../adr/0020-meetings-tenant-disk-quotas.md)  
**Detailed old/new patches:** [NORMATIVE-AMENDMENTS-P0.md](NORMATIVE-AMENDMENTS-P0.md)

---

## Disposition matrix

| Bug | Reviewer correct? | Decision | ADR | Notes |
|-----|-------------------|----------|-----|-------|
| BUG-01 | Yes | **ACCEPT** | [0010](../../adr/0010-meetings-post-commit-verbatim-immutability.md) | Sealed transcript hash; post-commit verbatim → new run |
| BUG-02 | Yes | **ACCEPT** | [0011](../../adr/0011-meetings-mint-byte-identity.md) | Server mint + hash gate |
| BUG-03 | Yes | **ACCEPT** | [0012](../../adr/0012-meetings-dual-persistence-authority.md) | Write order; files = projection |
| BUG-04 | Yes | **ACCEPT** | [0013](../../adr/0013-meetings-gbrain-document-fencing.md) | document_id fencing + unindex |
| BUG-05 | Yes | **ACCEPT** | [0014](../../adr/0014-meetings-atomic-stage-commit.md) | Atomic produce-set commit |
| BUG-06 | Yes (problem) | **ACCEPT (alt)** | [0015](../../adr/0015-meetings-speaker-override-invalidation.md) | Invalidate overrides on diarize rerun; embedding keys → P1 |
| BUG-07 | Yes | **ACCEPT** | [0016](../../adr/0016-meetings-degraded-provenance.md) | Additive moat body fields |
| BUG-08 | Yes | **ACCEPT** | [0017](../../adr/0017-meetings-asr-job-fencing.md) | job_id + generation + cancel |
| BUG-09 | Yes | **ACCEPT** | [0018](../../adr/0018-meetings-orchestrator-cardinality.md) | Cardinality = 1 until lease ADR |
| BUG-10 | Yes | **ACCEPT** | [0019](../../adr/0019-meetings-active-run-policy.md) | One active run; bind `run_id` |
| BUG-11 | Yes | **ACCEPT** | [0011](../../adr/0011-meetings-mint-byte-identity.md) | Executor orphan-mint gate |
| BUG-12 | Yes | **ACCEPT** | [0020](../../adr/0020-meetings-tenant-disk-quotas.md) | Quotas + 507 |

**Partial accept (BUG-06):** Reviewer’s *embedding/time-range keying* is correct as the durable fix, but is **deferred to P1** as a breaking IR change. P0 closes the attribution lie via **mandatory invalidation** of `speaker_overrides` on `diarize_merge` rerun — compatible with existing override schema.

**No REJECT of a P0 bug.** All twelve are architectural defects; none are false positives.

---

## Per-bug analysis (why / correctness / decision)

### BUG-01 — Post-approval replay desync

**Why it exists:** Spec forbade deleting `minutes_committed` but still allowed verbatim-chain `rerun` on the same `run_id`, with no seal binding minutes↔transcript.

**Reviewer:** Correct — TRUST violation.

**Decision:** ACCEPT recommendation (sealed hash + new run after commit). See ADR-0010.

---

### BUG-02 — Moat seals non-orchestrator bytes

**Why it exists:** Strangler preserved Hermes auto-mint with model-supplied `minutes_md`; no server hash vs `minutes_draft`.

**Reviewer:** Correct.

**Decision:** ACCEPT — server-authoritative mint + byte-identity. See ADR-0011.

---

### BUG-03 — Dual persistence without order

**Why it exists:** Strangler dual-write without declaring SoT under flag ON.

**Reviewer:** Correct.

**Decision:** ACCEPT write-ahead order; `files` = projection. See ADR-0012.

---

### BUG-04 — GBrain outside invalidation atomicity

**Why it exists:** Sidecar purity put index in Core; invalidation only marked local artifacts stale.

**Reviewer:** Correct.

**Decision:** ACCEPT hash-fenced `document_id` + unindex before success. See ADR-0013.

---

### BUG-05 — Non-atomic checkpoint

**Why it exists:** Bus described as “in-memory and checkpointed” without produce-set atomicity algorithm.

**Reviewer:** Correct.

**Decision:** ACCEPT atomic stage commit. See ADR-0014.

---

### BUG-06 — Speaker overrides vs diarize rerun

**Why it exists:** Overrides keyed by ephemeral `S1`; not in graph; not invalidated with diarize.

**Reviewer:** Correct on hazard. Embedding-key recommendation accepted as **P1**, not P0.

**Decision:** ACCEPT alternative — invalidate overrides on diarize invalidation; declare artifact in graph. See ADR-0015.

---

### BUG-07 — Degraded seal without provenance

**Why it exists:** ConfidenceEngine allows degraded mint; moat body schema omitted flags.

**Reviewer:** Correct.

**Decision:** ACCEPT additive body fields (no union widen). See ADR-0016.

---

### BUG-08 — Cancel / late ASR

**Why it exists:** Recovery fail-closed without fencing ASR jobs.

**Reviewer:** Correct.

**Decision:** ACCEPT job_id/generation + cancel API. See ADR-0017.

---

### BUG-09 — Multi-worker without lease

**Why it exists:** Lease left OPEN; deployment topology unconstrained.

**Reviewer:** Correct.

**Decision:** ACCEPT cardinality=1 hard constraint; lease remains future ADR. See ADR-0018. (Does **not** ship multi-worker leases in P0 — that would be new abstraction; constraint closes the bug.)

---

### BUG-10 — Upload / active run ambiguity

**Why it exists:** Idempotency + “one ingest” underspecified; FE `recordings[0]`.

**Reviewer:** Correct.

**Decision:** ACCEPT one active run + explicit `run_id` binding. See ADR-0019.

---

### BUG-11 — Orphan agent mint

**Why it exists:** Platform moat tool is corporate-wide; no meeting-run gate.

**Reviewer:** Correct.

**Decision:** ACCEPT executor/admission gates (same ADR-0011). Does not remove tool (strangler); gates it.

---

### BUG-12 — Disk quotas

**Why it exists:** Per-file caps only; shared volume.

**Reviewer:** Correct.

**Decision:** ACCEPT tenant + reserve quotas → 507. See ADR-0020.

---

## Compatibility with existing principles

| Principle | Preserved how |
|-----------|----------------|
| On-prem (MP-1) | No cloud; quotas local |
| Artifact bus (MP-2) | Strengthened by ADR-0014/0015 |
| Declared graph (MP-3) | Overrides + brain compensation in graph |
| Content-addressed (MP-4) | Seal + mint hashes |
| Run identity (MP-5) | Active-run + sealed_run_id |
| Moat-only commit (MP-6) / ADR-0004 | Union frozen; body additive; no re-sign |
| Edu⟂Corp (MP-7) / ADR-0005 | Quotas & document_id ns-scoped |
| Provider abstraction (MP-8) | ASR additive fields only |
| Fail-closed (MP-9) | Hash mismatch / orphan mint reject |
| Strangler | Flag-gated; legacy path when OFF |
| Sidecar purity | ASR still never writes GBrain |
| Write-only traces | Unchanged |

**No breaking abstractions introduced** except behavioural constraints (new run after seal; cardinality=1; active-run 409) required to close TRUST bugs.

---

## Implementation readiness checklist

- [ ] Migrate DDL: `superseded`/`cancelled` statuses; `generation` on stages; flags for sealed hashes  
- [ ] CheckpointManager atomic commit (ADR-0014)  
- [ ] Mint + executor gates (ADR-0011/0016)  
- [ ] brain_index document_id + unindex (ADR-0013)  
- [ ] Upload active-run + quota admission (ADR-0019/0020)  
- [ ] ASR job_id echo + cancel route (ADR-0017)  
- [ ] Single-writer lock (ADR-0018)  
- [ ] FE: bind `run_id`; ban `recordings[0]`; degraded ack; no verbatim rerun after seal  
- [ ] Tests: mutants for BUG-01…12 scenarios in Review Board what-if matrix
