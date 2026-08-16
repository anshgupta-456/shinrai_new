---
title: "ADR-0012: Meetings dual-persistence write order and authority"
tags: [adr, meetings]
---

# ADR-0012: Meetings dual-persistence write order and authority

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Principal Architect (SHINRAI) — closes Review Board BUG-03
- **Closes:** BUG-03

## Context

Strangler dual-writes `files` rows, `meeting_*` tables, and blobs. Crash yields split brain.

## Problem

Reviewer correct: no write order / authority rules.

## Decision

### Authority (when `SHINRAI_MEETINGS_ORCHESTRATOR=1`)

| Concern | Source of truth |
|---------|-----------------|
| Run/stage status | `meeting_runs` / `meeting_stages` |
| Artifact identity | `meeting_artifacts` + blob bytes |
| Compat FE list | `files` rows = **derived projection only** |

When flag OFF: `files.meta` remains authority (as-built).

### Write order for a stage produce-set (normative)

1. Write produce blobs to `*.tmp` paths; `fsync`.
2. Begin SQLite transaction: insert/update `meeting_artifacts` rows (all produces) + `meeting_stages` → `succeeded` + bump MeetingIR pointer versions.
3. Commit SQLite transaction.
4. Rename tmp → final (atomic where OS allows); if rename fails after commit, Recovery reconciler repairs from tmp or marks stage failed.
5. **Then** update `files` projection (best-effort). Projection failure logs WARN; does not roll back stage success. Reconciler repairs projection.

### Recovery reconciler (boot + periodic)

- Orphan tmp blobs → delete or promote per registry.
- Registry row without readable blob → mark stage `failed` `checkpoint_incomplete`.
- `files.meta` disagreeing with stages → rewrite projection from stages.

## Alternatives considered

| Alternative | Why rejected |
|-------------|--------------|
| files remain SoT under orchestrator | Continues BUG-03 |
| Single storage only (drop files) | Breaks strangler FE immediately |

## Consequences

FE under orchestrator ON **must** poll `GET .../runs/:run_id`, not infer from `files.meta.status`.

## Migration Strategy

Flag-gated. Projection writer ships with M2 kernel.
