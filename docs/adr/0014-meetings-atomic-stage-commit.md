---
title: "ADR-0014: Meetings atomic stage commit"
tags: [adr, meetings]
---

# ADR-0014: Meetings atomic stage commit

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Principal Architect (SHINRAI) — closes Review Board BUG-05
- **Closes:** BUG-05

## Context

ArtifactBus is in-memory with checkpoint; multi-produce stages can partially flush.

## Problem

Reviewer correct: checkpoint is not a consistent produce-set snapshot.

## Decision

1. A stage reaches `succeeded` **if and only if** every key in `StageSpec.produces` has a durable registry row + readable blob (or empty-allowed sentinel for optional produces).
2. Commit algorithm (normative):
   - Buffer all produce payloads in memory/temp files.
   - Write all blobs as `*.tmp`; fsync each.
   - Single SQLite transaction: all `meeting_artifacts` inserts + stage `succeeded` + MeetingIR pointer updates + optional `meeting_traces` append.
   - Commit.
   - Promote tmp → final.
3. If process dies mid-algorithm: Recovery treats stage as `failed` with `checkpoint_incomplete` unless transaction committed (reconciler promotes remaining tmp).
4. In-memory ArtifactBus is a **cache** of the registry, not a durability plane. After crash, rebuild bus from `meeting_artifacts` for the run.

## Alternatives considered

| Alternative | Why rejected |
|-------------|--------------|
| Per-artifact success | Partial produce-set lies |
| Write-ahead log separate table | Heavier; SQLite txn + tmp sufficient for v1 |

## Consequences

Slightly longer stage latency (batch write). Clearer recovery.

## Migration Strategy

Kernel M2 implements algorithm; no schema break (existing tables).
