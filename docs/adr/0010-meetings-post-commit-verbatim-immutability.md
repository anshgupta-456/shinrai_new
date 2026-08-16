---
title: "ADR-0010: Meetings post-commit verbatim immutability"
tags: [adr, meetings]
---

# ADR-0010: Meetings post-commit verbatim immutability

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Principal Architect (SHINRAI) — closes Review Board BUG-01
- **Closes:** BUG-01

## Context

Meetings architecture allows stage rerun on a `run_id` while forbidding deletion of `minutes_committed`. No seal binds minutes to the transcript hash that produced them.

## Problem

Post-approval ASR rerun yields a new transcript while hanko-sealed minutes remain. TRUST / compliance desync (Review Board correct).

## Decision

1. Every `minutes_committed` artifact **must** persist `sealed_transcript_hash` (= `transcript_ir.content_hash` at mint time) and `sealed_run_id`.
2. Once a run has `minutes_committed`, **verbatim-chain stages** (`audio_*`, `asr_*`, `diarize_*`, `transcript_*`, `brain_index`) **must not** execute `rerun` on that `run_id`.
3. Correcting ASR after commit requires **`startRun` → new `run_id`**. Prior run status → `superseded` (terminal). Prior commit remains immutable archive.
4. Regenerating minutes **without** changing transcript on a committed run is forbidden; operator starts a new run from the same `raw_audio` artifact ref (clone seed) if re-minutes is required.

## Alternatives considered

| Alternative | Why rejected |
|-------------|--------------|
| In-place invalidate + keep old minutes + UI warning | Still two truths; TRUST violation |
| Delete old minutes on rerun | Violates moat immutability / audit |
| Embedding minutes in transcript version only | Does not stop wrong search pairing |

## Consequences

- Rerun API returns `409 conflict` with `error=run_sealed` if verbatim rerun requested on committed run.
- FE must create “New run from recording” instead of rerun-after-approve.
- Slightly more runs in DB; clearer lineage.

## Migration Strategy

Additive meta fields on new commits. Legacy minutes rows without `sealed_transcript_hash` are `legacy_unsealed`; verbatim rerun still blocked if any `kind=minutes` exists for `meeting_id`+`run_id` when orchestrator ON; for legacy file-only commits, block rerun if minutes file exists for that meeting’s latest run binding.
