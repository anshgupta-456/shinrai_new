---
title: "ADR-0019: Meetings active-run and upload binding"
tags: [adr, meetings]
---

# ADR-0019: Meetings active-run and upload binding

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Principal Architect (SHINRAI) — closes Review Board BUG-10
- **Closes:** BUG-10

## Context

Idempotent upload vs “one ingest per run” underspecified; FE uses `recordings[0]`.

## Problem

Reviewer correct: dual upload → wrong audio/minutes pairing.

## Decision

1. A `meeting_id` has at most one **active** run (`status ∈ {pending,running,awaiting_approval,awaiting_clarify}`).
2. New upload without `Idempotency-Key` hit:
   - If active run exists and is not terminal → **409** `active_run_exists` with `run_id` (client may cancel then retry, or attach to existing).
   - Optional query `?supersede=1`: cancel active run (ADR-0017), then start new run.
3. Idempotency-Key match returns existing run/recording unchanged.
4. Normative FE: **always** bind UI to explicit `run_id` from upload/create response. **`recordings[0]` heuristics are forbidden** in orchestrator-mode FE.
5. Multiple historical runs allowed (superseded/succeeded/failed); list API returns runs ordered by `created_at`.

## Alternatives considered

| Alternative | Why rejected |
|-------------|--------------|
| Always auto-supersede | Surprises operator mid-transcribe |
| Unlimited concurrent runs | BUG-10 scenario |

## Consequences

Clear operator choice: cancel+replace vs wait. FE must store `run_id`.

## Migration Strategy

API 409 + FE update under flag ON.
