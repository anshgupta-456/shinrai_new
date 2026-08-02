---
title: "ADR-0015: Meetings speaker override invalidation"
tags: [adr, meetings]
---

# ADR-0015: Meetings speaker override invalidation

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Principal Architect (SHINRAI) — closes Review Board BUG-06
- **Closes:** BUG-06

## Context

`speaker_overrides` map ephemeral labels (`S1`→name). Diarization rerun remaps labels.

## Problem

Reviewer correct that `S1`-keyed overrides mis-attribute after diarize change. Full embedding-cluster keying is a larger IR change.

## Decision (P0 — minimal compatible)

1. Treat `speaker_overrides` as an **artifact** (`kind=speaker_overrides`, content_hash of JSON) consumed by `transcript_reconstruct` (add to `requires` when present).
2. **Invalidation rule:** Any successful invalidation or rerun of `diarize_merge` (or upstream that invalidates it) **must** invalidate `speaker_overrides` for that run (delete registry row / clear MeetingIR pointer). Operator must re-apply names.
3. `PATCH .../speakers` writes a new `speaker_overrides` artifact and enqueues `transcript_reconstruct` only; it does **not** survive diarize rerun.
4. **P1 (deferred):** time-range or cluster-id keyed overrides — tracked as follow-up; not required to close P0.

## Alternatives considered

| Alternative | Why rejected for P0 |
|-------------|---------------------|
| Embedding cluster keys now | Breaking IR; needs diarizer support; delays gate |
| Keep S1 across rerun | Attribution lies |

## Consequences

Operators re-label after ASR/diarize fix — acceptable vs wrong names. Reviewer’s embedding recommendation accepted as P1, not rejected.

## Migration Strategy

Invalidate-on-diarize-rerun in InvalidationEngine; FE copy for re-label prompt.
